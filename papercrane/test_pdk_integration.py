"""
PDK 集成测试

验证:
  1. 4 个工艺节点 PDK 加载正确
  2. 器件物理模型 (MTJ/JJ/PD/CORDIC) 行为合理
  3. DRC 检查器能识别违规
  4. PDK 对齐 RTL 生成
  5. 芯片关键指标估算
"""

import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'wave_domain'))

import pdk
from pdk.process import (
    ProcessNode, get_pdk, list_pdks, compare_pdks,
    MetalLayer, MetalStackSpec
)
from pdk.devices import (
    MTJModel, JosephsonJunctionModel, PhotodiodeModel, PhaseGateModel,
    MTJMaterialParams, JJMaterialParams, PDMaterialParams
)
from pdk.drc import DesignRuleChecker, WireSegment, DRCSeverity

from wave_domain.hdl.verilog_gen import (
    generate_quantum_subsystem, generate_pdk_aware_subsystem, estimate_chip_metrics
)


def test_pdk_registry():
    """测试 PDK 注册表"""
    print("\n=== 测试 PDK 注册表 ===")
    nodes = list_pdks()
    assert ProcessNode.GF_22FDX in nodes
    assert ProcessNode.TSMC_N5 in nodes
    assert ProcessNode.MIT_LL_SF in nodes
    assert ProcessNode.AIM_PHOTONIC in nodes
    print(f"  ✓ 4 个工艺节点全部注册: {[n.value for n in nodes]}")
    return True


def test_gf_22fdx():
    """测试 GF 22FDX PDK"""
    print("\n=== 测试 GF 22FDX PDK ===")
    pdk = get_pdk(ProcessNode.GF_22FDX)
    assert pdk.vdd == 0.8
    assert pdk.channel_length_nm == 20
    assert pdk.mtj_spec is not None
    assert "INV_X1" in pdk.standard_cells
    assert "CAM_CELL" in pdk.standard_cells
    assert len(pdk.metal_stack) >= 7
    print(f"  ✓ Vdd={pdk.vdd}V, 沟道={pdk.channel_length_nm}nm")
    print(f"  ✓ MTJ 面积={pdk.mtj_spec.area_um2} μm²")
    print(f"  ✓ 金属叠层数: {len(pdk.metal_stack)}")
    print(f"  ✓ 标准单元数: {len(pdk.standard_cells)}")
    return True


def test_tsmc_n5():
    """测试 TSMC N5 PDK"""
    print("\n=== 测试 TSMC N5 PDK ===")
    pdk = get_pdk(ProcessNode.TSMC_N5)
    assert pdk.vdd == 0.75
    assert pdk.channel_length_nm == 5
    assert pdk.mtj_spec is None  # N5 无内置 MTJ
    assert "INV_X1" in pdk.standard_cells
    inv = pdk.standard_cells["INV_X1"]
    print(f"  ✓ Vdd={pdk.vdd}V, 沟道={pdk.channel_length_nm}nm")
    print(f"  ✓ INV 面积={inv.area_um2} μm² (高密度)")
    print(f"  ✓ 无内置 MTJ 工艺 (需外接)")
    return True


def test_mit_ll_sf():
    """测试 MIT-LL 超导 PDK"""
    print("\n=== 测试 MIT-LL 超导 PDK ===")
    pdk = get_pdk(ProcessNode.MIT_LL_SF)
    assert pdk.process_type == "sc"
    assert pdk.josephson_spec is not None
    assert "Transmon_X1" in pdk.standard_cells
    print(f"  ✓ Vdd={pdk.vdd}V (零直流偏置)")
    print(f"  ✓ JJ 面积={pdk.josephson_spec.area_um2} μm²")
    print(f"  ✓ Transmon 面积: {pdk.standard_cells['Transmon_X1'].area_um2} μm²")
    return True


def test_aim_photonic():
    """测试 AIM Photonics PDK"""
    print("\n=== 测试 AIM Photonics PDK ===")
    pdk = get_pdk(ProcessNode.AIM_PHOTONIC)
    assert pdk.process_type == "photonic"
    assert pdk.photodiode_spec is not None
    assert "WGD_X1" in pdk.standard_cells
    print(f"  ✓ 工艺类型: {pdk.process_type}")
    print(f"  ✓ PD 面积: {pdk.photodiode_spec.area_um2} μm²")
    print(f"  ✓ 标准单元: {list(pdk.standard_cells.keys())}")
    return True


def test_mtj_physics():
    """测试 MTJ 物理模型"""
    print("\n=== 测试 MTJ 物理模型 ===")
    from pdk.process import get_pdk, DeviceSpec
    pdk = get_pdk(ProcessNode.GF_22FDX)
    mtj = MTJModel(spec=pdk.mtj_spec)

    r_p = mtj.resistance_parallel()
    r_ap = mtj.resistance_antiparallel()
    i_c = mtj.switching_current()

    # 物理合理性
    assert r_p > 0
    assert r_ap > r_p  # AP > P
    assert r_ap / r_p > 1.5  # TMR > 50%

    # VCMA 辅助
    vcma_e = mtj.vcma_assist(voltage_v=0.5)

    # 开关脉冲
    result = mtj.simulate_pulse(voltage_v=0.5, current_ua=50, duration_ns=5.0)
    assert 'switched' in result

    print(f"  ✓ R_P = {r_p:.1f} Ω, R_AP = {r_ap:.1f} Ω")
    print(f"  ✓ TMR = {(r_ap/r_p - 1)*100:.0f}%")
    print(f"  ✓ I_c = {i_c*1e6:.1f} μA")
    print(f"  ✓ VCMA 能量 (0.5V) = {vcma_e*1e21:.2f} zJ")
    print(f"  ✓ 5ns 脉冲结果: switched={result['switched']}, p={result['probability']:.2f}")
    return True


def test_jj_physics():
    """测试约瑟夫森结物理模型"""
    print("\n=== 测试约瑟夫森结物理模型 ===")
    pdk = get_pdk(ProcessNode.MIT_LL_SF)
    jj = JosephsonJunctionModel(spec=pdk.josephson_spec)

    f_p = jj.plasma_frequency_ghz()
    t2 = jj.decoherence_time_us()
    f_anh = jj.qubit_anharmonicity_mhz()
    f_gate = jj.gate_fidelity(gate_time_ns=20)

    # 物理合理性
    assert 1 < f_p < 50  # GHz 量级
    assert t2 > 0
    assert 0.9 < f_gate <= 1.0

    # Rabi 振荡
    rabi = jj.simulate_rabi(drive_freq_ghz=5.0, amplitude_mhz=10.0)
    assert rabi.shape[0] > 0
    assert rabi.max() <= 1.0

    print(f"  ✓ 等离子体频率: {f_p:.2f} GHz")
    print(f"  ✓ 退相干时间 T₂: {t2*1e3:.2f} ns")
    print(f"  ✓ 非谐性: {f_anh:.1f} MHz")
    print(f"  ✓ 20ns 门保真度: {f_gate:.6f}")
    print(f"  ✓ Rabi 振荡点: {rabi.shape[0]}")
    return True


def test_photodiode_physics():
    """测试光电二极管物理模型"""
    print("\n=== 测试光电二极管物理模型 ===")
    pdk = get_pdk(ProcessNode.AIM_PHOTONIC)
    pd = PhotodiodeModel(spec=pdk.photodiode_spec)

    e_photon = pd.photon_energy_ev()
    i_photo = pd.photocurrent_na(optical_power_dbm=0.0)  # 1mW
    bw = pd.bandwidth_limit_ghz()
    snr = pd.snr_db(optical_power_dbm=0.0)

    # 物理合理性
    assert 0.7 < e_photon < 1.1  # 1310nm 约 0.95 eV
    assert i_photo > 0
    assert bw > 0

    print(f"  ✓ 1310nm 光子能量: {e_photon:.4f} eV")
    print(f"  ✓ 0 dBm 光电流: {i_photo:.0f} nA")
    print(f"  ✓ 带宽限制: {bw:.2f} GHz")
    print(f"  ✓ 0 dBm SNR: {snr:.1f} dB")
    return True


def test_drc_checker():
    """测试 DRC 检查器"""
    print("\n=== 测试 DRC 检查器 ===")
    pdk = get_pdk(ProcessNode.GF_22FDX)
    drc = DesignRuleChecker(pdk)

    # 1. 通过的检查: M1 线宽 40nm > 32nm
    w_pass = WireSegment(
        layer=MetalLayer.M1, width_nm=40, length_um=10.0,
        start_xy=(0, 0), end_xy=(10, 0), area_um2=0.4
    )
    # 2. 失败的检查: M1 线宽 20nm < 32nm
    w_fail = WireSegment(
        layer=MetalLayer.M1, width_nm=20, length_um=10.0,
        start_xy=(0, 0), end_xy=(10, 0), area_um2=0.2
    )

    # 间距检查: 通过 (20μm >> 32nm)
    w_pair_a = WireSegment(MetalLayer.M1, 40, 5, start_xy=(0,0), end_xy=(5,0))
    w_pair_b = WireSegment(MetalLayer.M1, 40, 5, start_xy=(0,1), end_xy=(5,1))

    design_data = {
        'wires': [w_pass, w_fail, w_pair_a, w_pair_b],
        'wire_pairs': [(w_pair_a, w_pair_b)],
        'supply_v': 0.8,
    }
    pass_count, fail_count = drc.check_all(design_data)

    # 应该有违规
    assert fail_count > 0
    assert any(v.rule == "min_width" for v in drc.violations)
    assert pass_count > 0

    # 电压检查
    drc2 = DesignRuleChecker(pdk)
    drc2.check_voltage_margin(0.8)  # 正常
    drc2.check_voltage_margin(0.3)  # 违规 (< 0.4)
    assert any(v.rule == "voltage_margin" for v in drc2.violations)

    print(f"  ✓ 通过规则: {pass_count}")
    print(f"  ✓ 违规规则: {fail_count}")
    print(f"  ✓ 识别 min_width 违规")
    print(f"  ✓ 识别 voltage_margin 违规")
    return True


def test_pdk_aware_rtl():
    """测试 PDK 对齐 RTL 生成"""
    print("\n=== 测试 PDK 对齐 RTL 生成 ===")
    subsys = generate_pdk_aware_subsystem("GF_22FDX")

    assert "emram_v2_ctrl" in subsys
    assert "noc_v2_router" in subsys
    assert "phase_gate_unit" in subsys
    assert "moe_router_v2" in subsys
    assert "three_layer_cog_router" in subsys
    assert "__drc_report__" in subsys

    # 验证 PDK 头注入
    emram = subsys["emram_v2_ctrl"]
    assert "PDK 约束: GlobalFoundries 22FDX" in emram
    assert "0.8V" in emram
    assert "MTJ" in emram  # MTJ 器件注释

    # 验证 DRC 报告
    drc_report = subsys["__drc_report__"]
    assert "DRC 报告" in drc_report
    assert "min_width" in drc_report
    assert "M1" in drc_report

    # 对比 TSMC N5
    subsys_n5 = generate_pdk_aware_subsystem("TSMC_N5")
    emram_n5 = subsys_n5["emram_v2_ctrl"]
    assert "TSMC N5" in emram_n5
    assert "0.75V" in emram_n5

    print(f"  ✓ GF 22FDX RTL 生成 (5 个模块 + DRC)")
    print(f"  ✓ TSMC N5 RTL 生成")
    print(f"  ✓ PDK 头注入验证")
    print(f"  ✓ MTJ 器件注释生成")
    print(f"  ✓ DRC 报告嵌入")
    return True


def test_chip_metrics_estimation():
    """测试芯片指标估算"""
    print("\n=== 测试芯片指标估算 ===")
    metrics = estimate_chip_metrics(
        pdk_name="GF_22FDX",
        n_mtj=1024, n_cam=256, n_cordic=64
    )

    assert metrics['pdk_name'] == "GlobalFoundries 22FDX"
    assert metrics['n_mtj'] == 1024
    assert metrics['total_area_mm2'] > 0
    assert metrics['target_freq_mhz'] > 0
    assert metrics['max_delay_ns'] > 0

    print(f"  ✓ PDK: {metrics['pdk_name']}")
    print(f"  ✓ 总面积: {metrics['total_area_mm2']:.4f} mm²")
    print(f"  ✓ 动态功耗: {metrics['total_power_mw']:.2f} mW")
    print(f"  ✓ 最大延迟: {metrics['max_delay_ns']:.2f} ns")
    print(f"  ✓ 目标频率: {metrics['target_freq_mhz']} MHz")

    # 对比 N5
    metrics_n5 = estimate_chip_metrics(
        pdk_name="TSMC_N5",
        n_mtj=0, n_cam=256, n_cordic=64  # N5 无 MTJ
    )
    assert metrics_n5['total_area_mm2'] < metrics['total_area_mm2']  # N5 更小
    print(f"  ✓ N5 面积: {metrics_n5['total_area_mm2']:.4f} mm² (相比 22FDX 更小)")
    return True


def test_pdk_comparison():
    """测试 PDK 对比"""
    print("\n=== PDK 对比汇总 ===")
    comparison = compare_pdks()
    for name, vdd, freq, channel, cell_count in comparison:
        print(f"  {name:50s}  Vdd={vdd:5.2f}V  f={freq:5.0f}MHz  L={channel:4d}nm  Cells={cell_count}")

    # 验证有 4 个 PDK
    assert len(comparison) == 4
    return True


if __name__ == "__main__":
    print("=" * 60)
    print("PDK 集成测试")
    print("=" * 60)

    tests = [
        ("PDK 注册表", test_pdk_registry),
        ("GF 22FDX", test_gf_22fdx),
        ("TSMC N5", test_tsmc_n5),
        ("MIT-LL SF", test_mit_ll_sf),
        ("AIM Photonics", test_aim_photonic),
        ("MTJ 物理", test_mtj_physics),
        ("JJ 物理", test_jj_physics),
        ("PD 物理", test_photodiode_physics),
        ("DRC 检查", test_drc_checker),
        ("PDK 对齐 RTL", test_pdk_aware_rtl),
        ("芯片指标估算", test_chip_metrics_estimation),
        ("PDK 对比", test_pdk_comparison),
    ]

    passed = 0
    for name, fn in tests:
        try:
            if fn():
                passed += 1
                print(f"  [PASS] {name}")
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 60)
    print(f"测试结果: {passed}/{len(tests)} 通过")
    print("=" * 60)
    sys.exit(0 if passed == len(tests) else 1)
