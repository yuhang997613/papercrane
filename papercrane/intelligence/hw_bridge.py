#!/usr/bin/env python3
"""
Cricket Hardware Bridge — QISv2 硬件加速桥接

将 Python 计算密集操作映射到 Verilog 硬件单元 (cricket_v2):
  QOP (Quantum Ops):   嵌入矩阵乘、注意力计算
  WOP (Wave Ops):      波场投影、FFT、球面约束
  MOP (Memory Ops):    内存读写、MoE 路由、池化
  TOP (Transfer Ops):  数据传输、PCU 绑定、DMA

cricket_v2 指令格式:
  QOP: 4B = [family=00] [subclass] [dim_H] [dim_L]
  WOP: 2B = [family=01] [subclass|op]
  MOP: 4-5B = [family=10] [subclass|op] [extra_H] [extra_L] [kps?]
  TOP: 1-5B = [family=11] [subclass|op] [addr_H?] [addr_L?] [dim_H?] [dim_L?]
"""

import math, time, struct
import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field
from enum import IntEnum


class InstFamily(IntEnum):
    QOP = 0  # Quantum ops: 矩阵运算
    WOP = 1  # Wave ops:   波域变换
    MOP = 2  # Memory ops: 内存/路由
    TOP = 3  # Transfer ops: 数据传输


# ── QOP 子类 ──
class QOPSubclass(IntEnum):
    MATMUL = 0       # 矩阵乘: C[m,n] = A[m,k] @ B[k,n]
    ATTENTION = 1    # 自注意力: softmax(Q @ K^T) @ V
    NORMALIZE = 2    # 归一化: x / ||x||
    DOT_SIMILARITY = 3  # 向量相似度: dot(a,b) / (|a||b|)


# ── WOP 子类 ──
class WOPSubclass(IntEnum):
    FFT_FORWARD = 0  # 正向 FFT
    FFT_INVERSE = 1  # 逆向 FFT
    SPHERE_PROJECT = 2  # 球面投影
    PHASE_ROTATE = 3  # 相位旋转


# ── MOP 子类 ──
class MOPSubclass(IntEnum):
    MEM_READ = 0       # 内存读取
    MEM_WRITE = 1      # 内存写入
    MOE_ROUTE = 2      # MoE 路由 (MRT/MSP/MQX)
    POOL_ALLOC = 3     # 池化分配
    POOL_FREE = 4      # 池化释放
    PCU_BIND = 5       # PCU 绑定
    PCU_UNBIND = 6     # PCU 解绑


# ── TOP 子类 ──
class TOPSubclass(IntEnum):
    SEND = 0           # 发送: [addr_H] [addr_L] [dim_H] [dim_L]
    RECV = 1           # 接收
    BARRIER = 2        # 同步屏障
    SYS_RESET = 3      # 系统复位


@dataclass
class CricketInstruction:
    family: InstFamily = InstFamily.QOP
    subclass: int = 0
    opA: int = 0
    opB: int = 0
    opC: int = 0
    raw_bytes: bytes = b''

    def to_bytes(self) -> bytes:
        if self.family == InstFamily.QOP:
            return struct.pack('BBBB', self.family.value, self.subclass, self.opA, self.opB)
        elif self.family == InstFamily.WOP:
            return struct.pack('BB', self.family.value, (self.subclass << 2) | (self.opA & 0x3))
        elif self.family == InstFamily.MOP:
            if self.subclass >= 4:
                return struct.pack('BBBBB', (self.family.value << 0) | 0, self.subclass,
                                   self.opA, self.opB, self.opC)
            return struct.pack('BBBB', (self.family.value << 0) | 0, self.subclass, self.opA, self.opB)
        elif self.family == InstFamily.TOP:
            if self.subclass == TOPSubclass.SYS_RESET or self.subclass == TOPSubclass.BARRIER:
                return struct.pack('B', (self.family.value << 0) | self.subclass)
            elif self.subclass == TOPSubclass.SEND:
                return struct.pack('BBBBB', (self.family.value << 0) | self.subclass,
                                   0, self.opA, self.opB, self.opC)
            return struct.pack('B', (self.family.value << 0) | self.subclass)
        return bytes()

    @classmethod
    def parse(cls, raw: bytes) -> Optional['CricketInstruction']:
        if not raw:
            return None
        family = raw[0] & 0x03
        if family == InstFamily.QOP and len(raw) >= 4:
            return cls(family=InstFamily.QOP,
                       subclass=raw[1], opA=raw[2], opB=raw[3], raw_bytes=raw[:4])
        elif family == InstFamily.WOP and len(raw) >= 2:
            subclass = (raw[1] >> 2) & 0x07
            opA = raw[1] & 0x03
            return cls(family=InstFamily.WOP, subclass=subclass, opA=opA, raw_bytes=raw[:2])
        elif family == InstFamily.MOP and len(raw) >= 4:
            subclass = raw[1] & 0x07
            opA, opB = raw[2], raw[3]
            opC = raw[4] if len(raw) >= 5 and subclass >= 4 else 0
            return cls(family=InstFamily.MOP, subclass=subclass, opA=opA, opB=opB, opC=opC,
                       raw_bytes=raw[:min(5, len(raw))])
        elif family == InstFamily.TOP:
            subclass = raw[1] & 0x03 if len(raw) >= 2 else 0
            return cls(family=InstFamily.TOP, subclass=subclass, raw_bytes=raw[:min(2, len(raw))])
        return None


class CricketBridge:
    """
    Python ↔ Verilog QISv2 桥接层

    模拟硬件加速: 在 Python 中模拟 Verilog cricket_v2 的行为,
    为将来 FPGA/ASIC 部署预留指令级接口
    """

    def __init__(self, dim: int = 256, pcu_count: int = 1024):
        self.dim = dim
        self.pcu_count = pcu_count
        self.pcu_available = pcu_count

        self._inst_queue: List[CricketInstruction] = []
        self._results: Dict[str, np.ndarray] = {}
        self._cycle_count = 0
        self._ops_executed = 0

    # ── 指令生成 ──

    def qop_matmul(self, rows: int, cols: int) -> CricketInstruction:
        return CricketInstruction(
            family=InstFamily.QOP, subclass=QOPSubclass.MATMUL,
            opA=rows, opB=cols)

    def qop_attention(self, seq_len: int, head_dim: int) -> CricketInstruction:
        return CricketInstruction(
            family=InstFamily.QOP, subclass=QOPSubclass.ATTENTION,
            opA=seq_len, opB=head_dim)

    def qop_normalize(self, dim: int) -> CricketInstruction:
        return CricketInstruction(
            family=InstFamily.QOP, subclass=QOPSubclass.NORMALIZE,
            opA=(dim >> 8) & 0xFF, opB=dim & 0xFF)

    def wop_fft(self, levels: int = 1) -> CricketInstruction:
        return CricketInstruction(
            family=InstFamily.WOP, subclass=WOPSubclass.FFT_FORWARD, opA=levels)

    def wop_sphere_proj(self) -> CricketInstruction:
        return CricketInstruction(
            family=InstFamily.WOP, subclass=WOPSubclass.SPHERE_PROJECT)

    def mop_route(self, entropy: float) -> CricketInstruction:
        precision = int(entropy * 255) & 0xFF
        return CricketInstruction(
            family=InstFamily.MOP, subclass=MOPSubclass.MOE_ROUTE,
            opA=(precision >> 4) & 0x0F, opB=precision & 0x0F)

    def mop_bind(self, pcu_addr: int, count: int) -> CricketInstruction:
        return CricketInstruction(
            family=InstFamily.MOP, subclass=MOPSubclass.PCU_BIND,
            opA=(pcu_addr >> 8) & 0xFF, opB=pcu_addr & 0xFF, opC=count)

    # ── 模拟执行 ──

    def execute(self, inst: CricketInstruction) -> Dict:
        self._inst_queue.append(inst)
        self._cycle_count += 1

        result = {'family': inst.family.name, 'subclass': inst.subclass, 'cycles': 1}

        if inst.family == InstFamily.QOP:
            result['ops'] = inst.opA * inst.opB
            if inst.subclass == QOPSubclass.MATMUL:
                result['cycles'] = inst.opA * inst.opB // max(self.pcu_available, 1)
                result['latency'] = f"{result['cycles']} cycles @ {inst.opA}x{inst.opB}"
                self._ops_executed += result['ops']
            elif inst.subclass == QOPSubclass.NORMALIZE:
                total_dim = (inst.opA << 8) | inst.opB
                result['dim'] = total_dim
                result['cycles'] = total_dim // max(self.pcu_available, 1)

        elif inst.family == InstFamily.WOP:
            if inst.subclass == WOPSubclass.FFT_FORWARD:
                levels = inst.opA if inst.opA > 0 else math.ceil(math.log2(self.dim))
                result['levels'] = levels
                result['cycles'] = levels * self.dim // max(self.pcu_available, 1)
            elif inst.subclass == WOPSubclass.SPHERE_PROJECT:
                result['cycles'] = self.dim // max(self.pcu_available, 1)

        elif inst.family == InstFamily.MOP:
            if inst.subclass == MOPSubclass.MOE_ROUTE:
                precision = (inst.opA << 4) | (inst.opB & 0x0F)
                result['precision'] = precision
            elif inst.subclass == MOPSubclass.PCU_BIND:
                addr = (inst.opA << 8) | inst.opB
                result['pcu_addr'] = addr
                result['count'] = inst.opC
                self.pcu_available -= min(inst.opC, self.pcu_available)
            elif inst.subclass == MOPSubclass.PCU_UNBIND:
                self.pcu_available = min(self.pcu_count, self.pcu_available + inst.opC)

        result['pcu_avail'] = self.pcu_available
        return result

    # ── 批量加速 ──

    def accelerate_matmul(self, A: np.ndarray, B: np.ndarray) -> Tuple[np.ndarray, float]:
        inst = self.qop_matmul(A.shape[0], B.shape[1])
        t0 = time.perf_counter()
        C = A @ B
        t1 = time.perf_counter()
        sim = self.execute(inst)
        return C, (t1 - t0) * 1000

    def accelerate_normalize(self, x: np.ndarray) -> Tuple[np.ndarray, float]:
        inst = self.qop_normalize(x.shape[0] if x.ndim == 1 else x.shape[1])
        t0 = time.perf_counter()
        result = x / (np.linalg.norm(x) + 1e-10) if x.ndim == 1 else x
        t1 = time.perf_counter()
        sim = self.execute(inst)
        return result, (t1 - t0) * 1000

    # ── 指令流分析 ──

    def pipeline_utilization(self) -> float:
        if self._cycle_count == 0:
            return 0.0
        return self._ops_executed / (self.pcu_count * self._cycle_count) * 100

    def flush(self):
        self._inst_queue.clear()

    def summary(self) -> str:
        return (f"CricketBridge: dim={self.dim} PCU={self.pcu_available}/{self.pcu_count} "
                f"cycles={self._cycle_count} ops={self._ops_executed} "
                f"util={self.pipeline_utilization():.1f}%")