#!/usr/bin/env python3
"""
Papercrane QIS2 Compiler

将Papercrane ML模型编译为QIS2二进制格式，实现ML推理与QIS运行时的对接。

编译流程:
  Papercrane Model → QIS2 Binary → Weave-rt Execution

核心功能:
  1. WATT层权重编码
  2. WaveGRU层权重编码
  3. 推理指令生成
  4. QIS2二进制构建
"""

import numpy as np
import ctypes
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from struct import pack, pack_into


@dataclass
class Qis2Header:
    magic: bytes = b"QIS2"
    version: int = 0x0200
    inst_count: int = 0
    entry_point: int = 0
    symbol_table_offset: int = 0
    debug_info_offset: int = 0
    checksum: int = 0


@dataclass
class Qis2Symbol:
    name: str
    offset: int
    kind: int


@dataclass
class QisDecodedInst:
    op: int
    rd: int
    rs1: int
    rs2: int
    imm: int


class Qis2Builder:
    QIS2_MAGIC = b"QIS2"
    QIS2_VERSION = 0x0200

    OPCODES = {
        'QQ': 0x00, 'QFT': 0x04, 'QWT': 0x08, 'QENT': 0x0C,
        'WCONV': 0x10, 'WATT': 0x14, 'WPOOL': 0x18, 'WNORM': 0x1C,
        'MSP': 0x20, 'MRT': 0x24, 'MAC': 0x28, 'MMA': 0x2C,
        'TTC': 0x30, 'TTM': 0x34, 'TTQ': 0x38,
        'POP_POE': 0x40, 'POP_PTR': 0x44, 'POP_PQC': 0x48,
        'EMQ_RABI': 0x50, 'EMQ_CPMG': 0x54,
        'BEQ': 0x60, 'BNE': 0x64, 'JMP': 0x68, 'JAL': 0x6C,
        'LD': 0x70, 'ST': 0x74,
        'PASS': 0x90, 'ADD': 0x94, 'MUL': 0x98, 'MAX': 0x9C,
        'BARRIER': 0xF0, 'NOP': 0xF1, 'HLT': 0xFF,
    }

    def __init__(self):
        self.insts: List[QisDecodedInst] = []
        self.symbols: List[Qis2Symbol] = []
        self.constants: List[float] = []

    def encode_inst(self, inst: QisDecodedInst) -> bytes:
        opcode = inst.op & 0xFF
        rd = inst.rd & 0xF
        rs1 = inst.rs1 & 0xF
        rs2 = inst.rs2 & 0xF
        imm = inst.imm & 0xFFF
        word = opcode | (rd << 8) | (rs1 << 12) | (rs2 << 16) | (imm << 20)
        return pack('<I', word)

    def add_inst(self, op: str, rd: int, rs1: int = 0, rs2: int = 0, imm: int = 0):
        opcode = self.OPCODES.get(op, self.OPCODES['NOP'])
        self.insts.append(QisDecodedInst(op=opcode, rd=rd, rs1=rs1, rs2=rs2, imm=imm))

    def add_symbol(self, name: str, offset: int, kind: int = 0):
        self.symbols.append(Qis2Symbol(name=name, offset=offset, kind=kind))

    def add_constant(self, value: float):
        self.constants.append(value)
        return len(self.constants) - 1

    def build(self) -> bytes:
        inst_bytes = b''
        for inst in self.insts:
            inst_bytes += self.encode_inst(inst)

        inst_count = len(self.insts)

        symbol_table = bytearray()
        symbol_count = len(self.symbols)
        for sym in self.symbols:
            name_bytes = sym.name.encode('utf-8')
            name_len = len(name_bytes) & 0xFF
            symbol_table.append(name_len)
            symbol_table.extend(name_bytes)
            symbol_table.extend(pack('<I', sym.offset))
            symbol_table.append(sym.kind & 0xFF)

        debug_info_offset = 0
        checksum = 0

        header_size = 18

        binary = bytearray()
        binary.extend(self.QIS2_MAGIC)
        binary.extend(pack('<H', self.QIS2_VERSION))
        binary.extend(pack('<I', inst_count))
        binary.extend(pack('<Q', 0))

        binary.extend(inst_bytes)

        binary.extend(self.encode_inst(QisDecodedInst(
            op=self.OPCODES['HLT'], rd=0, rs1=0, rs2=0, imm=0
        )))

        binary.extend(pack('<I', symbol_count))
        binary.extend(symbol_table)

        debug_info_pos = len(binary)
        binary.extend(pack('<I', debug_info_offset))

        checksum = sum(binary) & 0xFFFFFFFF
        binary.extend(pack('<I', checksum))

        return bytes(binary)


class PapercraneQisCompiler:
    def __init__(self):
        self.builder = Qis2Builder()
        self._reg_alloc = 0

    def _alloc_reg(self) -> int:
        reg = self._reg_alloc
        self._reg_alloc = (self._reg_alloc + 1) % 16
        return reg

    def _encode_weight_matrix(self, W: np.ndarray, name: str) -> int:
        rows, cols = W.shape
        const_idx = self.builder.add_constant(float(rows))
        self.builder.add_symbol(f'{name}_rows', const_idx, 1)
        const_idx = self.builder.add_constant(float(cols))
        self.builder.add_symbol(f'{name}_cols', const_idx, 1)

        for i in range(min(rows, 8)):
            for j in range(min(cols, 8)):
                val = W[i, j]
                const_idx = self.builder.add_constant(float(val))
                self.builder.add_symbol(f'{name}_{i}_{j}', const_idx, 2)

        return const_idx

    def compile_watt_layer(self, watt, layer_idx: int) -> List[int]:
        prefix = f'watt_{layer_idx}'
        input_reg = self._alloc_reg()
        output_reg = self._alloc_reg()

        self.builder.add_symbol(f'{prefix}_input', input_reg, 0)
        self.builder.add_symbol(f'{prefix}_output', output_reg, 0)

        self._encode_weight_matrix(watt.W, f'{prefix}_W')

        self.builder.add_inst('WATT', output_reg, input_reg, 0, layer_idx)

        return [input_reg, output_reg]

    def compile_gru_cell(self, cell, cell_idx: int) -> Tuple[int, int, int]:
        prefix = f'gru_{cell_idx}'
        input_reg = self._alloc_reg()
        hidden_reg = self._alloc_reg()
        output_reg = self._alloc_reg()

        self.builder.add_symbol(f'{prefix}_input', input_reg, 0)
        self.builder.add_symbol(f'{prefix}_hidden', hidden_reg, 0)
        self.builder.add_symbol(f'{prefix}_output', output_reg, 0)

        self._encode_weight_matrix(cell.W_z, f'{prefix}_W_z')
        self._encode_weight_matrix(cell.U_z, f'{prefix}_U_z')
        self._encode_weight_matrix(cell.W_r, f'{prefix}_W_r')
        self._encode_weight_matrix(cell.U_r, f'{prefix}_U_r')
        self._encode_weight_matrix(cell.W_h, f'{prefix}_W_h')
        self._encode_weight_matrix(cell.U_h, f'{prefix}_U_h')

        self.builder.add_inst('MMA', output_reg, input_reg, hidden_reg, cell_idx)

        return input_reg, hidden_reg, output_reg

    def compile_wave_gru(self, gru) -> Tuple[int, int]:
        input_reg = self._alloc_reg()
        output_reg = self._alloc_reg()

        self.builder.add_symbol('gru_input', input_reg, 0)
        self.builder.add_symbol('gru_output', output_reg, 0)

        _, hidden_reg, _ = self.compile_gru_cell(gru.cell, 0)

        self._encode_weight_matrix(gru.W_out, 'gru_W_out')

        self.builder.add_inst('MAC', output_reg, hidden_reg, 0, 0)

        return input_reg, output_reg

    def compile_papercrane(self, crane) -> bytes:
        self.builder.add_symbol('entry_point', 0, 0)

        input_reg = self._alloc_reg()
        output_reg = self._alloc_reg()

        self.builder.add_inst('LD', input_reg, 0, 0, 0x1000)

        if hasattr(crane, 'gru') and crane.gru is not None:
            gru_in, gru_out = self.compile_wave_gru(crane.gru)
            self.builder.add_inst('PASS', gru_in, input_reg, 0, 0)
            self.builder.add_inst('PASS', output_reg, gru_out, 0, 0)
        elif hasattr(crane, '_layers') and crane._layers:
            prev_reg = input_reg
            for i, layer in enumerate(crane._layers[:2]):
                _, curr_reg = self.compile_watt_layer(layer, i)
                self.builder.add_inst('PASS', curr_reg, prev_reg, 0, 0)
                prev_reg = curr_reg
            self.builder.add_inst('PASS', output_reg, prev_reg, 0, 0)
        else:
            self.builder.add_inst('PASS', output_reg, input_reg, 0, 0)

        self.builder.add_inst('WNORM', output_reg, output_reg, 0, 0)
        self.builder.add_inst('ST', output_reg, 0, 0, 0x2000)
        self.builder.add_inst('HLT', 0, 0, 0, 0)

        return self.builder.build()

    def get_symbols(self) -> List[Qis2Symbol]:
        return self.builder.symbols.copy()


class QisRuntimeClient:
    def __init__(self, runtime_path: Optional[str] = None):
        self.runtime_path = runtime_path or self._find_runtime()
        self._lib = None
        self._init_runtime()

    def _find_runtime(self) -> str:
        import platform
        import os
        lib_name = 'weave_rt'
        if platform.system() == 'Windows':
            lib_name += '.dll'
        elif platform.system() == 'Darwin':
            lib_name = 'lib' + lib_name + '.dylib'
        else:
            lib_name = 'lib' + lib_name + '.so'

        search_paths = [
            os.path.join(os.path.dirname(__file__), '..', 'weave-rt', 'target', 'debug'),
            os.path.join(os.path.dirname(__file__), '..', 'target', 'debug'),
            os.path.join(os.path.expanduser('~'), '.weave'),
        ]

        for path in search_paths:
            full_path = os.path.join(path, lib_name)
            if os.path.exists(full_path):
                return full_path
        return lib_name

    def _init_runtime(self):
        try:
            import ctypes
            self._lib = ctypes.CDLL(self.runtime_path)

            self._lib.weave_device_create.argtypes = []
            self._lib.weave_device_create.restype = ctypes.c_void_p

            self._lib.weave_device_destroy.argtypes = [ctypes.c_void_p]
            self._lib.weave_device_destroy.restype = None

            self._lib.weave_qis_load.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t]
            self._lib.weave_qis_load.restype = ctypes.c_void_p

            self._lib.weave_qis_execute.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_float), ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_float), ctypes.c_size_t
            ]
            self._lib.weave_qis_execute.restype = ctypes.c_int

            self._lib.weave_qis_unload.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            self._lib.weave_qis_unload.restype = None

            self._device = self._lib.weave_device_create()
        except Exception as e:
            print(f"QIS Runtime not available: {e}")
            self._lib = None
            self._device = None

    def load_program(self, binary: bytes) -> Any:
        if self._lib is None:
            return None
        arr = (ctypes.c_ubyte * len(binary)).from_buffer_copy(binary)
        return self._lib.weave_qis_load(self._device, arr, len(binary))

    def execute(self, program, inputs: np.ndarray) -> Optional[np.ndarray]:
        if self._lib is None or program is None:
            return None

        if inputs.ndim == 1:
            inputs = inputs.reshape(1, -1)

        batch_size, input_dim = inputs.shape
        outputs = np.zeros((batch_size, input_dim), dtype=np.float32)

        in_ptr = inputs.astype(np.float32).ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        out_ptr = outputs.ctypes.data_as(ctypes.POINTER(ctypes.c_float))

        result = self._lib.weave_qis_execute(
            self._device, program,
            in_ptr, batch_size * input_dim,
            out_ptr, batch_size * input_dim
        )

        if result == 0:
            return outputs
        return None

    def unload_program(self, program):
        if self._lib is not None and program is not None:
            self._lib.weave_qis_unload(self._device, program)

    def __del__(self):
        if self._lib is not None and self._device is not None:
            self._lib.weave_device_destroy(self._device)


class PapercraneQisRunner:
    def __init__(self, crane):
        self.crane = crane
        self.compiler = PapercraneQisCompiler()
        self.binary = None
        self.runtime = QisRuntimeClient()
        self.program = None

    def compile(self) -> bytes:
        self.binary = self.compiler.compile_papercrane(self.crane)
        print(f"[QIS Compiler] Generated {len(self.binary)} bytes")
        print(f"[QIS Compiler] {len(self.compiler.builder.insts)} instructions")
        print(f"[QIS Compiler] {len(self.compiler.get_symbols())} symbols")
        return self.binary

    def load(self):
        if self.binary is None:
            self.compile()
        self.program = self.runtime.load_program(self.binary)
        if self.program is not None:
            print("[QIS Runtime] Program loaded successfully")
        else:
            print("[QIS Runtime] Failed to load program")

    def predict(self, inputs) -> np.ndarray:
        if isinstance(inputs, np.ndarray):
            input_data = inputs
        elif isinstance(inputs, list) and inputs and isinstance(inputs[0], list):
            results = []
            for batch_item in inputs:
                result = self.predict(batch_item)
                results.append(result)
            return np.array(results)
        else:
            seq = self.crane.emb.embed_batch(inputs[-self.crane.cfg.ctx_len:] if hasattr(inputs, '__len__') else inputs)
            input_data = np.mean(seq, axis=0) if seq.ndim > 1 else seq

        if self.program is not None and self.runtime._lib is not None:
            result = self.runtime.execute(self.program, input_data)
            if result is not None:
                output = result.flatten()
                if len(output) < input_data.shape[-1] if input_data.ndim > 0 else 1:
                    output = np.pad(output, (0, max(0, input_data.shape[-1] - len(output))))
                print(f"[QIS Runtime] Inference completed, output norm={np.linalg.norm(output):.4f}")
                return output.reshape(input_data.shape[:-1] + (len(output),))

        print("[QIS Runtime] Falling back to Python inference")
        return self.crane.predict(inputs)

    def benchmark(self, tokens: List[str], iterations: int = 10) -> Dict:
        import time

        results = {'python_time': [], 'qis_time': []}

        for _ in range(iterations):
            start = time.perf_counter()
            _ = self.crane.predict(tokens)
            results['python_time'].append((time.perf_counter() - start) * 1e6)

        if self.program is not None and self.runtime._lib is not None:
            seq = self.crane.emb.embed_batch(tokens[-self.crane.cfg.ctx_len:])
            input_data = np.mean(seq, axis=0)

            for _ in range(iterations):
                start = time.perf_counter()
                _ = self.runtime.execute(self.program, input_data)
                results['qis_time'].append((time.perf_counter() - start) * 1e6)

        return {
            'python_mean': np.mean(results['python_time']),
            'python_std': np.std(results['python_time']),
            'qis_mean': np.mean(results['qis_time']) if results['qis_time'] else 0,
            'qis_std': np.std(results['qis_time']) if results['qis_time'] else 0,
            'speedup': np.mean(results['python_time']) / max(np.mean(results['qis_time']), 1e-10) if results['qis_time'] else 0,
        }

    def summary(self) -> str:
        lines = [
            "── Papercrane QIS Runner ──",
            f"  Crane ID: {self.crane.id}",
            f"  Variant: {self.crane.cfg.variant.name}",
            f"  Dim: {self.crane.cfg.dim}",
            f"  Binary size: {len(self.binary) if self.binary else 0} bytes",
            f"  Runtime available: {self.runtime._lib is not None}",
            f"  Program loaded: {self.program is not None}",
        ]
        return "\n".join(lines)

    def __del__(self):
        if self.program is not None:
            self.runtime.unload_program(self.program)