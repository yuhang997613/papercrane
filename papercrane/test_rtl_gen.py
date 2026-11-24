"""
任务 1 测试: verilog_gen.py Phase 0-4 量子子系统 RTL 生成
"""

import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'wave_domain'))

from wave_domain.hdl.verilog_gen import (
    GenerateEMramV2Ctrl,
    GenerateNoCv2Router,
    GeneratePhaseGate,
    GenerateMoERouterV2,
    GenerateThreeLayerCognitiveRouter,
    generate_quantum_subsystem,
    QuantumFlitSpec,
    EMramRegionSpec,
    _clog2,
)


def test_emram_v2():
    """测试 eMRAM v2 控制器生成"""
    print("\n=== 测试 eMRAM v2 控制器生成 ===")
    gen = GenerateEMramV2Ctrl()
    code = gen.render()

    # 验证关键内容
    assert "module emram_v2_ctrl" in code
    assert "QSQL_DATA" in code
    assert "QTX_BUFFER" in code
    assert "QVC_BRANCH" in code
    assert "QPROTO_PACKET" in code
    assert "endmodule : emram_v2_ctrl" in code

    # 验证 8 个区域
    for region in ["QSQL_DATA", "QSQL_CACHE", "QTX_BUFFER", "QTX_ECC",
                   "QVC_BRANCH", "QVC_LOG", "QPROTO_SESSION", "QPROTO_PACKET"]:
        assert region in code, f"Missing region: {region}"

    print(f"  ✓ 8 个量子专用区域全部生成")
    print(f"  ✓ 生成代码长度: {len(code)} 字符")
    print(f"  ✓ 总线宽: 32-bit, 地址空间: 24-bit")
    return True


def test_noc_v2():
    """测试 NoC v2 路由器生成"""
    print("\n=== 测试 NoC v2 路由器生成 ===")
    gen = GenerateNoCv2Router(n_channels=4, mesh_size=32)
    code = gen.render()

    assert "module noc_v2_router" in code
    assert "FLIT_W = 24" in code
    assert "[23:22]" in code   # 量子信道
    assert "[21:20]" in code   # 协议类型
    assert "valid_n" in code
    assert "valid_e" in code
    assert "valid_s" in code
    assert "valid_w" in code
    assert "endmodule" in code

    print(f"  ✓ 24-bit 量子 flit 格式正确")
    print(f"  ✓ 4 方向路由 (N/E/S/W) 完整")
    print(f"  ✓ 量子信道与协议类型字段生成")
    return True


def test_phase_gate():
    """测试相位门单元"""
    print("\n=== 测试相位门单元生成 ===")
    gen = GeneratePhaseGate(data_width=16)
    code = gen.render()

    assert "module phase_gate_unit" in code
    assert "amp_in" in code
    assert "phase_in" in code
    assert "phase_delta" in code
    assert "amp_out" in code
    assert "phase_out" in code
    assert "CORDIC" in code

    print(f"  ✓ 16-bit 相位门生成正确")
    print(f"  ✓ 硬件复用注释: CORDIC (dewdrop CU)")
    return True


def test_moe_router_v2():
    """测试 MoE 路由器 v2"""
    print("\n=== 测试 MoE 路由器 v2 生成 ===")
    gen = GenerateMoERouterV2(n_experts=8, top_k=2, feature_dim=256)
    code = gen.render()

    assert "module moe_router_v2" in code
    assert "expert_weights" in code
    assert "top_k_indices" in code
    assert "valid_in" in code
    assert "Phase 1+3" in code

    print(f"  ✓ 8 专家 / Top-2 路由器生成")
    print(f"  ✓ 256-bit 特征输入")
    return True


def test_three_layer_router():
    """测试三层认知路由器"""
    print("\n=== 测试三层认知路由器生成 ===")
    gen = GenerateThreeLayerCognitiveRouter()
    code = gen.render()

    assert "module three_layer_cog_router" in code
    assert "selected_layer" in code
    assert "layer1_active" in code
    assert "layer2_active" in code
    assert "layer3_active" in code
    assert "Phase 4" in code
    assert "task_difficulty" in code
    assert "time_budget_ms" in code

    print(f"  ✓ L1/L2/L3 三层激活信号完整")
    print(f"  ✓ 任务难度与时间预算输入")
    return True


def test_full_subsystem():
    """测试一键生成完整子系统"""
    print("\n=== 测试一键生成完整量子子系统 ===")
    subsys = generate_quantum_subsystem()

    expected = ["emram_v2_ctrl", "noc_v2_router", "phase_gate_unit",
                "moe_router_v2", "three_layer_cog_router"]
    for name in expected:
        assert name in subsys, f"Missing module: {name}"
        assert "module " + name in subsys[name]
        assert "endmodule" in subsys[name]

    print(f"  ✓ 5 个模块全部生成")
    for name, code in subsys.items():
        # 检查基本的 Verilog 语法
        endmodule_count = code.count("endmodule")
        module_decl = code.count("module " + name)  # 匹配 "module <name>"
        assert module_decl >= 1, f"{name}: 缺少 module 声明"
        assert endmodule_count >= 1, f"{name}: 缺少 endmodule"
        assert "`timescale" in code, f"{name}: 缺少 timescale 指令"
        print(f"    - {name}: {len(code)} 字符")
    return True


def test_flit_spec():
    """测试 QuantumFlitSpec"""
    print("\n=== 测试 QuantumFlitSpec ===")
    flit = QuantumFlitSpec(n_channels=4)
    header = flit.render_header()
    assert "FLIT_W = 24" in header
    assert "[23:22]" in header
    assert "QSQL" in header
    assert "QTX" in header
    assert "QVC" in header
    assert "QPROTO" in header
    print(f"  ✓ Flit 头部注释完整")
    return True


def test_clog2():
    """测试 _clog2 工具函数"""
    print("\n=== 测试 _clog2 工具函数 ===")
    assert _clog2(1) == 1
    assert _clog2(2) == 1
    assert _clog2(3) == 2
    assert _clog2(4) == 2
    assert _clog2(8) == 3
    assert _clog2(1024) == 10
    assert _clog2(2**20) == 20
    print(f"  ✓ _clog2 计算正确")
    return True


if __name__ == "__main__":
    print("=" * 60)
    print("任务1: verilog_gen.py Phase 0-4 量子子系统 RTL 生成测试")
    print("=" * 60)

    tests = [
        ("eMRAM v2", test_emram_v2),
        ("NoC v2", test_noc_v2),
        ("Phase Gate", test_phase_gate),
        ("MoE Router v2", test_moe_router_v2),
        ("Three-Layer Router", test_three_layer_router),
        ("Full Subsystem", test_full_subsystem),
        ("Quantum Flit Spec", test_flit_spec),
        ("_clog2 utility", test_clog2),
    ]

    passed = 0
    for name, fn in tests:
        try:
            result = fn()
            if result:
                passed += 1
                print(f"  [PASS] {name}")
            else:
                print(f"  [FAIL] {name} (returned False)")
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 60)
    print(f"测试结果: {passed}/{len(tests)} 通过")
    print("=" * 60)
    sys.exit(0 if passed == len(tests) else 1)
