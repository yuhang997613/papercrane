"""
qis_sim_cycle.py — QIS 周期级硬件仿真器 (Python 模型)
═══════════════════════════════════════════════════════
与 iverilog Verilog 仿真器一一对应的 Python 模型
用于软硬协同验证 (QIS 软件指令流 ↔ RTL 硬件行为)
═══════════════════════════════════════════════════════
对应 RTL: papercrane/sim/*.v
  - weave_top.v (顶层)
  - three_layer_cog_router.v
  - moe_router_v2.v
  - noc_v3_router.v
  - phase_gate_unit.v
  - emram_v2_ctrl.v
═══════════════════════════════════════════════════════
作者: WeaveSummer
版本: v1.0
═══════════════════════════════════════════════════════
"""
import sys
import json
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# ═══════════════════════════════════════════════
# 周期 / 时间模型
# ═══════════════════════════════════════════════
class CycleModel:
    """单周期仿真状态"""
    def __init__(self):
        self.cycle = 0
        self.time_ns = 0.0  # 假设 100 MHz (10 ns/周期)
        self.signals = {}   # 命名信号 → 值
        self.history = []   # 周期历史 [(cycle, signals_dict)]

    def tick(self):
        """推进 1 个时钟周期"""
        # 捕获当前状态
        self.history.append((self.cycle, dict(self.signals)))
        self.cycle += 1
        self.time_ns = self.cycle * 10.0


# ═══════════════════════════════════════════════
# 基础信号类型
# ═══════════════════════════════════════════════
def mask(width):
    return (1 << width) - 1

def sext(val, bits):
    sign = 1 << (bits - 1)
    return (val & mask(bits)) - (val & sign) * 2


# ═══════════════════════════════════════════════
# Three-Layer Cognitive Router
# 对应 three_layer_cog_router.v
# ═══════════════════════════════════════════════
class ThreeLayerCogRouter:
    """
    周期级行为:
      1. 组合逻辑: selected_layer 基于 task_difficulty & time_budget_ms
      2. 时序逻辑: 在 valid_in=1 时, layer1/2/3_active 与 confidence 在下个周期更新
      3. 复位: 异步清零
    """
    def __init__(self, name="three_layer"):
        self.name = name
        # 寄存器
        self.layer1_active = 0
        self.layer2_active = 0
        self.layer3_active = 0
        self.confidence = 0
        # 输入 (由 step() 接收)
        self.task_difficulty = 0
        self.time_budget_ms = 0
        self.features = 0
        self.valid_in = 0
        # 输出 (组合 + 寄存)
        self.selected_layer = 1  # 默认 L2

    def _combinational_layer_select(self):
        """复现 always_comb 块"""
        sel = 1  # 默认 L2
        if self.task_difficulty > 180:
            sel = 0 if self.time_budget_ms < 50 else 2
        elif self.time_budget_ms < 50:
            sel = 0
        return sel

    def step(self, clk_edge: bool, rst_n: bool = 1):
        """
        推进 1 个时钟边沿
        clk_edge: True=上升沿, False=保持
        rst_n: 复位信号 (1=正常, 0=复位)
        """
        # 异步复位
        if not rst_n:
            self.layer1_active = 0
            self.layer2_active = 0
            self.layer3_active = 0
            self.confidence = 0
            self.selected_layer = 1
            return

        if clk_edge:
            # 组合: selected_layer 立即更新
            self.selected_layer = self._combinational_layer_select()
            # 时序: 在 valid_in 后的下个时钟边沿更新活动信号
            if self.valid_in:
                self.layer1_active = 1 if self.selected_layer == 0 else 0
                self.layer2_active = 1 if self.selected_layer == 1 else 0
                self.layer3_active = 1 if self.selected_layer == 2 else 0
                self.confidence = 128

    def set_inputs(self, task_difficulty=0, time_budget_ms=0, features=0, valid_in=0):
        self.task_difficulty = task_difficulty & 0xFFFF
        self.time_budget_ms = time_budget_ms & 0xFFFF
        self.features = features & ((1 << 256) - 1)
        self.valid_in = valid_in & 1

    def snapshot(self):
        return {
            'selected_layer': self.selected_layer,
            'layer1_active': self.layer1_active,
            'layer2_active': self.layer2_active,
            'layer3_active': self.layer3_active,
            'confidence': self.confidence,
            'valid_out': self.valid_in,  # assign valid_out = valid_in
        }


# ═══════════════════════════════════════════════
# MoE Router v2
# 对应 moe_router_v2.v
# ═══════════════════════════════════════════════
class MoERouterV2:
    """
    周期级行为:
      - 复位: 清零所有
      - valid_in=1: 1 周期后, expert_weights 全部置 32, top_k_0/1 = 0/1
      - valid_out = valid_in (组合)
    """
    def __init__(self, name="moe"):
        self.name = name
        self.expert_weights = 0
        self.top_k_0 = 0
        self.top_k_1 = 0
        self.features = 0
        self.valid_in = 0

    def step(self, clk_edge: bool, rst_n: bool = 1):
        if not rst_n:
            self.expert_weights = 0
            self.top_k_0 = 0
            self.top_k_1 = 0
            return

        if clk_edge and self.valid_in:
            # 均匀权重 32
            self.expert_weights = 0
            for i in range(8):
                self.expert_weights |= (32 << (i * 8))
            self.top_k_0 = 0
            self.top_k_1 = 1

    def set_inputs(self, features=0, valid_in=0):
        self.features = features & ((1 << 256) - 1)
        self.valid_in = valid_in & 1

    def snapshot(self):
        return {
            'expert_weights': self.expert_weights,
            'top_k_0': self.top_k_0,
            'top_k_1': self.top_k_1,
            'valid_out': self.valid_in,
        }


# ═══════════════════════════════════════════════
# NoC v3 Router
# 对应 noc_v3_router.v
# ═══════════════════════════════════════════════
class NoCv3Router:
    """
    周期级行为:
      - 5 端口 (N/E/S/W/Local)
      - XY 维序路由, 无冲突
      - 1 周期延迟: flit_in 在下个周期出现在对应输出
    """
    def __init__(self, name="noc"):
        self.name = name
        self.local_x = 0
        self.local_y = 0
        self.flit_in = 0
        self.valid_in = 0
        # 输出
        self.flit_out_n = 0
        self.flit_out_e = 0
        self.flit_out_s = 0
        self.flit_out_w = 0
        self.flit_out_local = 0
        # 组合 valid (在每个周期)
        self.valid_n = 0
        self.valid_e = 0
        self.valid_s = 0
        self.valid_w = 0
        self.valid_local = 0

    def _combinational_route(self):
        dst_x = (self.flit_in >> 15) & 0x1F
        dst_y = (self.flit_in >> 10) & 0x1F
        hit_local = (dst_x == self.local_x) and (dst_y == self.local_y)
        go_e = (dst_x > self.local_x) and not hit_local
        go_w = (dst_x < self.local_x) and not hit_local
        go_n = (dst_x == self.local_x) and (dst_y > self.local_y)
        go_s = (dst_x == self.local_x) and (dst_y < self.local_y)
        go_local = hit_local
        # 假设 credit 总是 1
        return go_n, go_e, go_s, go_w, go_local

    def step(self, clk_edge: bool, rst_n: bool = 1):
        if not rst_n:
            self.flit_out_n = 0; self.flit_out_e = 0
            self.flit_out_s = 0; self.flit_out_w = 0
            self.flit_out_local = 0
            self.valid_n = self.valid_e = self.valid_s = self.valid_w = self.valid_local = 0
            return

        if clk_edge:
            # 组合 valid (依赖于 valid_in)
            go_n, go_e, go_s, go_w, go_local = self._combinational_route()
            self.valid_n = self.valid_in & go_n
            self.valid_e = self.valid_in & go_e
            self.valid_s = self.valid_in & go_s
            self.valid_w = self.valid_in & go_w
            self.valid_local = self.valid_in & go_local
            # 时序: flit 寄存
            if self.valid_n:     self.flit_out_n = self.flit_in
            if self.valid_e:     self.flit_out_e = self.flit_in
            if self.valid_s:     self.flit_out_s = self.flit_in
            if self.valid_w:     self.flit_out_w = self.flit_in
            if self.valid_local: self.flit_out_local = self.flit_in

    def set_inputs(self, flit_in=0, valid_in=0, local_x=0, local_y=0):
        self.flit_in = flit_in & 0xFFFFFF
        self.valid_in = valid_in & 1
        self.local_x = local_x & 0x1F
        self.local_y = local_y & 0x1F

    def snapshot(self):
        return {
            'flit_out_n': self.flit_out_n, 'flit_out_e': self.flit_out_e,
            'flit_out_s': self.flit_out_s, 'flit_out_w': self.flit_out_w,
            'flit_out_local': self.flit_out_local,
            'valid_n': self.valid_n, 'valid_e': self.valid_e,
            'valid_s': self.valid_s, 'valid_w': self.valid_w,
            'valid_local': self.valid_local,
            'ready_out': self.valid_in and (self.valid_n or self.valid_e or
                                             self.valid_s or self.valid_w or self.valid_local),
        }


# ═══════════════════════════════════════════════
# Phase Gate Unit
# 对应 phase_gate_unit.v
# ═══════════════════════════════════════════════
class PhaseGateUnit:
    """
    周期级行为:
      - 复位: 清零 amp_out / phase_out
      - en=1: 1 周期后, amp_out=amp_in, phase_out=phase_in+phase_delta
    """
    def __init__(self, name="phase"):
        self.name = name
        self.amp_in = 0
        self.phase_in = 0
        self.phase_delta = 0
        self.en = 0
        self.amp_out = 0
        self.phase_out = 0

    def step(self, clk_edge: bool, rst_n: bool = 1):
        if not rst_n:
            self.amp_out = 0
            self.phase_out = 0
            return
        if clk_edge and self.en:
            self.amp_out = self.amp_in
            # 相位累加 (16-bit 环绕)
            self.phase_out = (self.phase_in + self.phase_delta) & 0xFFFF

    def set_inputs(self, amp_in=0, phase_in=0, phase_delta=0, en=0):
        self.amp_in = amp_in & 0xFFFF
        self.phase_in = phase_in & 0xFFFF
        self.phase_delta = phase_delta & 0xFFFF
        self.en = en & 1

    def snapshot(self):
        return {
            'amp_out': self.amp_out,
            'phase_out': self.phase_out,
        }


# ═══════════════════════════════════════════════
# eMRAM v2 Controller (简化为无 mem array)
# 对应 emram_v2_ctrl.v
# ═══════════════════════════════════════════════
class EMRAMV2Ctrl:
    """
    周期级行为:
      - wen=1: 1 周期后, rdata 反映该地址 (写后读回)
      - ren=1: 1 周期后, rdata 反映该地址 (从 mem 读)
      - region_id = addr[31:24]
      - 复位: 清零 ready
    """
    def __init__(self, name="emram"):
        self.name = name
        self.addr = 0
        self.wdata = 0
        self.wen = 0
        self.ren = 0
        self.rdata = 0
        self.ready = 0
        self.region_id = 0
        # 简化的 mem 存储 (生产 RTL 中是 eMRAM MTJ 阵列)
        self._mem = {}  # addr → data

    def step(self, clk_edge: bool, rst_n: bool = 1):
        if not rst_n:
            self.rdata = 0
            self.ready = 0
            self.region_id = 0
            return
        if clk_edge:
            if self.wen:
                # 写: 存储到 mem
                self._mem[self.addr] = self.wdata
                # 写后读回 (1 周期延迟)
                self.rdata = self.wdata
                self.region_id = (self.addr >> 24) & 0xFF
                self.ready = 1
            elif self.ren:
                # 读: 从 mem 读 (1 周期延迟)
                self.rdata = self._mem.get(self.addr, 0)
                self.region_id = (self.addr >> 24) & 0xFF
                self.ready = 1
            else:
                self.ready = 0

    def set_inputs(self, addr=0, wdata=0, wen=0, ren=0):
        self.addr = addr & 0xFFFFFFFF
        self.wdata = wdata & 0xFFFFFFFF
        self.wen = wen & 1
        self.ren = ren & 1

    def snapshot(self):
        return {
            'rdata': self.rdata,
            'ready': self.ready,
            'region_id': self.region_id,
        }


# ═══════════════════════════════════════════════
# 256 PCU Mesh 周期级模型 (B1 PCU Mesh Cycle Model)
# 对应 rtl/pcu_mesh/{pcu_tile, pcu_dispatcher, pcu_collector}.v
# ═══════════════════════════════════════════════

# ALU 操作码
PCU_OP_ADD = 0
PCU_OP_SUB = 1
PCU_OP_MUL = 2
PCU_OP_SHL = 3
PCU_OP_SHR = 4
PCU_OP_XOR = 5
PCU_OP_AND = 6
PCU_OP_OR  = 7


def _pcu_alu(opcode: int, opa: int, opb: int) -> int:
    """PCU ALU 运算 (与 pcu_tile.v EXEC 段一一对应)"""
    opa32 = opa & 0xFFFF
    opb32 = opb & 0xFFFF
    if opcode == PCU_OP_ADD:
        return (opa32 + opb32) & 0xFFFFFFFF
    if opcode == PCU_OP_SUB:
        return (opa32 - opb32) & 0xFFFFFFFF
    if opcode == PCU_OP_MUL:
        return (opa32 * opb32) & 0xFFFFFFFF
    if opcode == PCU_OP_SHL:
        return (1 << (opb32 & 0x1F)) if opa32 else 0
    if opcode == PCU_OP_SHR:
        return (1 >> (opb32 & 0x1F)) if opa32 else 0
    if opcode == PCU_OP_XOR:
        return (opa32 ^ opb32) & 0xFFFFFFFF
    if opcode == PCU_OP_AND:
        return (opa32 & opb32) & 0xFFFFFFFF
    if opcode == PCU_OP_OR:
        return (opa32 | opb32) & 0xFFFFFFFF
    return 0xDEADBEEF


class PCUTileModel:
    """
    单个 PCU Tile 周期级模型
    对应 pcu_tile.v (5-state FSM: IDLE→FETCH→EXEC→WRITEBACK→DONE)
    状态机时序:
      cycle 0: IDLE + start=1 → FETCH (锁存操作数)
      cycle 1: FETCH → EXEC
      cycle 2: EXEC → WRITEBACK (计算 acc)
      cycle 3: WRITEBACK → DONE (result ← acc)
      cycle 4: DONE → IDLE (done=1)
    """
    S_IDLE      = 0
    S_FETCH     = 1
    S_EXEC      = 2
    S_WRITEBACK = 3
    S_DONE      = 4

    def __init__(self, pcu_id: int = 0, x_coord: int = 0, y_coord: int = 0):
        self.pcu_id = pcu_id
        self.x_coord = x_coord
        self.y_coord = y_coord
        # 状态
        self.state = self.S_IDLE
        self.op_reg = 0
        self.opa_reg = 0
        self.opb_reg = 0
        self.acc = 0
        self.cycle_cnt = 0
        # 输出
        self.done = 0
        self.result = 0
        # 输入
        self.start = 0
        self.opcode = 0
        self.operand_a = 0
        self.operand_b = 0
        # 用于验证
        self.last_done_cycle = -1
        self.history_done = []  # 记录 (cycle, result) 每次 done 事件

    def step(self, clk_edge: bool, rst_n: bool = 1, cycle: int = 0):
        """推进 1 个时钟边沿"""
        if not rst_n:
            self.state = self.S_IDLE
            self.op_reg = 0
            self.opa_reg = 0
            self.opb_reg = 0
            self.acc = 0
            self.cycle_cnt = 0
            self.done = 0
            self.result = 0
            return
        if not clk_edge:
            return
        # RTL: done <= 0 在每个时钟沿默认
        self.done = 0
        if self.state == self.S_IDLE:
            if self.start:
                self.op_reg = self.opcode & 0x1F
                self.opa_reg = self.operand_a & 0xFFFF
                self.opb_reg = self.operand_b & 0xFFFF
                self.state = self.S_FETCH
        elif self.state == self.S_FETCH:
            self.state = self.S_EXEC
        elif self.state == self.S_EXEC:
            self.acc = _pcu_alu(self.op_reg, self.opa_reg, self.opb_reg)
            self.state = self.S_WRITEBACK
        elif self.state == self.S_WRITEBACK:
            self.result = self.acc & 0xFFFFFFFF
            self.state = self.S_DONE
        elif self.state == self.S_DONE:
            self.done = 1
            self.last_done_cycle = cycle
            self.history_done.append((cycle, self.result))
            self.state = self.S_IDLE

    def set_inputs(self, start: int = 0, opcode: int = 0,
                   operand_a: int = 0, operand_b: int = 0):
        self.start = start & 1
        self.opcode = opcode & 0x1F
        self.operand_a = operand_a & 0xFFFF
        self.operand_b = operand_b & 0xFFFF

    def snapshot(self):
        return {
            'state': self.state,
            'done': self.done,
            'result': self.result,
            'acc': self.acc,
        }


class PCUDispatcherModel:
    """
    周期级 Dispatcher (与 pcu_dispatcher.v 一一对应)
    - 组合逻辑: 根据 task_target_pcu 选通对应 PCU
    - 1 周期握手: task_valid_in → task_ready=1
    """
    def __init__(self, n_pcu: int = 256):
        self.n_pcu = n_pcu
        self.pcu_id_w = max(1, (n_pcu - 1).bit_length())
        # 输入
        self.task_valid_in = 0
        self.task_opcode = 0
        self.task_operand_a = 0
        self.task_operand_b = 0
        self.task_target_pcu = 0
        # 输出 (per-PCU)
        self.task_ready = 0
        self.pcu_starts = [0] * n_pcu
        self.pcu_opcodes = [0] * n_pcu
        self.pcu_opas = [0] * n_pcu
        self.pcu_opbs = [0] * n_pcu

    def step(self, clk_edge: bool, rst_n: bool = 1, cycle: int = 0):
        """组合逻辑输出"""
        if not rst_n:
            self.task_ready = 0
            self.pcu_starts = [0] * self.n_pcu
            self.pcu_opcodes = [0] * self.n_pcu
            self.pcu_opas = [0] * self.n_pcu
            self.pcu_opbs = [0] * self.n_pcu
            return
        if not clk_edge:
            return
        # task_ready: 单周期 ack
        self.task_ready = 1 if self.task_valid_in else 0
        # per-PCU 选通
        tgt = self.task_target_pcu & ((1 << self.pcu_id_w) - 1)
        for i in range(self.n_pcu):
            sel = (tgt == i) and self.task_valid_in
            self.pcu_starts[i] = 1 if sel else 0
            self.pcu_opcodes[i] = self.task_opcode if sel else 0
            self.pcu_opas[i] = self.task_operand_a if sel else 0
            self.pcu_opbs[i] = self.task_operand_b if sel else 0

    def set_inputs(self, task_valid_in: int = 0, task_opcode: int = 0,
                   task_operand_a: int = 0, task_operand_b: int = 0,
                   task_target_pcu: int = 0):
        self.task_valid_in = task_valid_in & 1
        self.task_opcode = task_opcode & 0x1F
        self.task_operand_a = task_operand_a & 0xFFFF
        self.task_operand_b = task_operand_b & 0xFFFF
        self.task_target_pcu = task_target_pcu & ((1 << self.pcu_id_w) - 1)

    def snapshot(self):
        return {
            'task_ready': self.task_ready,
            'n_active': sum(self.pcu_starts),
        }


class PCUCollectorModel:
    """
    周期级 Collector (与 pcu_collector.v 一一对应)
    - done_count 累加所有 PCU 的 done 边沿
    - query_result 返回对应 PCU 的 result 锁存值
    """
    def __init__(self, n_pcu: int = 256):
        self.n_pcu = n_pcu
        # 输入
        self.pcu_dones = [0] * n_pcu
        self.pcu_results = [0] * n_pcu
        self.pcu_dones_prev = [0] * n_pcu  # 边沿检测
        self.query_pcu_id = 0
        # 输出
        self.query_result = 0
        self.query_valid = 0
        self.done_count = 0
        # 历史
        self.done_events = []  # 记录每次 done 计数递增

    def step(self, clk_edge: bool, rst_n: bool = 1, cycle: int = 0):
        if not rst_n:
            self.done_count = 0
            self.query_result = 0
            self.query_valid = 0
            self.pcu_dones_prev = [0] * self.n_pcu
            self.done_events = []
            return
        if not clk_edge:
            return
        # done_count 累加: 统计上升沿的 PCU 数
        rising = 0
        for i in range(self.n_pcu):
            if self.pcu_dones[i] and not self.pcu_dones_prev[i]:
                rising += 1
                self.done_events.append((cycle, i, self.pcu_results[i]))
            self.pcu_dones_prev[i] = self.pcu_dones[i]
        if rising > 0:
            self.done_count = (self.done_count + rising) & 0x1FF
        # query (组合逻辑)
        qid = self.query_pcu_id
        if 0 <= qid < self.n_pcu:
            self.query_result = self.pcu_results[qid] & 0xFFFFFFFF
            self.query_valid = 1
        else:
            self.query_result = 0
            self.query_valid = 0

    def set_inputs(self, pcu_dones: list, pcu_results: list,
                   query_pcu_id: int = 0):
        # 限制到 n_pcu
        for i in range(self.n_pcu):
            self.pcu_dones[i] = pcu_dones[i] & 1 if i < len(pcu_dones) else 0
            self.pcu_results[i] = pcu_results[i] & 0xFFFFFFFF if i < len(pcu_results) else 0
        self.query_pcu_id = query_pcu_id & 0xFF

    def snapshot(self):
        return {
            'done_count': self.done_count,
            'query_result': self.query_result,
            'query_valid': self.query_valid,
        }


class PCUMeshModel:
    """
    256 PCU Mesh 顶层周期级模型
    对应 pcu_mesh_top.v
    集成 Dispatcher + 256 PCU Tiles + Collector
    """
    DEFAULT_MESH_W = 16
    DEFAULT_MESH_H = 16

    def __init__(self, mesh_w: int = 16, mesh_h: int = 16):
        self.mesh_w = mesh_w
        self.mesh_h = mesh_h
        self.n_pcu = mesh_w * mesh_h
        # 子模块
        self.dispatcher = PCUDispatcherModel(self.n_pcu)
        self.tiles = []
        for i in range(self.n_pcu):
            x = i % mesh_w
            y = i // mesh_w
            self.tiles.append(PCUTileModel(pcu_id=i, x_coord=x, y_coord=y))
        self.collector = PCUCollectorModel(self.n_pcu)
        # 顶层信号
        self.task_valid_in = 0
        self.task_opcode = 0
        self.task_operand_a = 0
        self.task_operand_b = 0
        self.task_target_pcu = 0
        self.query_pcu_id = 0
        # 简化子网格电源门控 (tie to 1)
        self.n_submesh = (mesh_w // 4) * (mesh_h // 4)
        self.submesh_power_good = (1 << max(self.n_submesh, 1)) - 1

    def _pcu_id(self, x: int, y: int) -> int:
        return y * self.mesh_w + x

    def step(self, clk_edge: bool, rst_n: bool = 1, cycle: int = 0):
        """推进整个 mesh 1 个时钟边沿"""
        # 1. Dispatcher: 组合逻辑选通
        self.dispatcher.set_inputs(
            self.task_valid_in, self.task_opcode,
            self.task_operand_a, self.task_operand_b,
            self.task_target_pcu
        )
        self.dispatcher.step(clk_edge, rst_n, cycle)
        # 2. PCU tiles: 根据 dispatcher 选通接收 start
        for i, tile in enumerate(self.tiles):
            tile.set_inputs(
                self.dispatcher.pcu_starts[i],
                self.dispatcher.pcu_opcodes[i],
                self.dispatcher.pcu_opas[i],
                self.dispatcher.pcu_opbs[i]
            )
            tile.step(clk_edge, rst_n, cycle)
        # 3. Collector: 收集 done/result
        dones = [t.done for t in self.tiles]
        results = [t.result for t in self.tiles]
        self.collector.set_inputs(dones, results, self.query_pcu_id)
        self.collector.step(clk_edge, rst_n, cycle)

    def set_inputs(self, task_valid_in: int = 0, task_opcode: int = 0,
                   task_operand_a: int = 0, task_operand_b: int = 0,
                   task_target_pcu: int = 0, query_pcu_id: int = 0):
        self.task_valid_in = task_valid_in & 1
        self.task_opcode = task_opcode & 0x1F
        self.task_operand_a = task_operand_a & 0xFFFF
        self.task_operand_b = task_operand_b & 0xFFFF
        self.task_target_pcu = task_target_pcu & 0xFF
        self.query_pcu_id = query_pcu_id & 0xFF

    def snapshot(self):
        return {
            'task_ready': self.dispatcher.task_ready,
            'done_count': self.collector.done_count,
            'query_result': self.collector.query_result,
            'query_valid': self.collector.query_valid,
            'n_pcu_active': sum(1 for t in self.tiles if t.state != 0),
            'n_pcu_done_cycle': sum(1 for t in self.tiles if t.done == 1),
        }


# ═══════════════════════════════════════════════
# 顶层 weave_top
# 对应 weave_top.v
# ═══════════════════════════════════════════════
class WeaveTop:
    """
    顶层: 5 子模块互联
    与 weave_top.v 信号对应
    """
    def __init__(self):
        self.three_layer = ThreeLayerCogRouter()
        self.moe = MoERouterV2()
        self.noc = NoCv3Router()
        self.emram = EMRAMV2Ctrl()
        self.phase = PhaseGateUnit()
        # 顶层信号
        self.task_features = 0
        self.task_difficulty = 0
        self.time_budget_ms = 0
        self.task_valid = 0

    def step(self, clk_edge: bool, rst_n: bool = 1):
        # 1. 设置 three_layer 输入
        self.three_layer.set_inputs(
            self.task_difficulty, self.time_budget_ms,
            self.task_features, self.task_valid
        )
        self.three_layer.step(clk_edge, rst_n)
        tl = self.three_layer.snapshot()

        # 2. MoE 共享 features
        self.moe.set_inputs(self.task_features, self.task_valid)
        self.moe.step(clk_edge, rst_n)

        # 3. NoC 路由 (在 L2 激活时)
        noc_valid = self.task_valid & tl['layer2_active']
        flit_in = self.task_features & 0xFFFFFF
        # local_x/y 默认为 (0,0) (简化)
        self.noc.set_inputs(flit_in, noc_valid, 0, 0)
        self.noc.step(clk_edge, rst_n)

        # 4. eMRAM (独立接口)
        self.emram.step(clk_edge, rst_n)

        # 5. Phase gate (在 L3 激活时)
        self.phase.set_inputs(
            amp_in=(self.task_features >> 0) & 0xFFFF,
            phase_in=(self.task_features >> 16) & 0xFFFF,
            phase_delta=((0 << 12) | (self.task_difficulty & 0xFFF)),
            en=self.task_valid & tl['layer3_active']
        )
        self.phase.step(clk_edge, rst_n)

    def set_inputs(self, task_features=0, task_difficulty=0,
                   time_budget_ms=0, task_valid=0,
                   mem_addr=0, mem_wdata=0, mem_wen=0, mem_ren=0,
                   noc_local_x=0, noc_local_y=0):
        self.task_features = task_features & ((1 << 256) - 1)
        self.task_difficulty = task_difficulty & 0xFFFF
        self.time_budget_ms = time_budget_ms & 0xFFFF
        self.task_valid = task_valid & 1
        self.emram.set_inputs(mem_addr, mem_wdata, mem_wen, mem_ren)
        self.noc.set_inputs(
            self.task_features & 0xFFFFFF,
            self.task_valid,
            noc_local_x, noc_local_y
        )

    def snapshot(self):
        tl = self.three_layer.snapshot()
        moe = self.moe.snapshot()
        noc = self.noc.snapshot()
        emram = self.emram.snapshot()
        phase = self.phase.snapshot()
        return {
            'cycle': None,  # 由 CycleModel 填充
            **tl, **moe, **noc, **emram, **phase
        }


# ═══════════════════════════════════════════════
# 驱动器 / 测试序列
# ═══════════════════════════════════════════════
class QISCycleSim:
    """周期级仿真驱动器"""
    def __init__(self, dut: WeaveTop = None):
        self.dut = dut or WeaveTop()
        self.cycle = 0
        self.rst_n = 0
        self.waveform = []  # [(cycle, snapshot)]
        # 任务队列
        self.task_queue = []

    def reset(self, cycles=3):
        """异步复位 (低 rst_n) 持续 N 个周期"""
        self.rst_n = 0
        for _ in range(cycles):
            self.dut.step(clk_edge=True, rst_n=0)
            self.waveform.append((self.cycle, self.dut.snapshot()))
            self.cycle += 1

    def release_reset(self):
        """释放复位 (rst_n=1)"""
        self.rst_n = 1

    def run_cycles(self, n):
        """运行 N 个时钟周期, 维持当前输入"""
        for _ in range(n):
            self.dut.step(clk_edge=True, rst_n=self.rst_n)
            snap = self.dut.snapshot()
            snap['cycle'] = self.cycle
            self.waveform.append((self.cycle, snap))
            self.cycle += 1

    def drive(self, task_features=0, task_difficulty=0,
              time_budget_ms=0, task_valid=0, hold_cycles=1,
              mem_addr=0, mem_wdata=0, mem_wen=0, mem_ren=0,
              noc_local_x=0, noc_local_y=0):
        """驱动输入, 持续 hold_cycles 个周期"""
        self.dut.set_inputs(
            task_features, task_difficulty, time_budget_ms, task_valid,
            mem_addr, mem_wdata, mem_wen, mem_ren,
            noc_local_x, noc_local_y
        )
        self.run_cycles(hold_cycles)
        # 拉低 task_valid
        self.dut.set_inputs(
            task_features, task_difficulty, time_budget_ms, 0,
            mem_addr, mem_wdata, 0, 0,
            noc_local_x, noc_local_y
        )

    def dump_vcd(self, path, signal_list=None):
        """导出 VCD 格式波形"""
        if signal_list is None:
            signal_list = [
                'selected_layer', 'layer1_active', 'layer2_active', 'layer3_active',
                'confidence', 'valid_out', 'top_k_0', 'top_k_1',
                'valid_n', 'valid_e', 'valid_s', 'valid_w', 'valid_local',
                'flit_out_n', 'flit_out_e', 'flit_out_s', 'flit_out_w', 'flit_out_local',
                'rdata', 'ready', 'region_id',
                'amp_out', 'phase_out'
            ]
        with open(path, 'w') as f:
            f.write(f"$date\n  2026-06-08\n$end\n")
            f.write(f"$version\n  qis_sim_cycle v1.0\n$end\n")
            f.write(f"$timescale 10ns $end\n")
            f.write(f"$scope module top $end\n")
            for sig in signal_list:
                f.write(f"$var wire 32 {sig} {sig} $end\n")
            f.write(f"$upscope $end\n")
            f.write(f"$enddefinitions $end\n")
            f.write(f"$dumpvars\n")
            f.write(f"$end\n")
            for cycle, snap in self.waveform:
                t = cycle * 10  # 10 ns per cycle
                f.write(f"#{t}\n")
                for sig in signal_list:
                    val = snap.get(sig, 0)
                    f.write(f"b{v_val_str(val)} {sig}\n")

    def get_signal_at(self, cycle, signal):
        """查询某周期某信号的值"""
        for c, snap in self.waveform:
            if c == cycle:
                return snap.get(signal, None)
        return None


def v_val_str(val, width=32):
    """格式化 Verilog 值字符串"""
    return format(val & ((1 << width) - 1), f'0{width//4}x')


# ═══════════════════════════════════════════════
# 自检 / Demo
# ═══════════════════════════════════════════════
def selftest():
    """周期级仿真器自检"""
    print("=" * 60)
    print("  QIS 周期级仿真器自检")
    print("=" * 60)

    sim = QISCycleSim()
    sim.reset(3)
    sim.release_reset()

    # Test 1: L1 反射
    sim.drive(task_features=0xAAAA5555AAAA5555AAAA5555AAAA5555AAAA5555AAAA5555AAAA5555AAAA5555,
              task_difficulty=100, time_budget_ms=10, task_valid=1)
    snap = sim.dut.snapshot()
    print(f"[Test 1] L1 reflexive: selected_layer={snap['selected_layer']} (expect 0)")
    assert snap['selected_layer'] == 0, f"FAIL: got {snap['selected_layer']}"

    # Test 2: L2 推理
    sim.drive(task_features=0x12345678_12345678_12345678_12345678_12345678_12345678_12345678_12345678,
              task_difficulty=100, time_budget_ms=200, task_valid=1)
    snap = sim.dut.snapshot()
    print(f"[Test 2] L2 deliberative: selected_layer={snap['selected_layer']} (expect 1)")
    assert snap['selected_layer'] == 1, f"FAIL: got {snap['selected_layer']}"

    # Test 3: L3 元认知
    sim.drive(task_features=0xDEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF,
              task_difficulty=200, time_budget_ms=500, task_valid=1)
    snap = sim.dut.snapshot()
    print(f"[Test 3] L3 meta: selected_layer={snap['selected_layer']} (expect 2)")
    assert snap['selected_layer'] == 2, f"FAIL: got {snap['selected_layer']}"

    # Test 4: eMRAM 写入
    sim.drive(mem_addr=0x10000000, mem_wdata=0xCAFEBABE, mem_wen=1)
    sim.drive(mem_addr=0x10000000, mem_ren=1)
    snap = sim.dut.snapshot()
    print(f"[Test 4] eMRAM: rdata=0x{snap['rdata']:08X} region={snap['region_id']:02X}")
    assert snap['rdata'] == 0xCAFEBABE, f"FAIL: got {snap['rdata']:08X}"
    assert snap['region_id'] == 0x10, f"FAIL: region={snap['region_id']:02X}"

    # Test 5: 复位恢复
    sim.drive(task_features=0x11111111_11111111_11111111_11111111_11111111_11111111_11111111_11111111,
              task_difficulty=150, time_budget_ms=100, task_valid=1)
    sim.reset(2)
    snap = sim.dut.snapshot()
    print(f"[Test 5] After reset: layer1={snap['layer1_active']} layer2={snap['layer2_active']} layer3={snap['layer3_active']}")
    assert snap['layer1_active'] == 0 and snap['layer2_active'] == 0 and snap['layer3_active'] == 0

    print()
    print("=" * 60)
    print(f"  ✓ All {5} self-tests passed")
    print(f"  Total cycles: {sim.cycle}")
    print(f"  Waveform entries: {len(sim.waveform)}")
    print("=" * 60)

    # 输出 VCD
    vcd_path = "qis_sim_cycle.vcd"
    sim.dump_vcd(vcd_path)
    print(f"  VCD: {vcd_path}")
    return True


if __name__ == "__main__":
    selftest()
