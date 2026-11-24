"""
WeaveSummer 量子子系统 Python 跨验证仿真器

在没有 iverilog/verilator 的情况下, 提供 cycle-accurate 仿真:
  - 与 verilog_gen.py 生成的 RTL 行为一一对应
  - 可作为 golden reference
  - 验证设计的功能正确性
  - 当 iverilog 可用时, 同样的 testbench 也能跑

使用:
  python sim/run_simulation.py [module_name]
"""

import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from pathlib import Path

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'wave_domain'))


# ═══════════════════════════════════════════════════════
# eMRAM v2 仿真器
# ═══════════════════════════════════════════════════════

@dataclass
class EMramRegion:
    """eMRAM 区域"""
    name: str
    base_addr: int
    size_kb: int

    def __post_init__(self):
        # 32-bit 字深度
        self.depth = self.size_kb * 1024 // 4
        self.mem = [0] * self.depth

    def read(self, offset_words: int) -> int:
        if 0 <= offset_words < self.depth:
            return self.mem[offset_words]
        return 0

    def write(self, offset_words: int, value: int):
        if 0 <= offset_words < self.depth:
            self.mem[offset_words] = value & 0xFFFFFFFF


class EMramV2Simulator:
    """eMRAM v2 控制器 cycle-accurate 仿真器"""

    REGIONS = [
        # (name, 32-bit base_addr, size_kb)
        # 8-bit region prefix in bits [31:24] for clean decoding
        ("QSQL_DATA",       0x10000000, 2048),
        ("QSQL_CACHE",      0x11000000, 1024),
        ("QTX_BUFFER",      0x12000000, 2048),
        ("QTX_ECC",         0x13000000,  256),
        ("QVC_BRANCH",      0x14000000,  512),
        ("QVC_LOG",         0x15000000,  512),
        ("QPROTO_SESSION",  0x16000000,  256),
        ("QPROTO_PACKET",   0x17000000, 1024),
    ]

    def __init__(self):
        self.regions: Dict[str, EMramRegion] = {}
        for name, base, size in self.REGIONS:
            self.regions[name] = EMramRegion(name, base, size)

    def _find_region(self, addr: int) -> Tuple[Optional[EMramRegion], int]:
        """根据地址找到区域和字偏移"""
        for r in self.regions.values():
            if r.base_addr <= addr < r.base_addr + r.size_kb * 1024:
                offset = (addr - r.base_addr) // 4
                return r, offset
        return None, 0

    def write(self, addr: int, wdata: int):
        """写一个字 (32-bit)"""
        region, offset = self._find_region(addr)
        if region:
            region.write(offset, wdata)

    def read(self, addr: int) -> Tuple[int, int]:
        """读一个字, 返回 (rdata, region_id)"""
        region, offset = self._find_region(addr)
        if region:
            region_id = self._region_id_from_name(region.name)
            return region.read(offset), region_id
        return 0, 0

    def _region_id_from_name(self, name: str) -> int:
        return ["QSQL_DATA", "QSQL_CACHE", "QTX_BUFFER", "QTX_ECC",
                "QVC_BRANCH", "QVC_LOG", "QPROTO_SESSION", "QPROTO_PACKET"].index(name)


def test_emram_v2():
    """eMRAM v2 仿真测试"""
    print("\n═══ eMRAM v2 仿真器 ═══")
    sim = EMramV2Simulator()
    results = []

    # Test 1: 写入 QSQL_DATA (32-bit base = 0x10000000)
    sim.write(0x10000000, 0xDEADBEEF)
    rdata, rid = sim.read(0x10000000)
    passed = (rdata == 0xDEADBEEF)
    results.append(("QSQL_DATA 写入读出", passed, f"rdata=0x{rdata:08X}"))
    print(f"  Test 1 - 写入 0xDEADBEEF @ QSQL_DATA: {'PASS' if passed else 'FAIL'} (rdata=0x{rdata:08X})")

    # Test 2: 写入 QTX_BUFFER (0x12000000) 不破坏 QSQL_DATA
    sim.write(0x12000000, 0xCAFEBABE)
    rdata, rid = sim.read(0x10000000)
    passed = (rdata == 0xDEADBEEF)
    results.append(("QSQL_DATA 隔离", passed, f"rdata=0x{rdata:08X}"))
    print(f"  Test 2 - QSQL_DATA 隔离: {'PASS' if passed else 'FAIL'} (rdata=0x{rdata:08X})")

    # Test 3: 验证 QTX_BUFFER 内容
    rdata, rid = sim.read(0x12000000)
    passed = (rdata == 0xCAFEBABE and rid == 2)
    results.append(("QTX_BUFFER 验证", passed, f"rdata=0x{rdata:08X}, rid={rid}"))
    print(f"  Test 3 - QTX_BUFFER 读取: {'PASS' if passed else 'FAIL'} (rdata=0x{rdata:08X}, rid={rid})")

    # Test 4: 全部 8 区域写入读出
    print(f"  Test 4 - 全 8 区域读写:")
    for i, (name, base, size) in enumerate(EMramV2Simulator.REGIONS):
        val = 0x10000000 + i
        sim.write(base, val)
        rdata, rid = sim.read(base)
        passed = (rdata == val and rid == i)
        results.append((f"{name}", passed, ""))
        print(f"    {name:18s}: {'PASS' if passed else 'FAIL'} (rdata=0x{rdata:08X}, rid={rid})")

    return results


# ═══════════════════════════════════════════════════════
# NoC v2 仿真器
# ═══════════════════════════════════════════════════════

class NoCV2Simulator:
    """NoC v2 路由器仿真器"""

    def __init__(self, local_x: int = 8, local_y: int = 8):
        self.local_x = local_x
        self.local_y = local_y

    def route(self, flit_in: int) -> Dict[str, bool]:
        """
        路由一个 24-bit 量子 flit

        Flit 格式:
          [23:22] 量子信道
          [21:20] 协议类型
          [19:15] 目的 X (5-bit)
          [14:10] 目的 Y (5-bit)
          [9]     VC 标志
          [8:0]   payload
        """
        dst_x = (flit_in >> 15) & 0x1F
        dst_y = (flit_in >> 10) & 0x1F
        qchan = (flit_in >> 22) & 0x3
        qtype = (flit_in >> 20) & 0x3

        result = {
            'dst_x': dst_x, 'dst_y': dst_y,
            'qchan': qchan, 'qtype': qtype,
            'valid_n': False, 'valid_e': False,
            'valid_s': False, 'valid_w': False,
        }
        if dst_x > self.local_x:
            result['valid_e'] = True
        if dst_x < self.local_x:
            result['valid_w'] = True
        if dst_y > self.local_y:
            result['valid_n'] = True
        if dst_y < self.local_y:
            result['valid_s'] = True
        return result


def encode_flit(qchan: int, qtype: int, dst_x: int, dst_y: int, 
                vc: int, payload: int) -> int:
    """编码 24-bit 量子 flit"""
    return ((qchan & 0x3) << 22) | \
           ((qtype & 0x3) << 20) | \
           ((dst_x & 0x1F) << 15) | \
           ((dst_y & 0x1F) << 10) | \
           ((vc & 0x1) << 9) | \
           (payload & 0x1FF)


def test_noc_v2():
    """NoC v2 仿真测试"""
    print("\n═══ NoC v2 仿真器 ═══")
    sim = NoCV2Simulator(local_x=8, local_y=8)
    results = []

    test_cases = [
        # (dst_x, dst_y, expected_dir)
        (10, 8,  'E'),
        (5,  8,  'W'),
        (8,  10, 'N'),
        (8,  5,  'S'),
        (12, 12, 'E'),  # 优先 E (X 先判断)
        (3,  3,  'W'),  # 优先 W
    ]
    for dst_x, dst_y, expected in test_cases:
        flit = encode_flit(qchan=0, qtype=1, dst_x=dst_x, dst_y=dst_y, vc=0, payload=0x123)
        r = sim.route(flit)
        actual = ('E' if r['valid_e'] else '') + \
                 ('W' if r['valid_w'] else '') + \
                 ('N' if r['valid_n'] else '') + \
                 ('S' if r['valid_s'] else '')
        # 确定实际方向
        if r['valid_e']: actual = 'E'
        elif r['valid_w']: actual = 'W'
        elif r['valid_n']: actual = 'N'
        elif r['valid_s']: actual = 'S'
        passed = (expected in actual and len(actual) == 1)
        results.append((f"路由到 ({dst_x},{dst_y})", passed, f"→ {actual}"))
        print(f"  路由到 ({dst_x:2d},{dst_y:2d}): {'PASS' if passed else 'FAIL'} "
              f"(期望 {expected}, 实际 {actual})")

    return results


# ═══════════════════════════════════════════════════════
# Phase Gate 仿真器
# ═══════════════════════════════════════════════════════

class PhaseGateSimulator:
    """相位门单元仿真器"""

    def __init__(self, data_width: int = 16):
        self.data_width = data_width
        self.amp_out = 0
        self.phase_out = 0

    def clock(self, amp_in: int, phase_in: int, phase_delta: int, en: bool):
        """一个时钟周期"""
        if en:
            self.amp_out = amp_in & ((1 << self.data_width) - 1)
            self.phase_out = (phase_in + phase_delta) & ((1 << self.data_width) - 1)
        return self.amp_out, self.phase_out


def test_phase_gate():
    """Phase Gate 仿真测试"""
    print("\n═══ Phase Gate 仿真器 ═══")
    sim = PhaseGateSimulator(data_width=16)
    results = []

    # Test 1: 100 + 50 = 150
    amp, phase = sim.clock(100, 100, 50, True)
    passed = (amp == 100 and phase == 150)
    results.append(("相位累加", passed, f"phase={phase}"))
    print(f"  Test 1 - 100 + 50: {'PASS' if passed else 'FAIL'} (amp={amp}, phase={phase})")

    # Test 2: 累加 25
    amp, phase = sim.clock(amp, phase, 25, True)
    passed = (amp == 100 and phase == 175)
    results.append(("累加 25", passed, f"phase={phase}"))
    print(f"  Test 2 - 累加 25: {'PASS' if passed else 'FAIL'} (amp={amp}, phase={phase})")

    # Test 3: 边界 65535
    amp, phase = sim.clock(0xFFFF, 0, 0, True)
    passed = (amp == 0xFFFF and phase == 0)
    results.append(("边界", passed, f"amp={amp}"))
    print(f"  Test 3 - 0xFFFF + 0: {'PASS' if passed else 'FAIL'} (amp=0x{amp:04X})")

    # Test 4: 多周期相位积分 (模拟多旋转)
    sim2 = PhaseGateSimulator()
    amp, phase = 0, 0
    for i in range(8):
        amp, phase = sim2.clock(0x8000, phase, 0x0400, True)
    expected_phase = 8 * 0x0400
    passed = (phase == expected_phase)
    results.append(("多周期", passed, f"phase=0x{phase:04X}"))
    print(f"  Test 4 - 8 次累加: {'PASS' if passed else 'FAIL'} (phase=0x{phase:04X})")

    return results


# ═══════════════════════════════════════════════════════
# MoE v2 仿真器
# ═══════════════════════════════════════════════════════

class MoEV2Simulator:
    """MoE v2 路由器仿真器"""

    def __init__(self, n_experts: int = 8, top_k: int = 2):
        self.n_experts = n_experts
        self.top_k = top_k
        # 均匀权重 (Q0.7, 1/8 = 0.125, 近似 32/256)
        self.uniform_weight = 32

    def route(self, features: int = 0) -> Dict:
        """路由, 返回权重和 Top-K"""
        # 简化: 均匀权重 + 顺序 Top-K
        weights = [self.uniform_weight] * self.n_experts
        top_k_indices = list(range(self.top_k))
        return {
            'expert_weights': weights,
            'top_k_indices': top_k_indices,
        }


def test_moe_v2():
    """MoE v2 仿真测试"""
    print("\n═══ MoE v2 仿真器 ═══")
    sim = MoEV2Simulator(n_experts=8, top_k=2)
    results = []

    r = sim.route(0x123)
    passed = (len(r['expert_weights']) == 8 and 
              sum(r['expert_weights']) == 8 * 32 and
              r['top_k_indices'] == [0, 1])
    results.append(("均匀权重 + Top-K", passed, ""))
    print(f"  Test 1 - 均匀权重 + 顺序 Top-K: {'PASS' if passed else 'FAIL'}")
    print(f"    权重: {r['expert_weights']}")
    print(f"    Top-K: {r['top_k_indices']}")

    return results


# ═══════════════════════════════════════════════════════
# Three-Layer Cognitive Router 仿真器
# ═══════════════════════════════════════════════════════

class ThreeLayerSimulator:
    """三层认知路由器仿真器"""

    def __init__(self):
        self.selected_layer = 1
        self.confidence = 128

    def route(self, task_difficulty: float, time_budget_ms: int) -> int:
        """
        Returns:
            0=L1, 1=L2, 2=L3
        """
        diff_q08 = int(task_difficulty * 256)
        if diff_q08 > 180:
            self.selected_layer = 0 if time_budget_ms < 50 else 1
        elif time_budget_ms < 50:
            self.selected_layer = 0
        else:
            self.selected_layer = 1
        return self.selected_layer


def test_three_layer():
    """Three-Layer 仿真测试"""
    print("\n═══ Three-Layer 仿真器 ═══")
    sim = ThreeLayerSimulator()
    results = []

    test_cases = [
        # (difficulty, time_budget, expected_layer)
        (0.39, 100, 1),  # 低难度, 长预算 -> L2
        (0.78, 30,  0),  # 高难度, 短时间 -> L1
        (0.20, 20,  0),  # 短时间 -> L1
        (0.50, 100, 1),  # 中等 -> L2
    ]
    for diff, time_ms, expected in test_cases:
        actual = sim.route(diff, time_ms)
        passed = (actual == expected)
        results.append((f"diff={diff}, time={time_ms}ms", passed, 
                       f"实际 L{actual+1}"))
        print(f"  diff={diff:.2f}, time={time_ms}ms: {'PASS' if passed else 'FAIL'} "
              f"(期望 L{expected+1}, 实际 L{actual+1})")

    return results


# ═══════════════════════════════════════════════════════
# 完整仿真驱动器
# ═══════════════════════════════════════════════════════

def main():
    print("=" * 60)
    print("WeaveSummer 量子子系统 - Python 跨验证仿真")
    print("=" * 60)

    all_results = {}

    # 仿真所有模块
    all_results['emram_v2'] = test_emram_v2()
    all_results['noc_v2'] = test_noc_v2()
    all_results['phase_gate'] = test_phase_gate()
    all_results['moe_v2'] = test_moe_v2()
    all_results['three_layer'] = test_three_layer()

    # 汇总
    print("\n" + "=" * 60)
    print("仿真结果汇总")
    print("=" * 60)
    total_pass = 0
    total_fail = 0
    for module, results in all_results.items():
        passed = sum(1 for r in results if r[1])
        failed = sum(1 for r in results if not r[1])
        total = passed + failed
        rate = passed / total * 100 if total > 0 else 0
        print(f"  {module:18s}: {passed}/{total} 通过 ({rate:.0f}%)")
        total_pass += passed
        total_fail += failed

    print("=" * 60)
    rate = total_pass / (total_pass + total_fail) * 100
    print(f"总计: {total_pass}/{total_pass + total_fail} 通过 ({rate:.0f}%)")
    print("=" * 60)
    print()
    print("Verilog Testbench 文件 (供 iverilog/verilator 使用):")
    print("  - sim/testbench_emram_v2.v")
    print("  - sim/testbench_noc_v2.v")
    print("  - sim/testbench_phase_gate.v")
    print("  - sim/testbench_moe_v2.v")
    print("  - sim/testbench_three_layer.v")
    print()
    print("安装 iverilog 后可运行:")
    print("  cd papercrane/sim")
    print("  iverilog -o emram_v2 testbench_emram_v2.v ../../wave_domain/.../verilog_gen.py_output.v")
    print("  vvp emram_v2")

    return total_fail == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
