"""Sandboxed scheduling policy: a Python client for pc_kernel policy.

A policy is text, not code: assignments of arithmetic over a read-only
context snapshot. There is no import, no attribute access, no host call, so a
policy cannot reach the kernel or the process. Refusal is explicit: a bad
weight, a runaway program or a missing output rejects the whole policy and the
caller keeps the weights it already had.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_CANDIDATES = [
    _ROOT / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pc_kernel.dll',
    _ROOT / 'rust' / 'pc_kernel' / 'target' / 'release' / 'libpc_kernel.so',
]

_lib = None
_error = None

CTX_NAMES = [
    'depth', 'latency_ms', 'free_quantum', 'free_pcu', 'free_emram', 'free_qis',
    'load_quantum', 'load_pcu', 'load_emram', 'load_qis',
    'press_quantum', 'press_pcu', 'press_emram', 'press_qis',
    'spent_quantum', 'spent_pcu', 'spent_emram', 'spent_qis',
    'reserved_a', 'reserved_b',
]
OUT_NAMES = ["w_quantum", "w_pcu", "w_emram", "w_qis"]

ERRORS = {
    1: "syntax",
    2: "unknown identifier or target",
    3: "unknown function",
    4: "wrong argument count",
    5: "step budget exceeded",
    6: "program too long",
    7: "too many statements",
    8: "non-finite result",
    9: "weight out of range",
    10: "division by zero",
    11: "output used before assignment",
    12: "output never assigned",
}


def _load():
    global _lib, _error
    if _lib is not None or _error is not None:
        return _lib
    override = os.environ.get('PC_KERNEL_LIB')
    for cand in ([Path(override)] if override else _CANDIDATES):
        if not cand.exists():
            continue
        try:
            lib = ctypes.CDLL(str(cand))
            lib.pc_kernel_abi.restype = ctypes.c_uint32
            if lib.pc_kernel_abi() != 1:
                _error = 'kernel abi mismatch in %s' % cand
                return None
            lib.pc_kernel_policy_eval.restype = ctypes.c_int32
            lib.pc_kernel_policy_eval.argtypes = [
                ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p,
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
            lib.pc_kernel_policy_ctx_len.restype = ctypes.c_size_t
            lib.pc_kernel_policy_ctx_len.argtypes = []
            lib.pc_kernel_policy_budget.restype = ctypes.c_uint64
            lib.pc_kernel_policy_budget.argtypes = []
            _lib = lib
            _error = None
            return _lib
        except Exception as exc:
            _error = '%s: %s' % (type(exc).__name__, exc)
    if _error is None:
        _error = 'pc_kernel shared library not built'
    return None


def available():
    return _load() is not None


def load_error():
    _load()
    return _error


def ctx_len():
    lib = _load()
    return int(lib.pc_kernel_policy_ctx_len()) if lib else 0


def budget():
    lib = _load()
    return int(lib.pc_kernel_policy_budget()) if lib else 0


def make_ctx(**kw):
    """Build the fixed-layout context array; unknown names are refused."""
    vals = [0.0] * len(CTX_NAMES)
    for name, value in kw.items():
        if name not in CTX_NAMES:
            raise KeyError('unknown context field %r' % name)
        vals[CTX_NAMES.index(name)] = float(value)
    return (ctypes.c_double * len(vals))(*vals)


def evaluate(program, ctx):
    """Returns (ok, weights or None, detail, steps)."""
    lib = _load()
    if lib is None:
        raise RuntimeError(load_error())
    weights = (ctypes.c_double * 4)()
    steps = ctypes.c_uint64(0)
    err = ctypes.create_string_buffer(256)
    rc = lib.pc_kernel_policy_eval(program.encode("utf-8"), ctx, weights,
                                   ctypes.byref(steps), err, len(err))
    if rc == 0:
        return True, [float(v) for v in weights], "ok", int(steps.value)
    return False, None, "%s: %s" % (ERRORS.get(rc, rc), err.value.decode("utf-8")), int(steps.value)
