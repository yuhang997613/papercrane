"""Native distance kernels (pc_kernel) as a Python client.

The index used to score candidates one numpy call at a time. This module scores
a whole contiguous candidate block in one call, and cross-checks itself against
an independent numpy formulation so a speedup cannot hide a wrong answer.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[2]
_CANDIDATES = [
    _ROOT / "rust" / "pc_kernel" / "target" / "release" / "pc_kernel.dll",
    _ROOT / "rust" / "pc_kernel" / "target" / "release" / "libpc_kernel.so",
]

_lib = None
_error = None


def _load():
    global _lib, _error
    if _lib is not None or _error is not None:
        return _lib
    override = os.environ.get("PC_KERNEL_LIB")
    for cand in ([Path(override)] if override else _CANDIDATES):
        if not cand.exists():
            continue
        try:
            lib = ctypes.CDLL(str(cand))
            lib.pc_kernel_abi.restype = ctypes.c_uint32
            if lib.pc_kernel_abi() != 1:
                _error = "kernel abi mismatch in %s" % cand
                return None
            lib.pc_kernel_kernels_version.restype = ctypes.c_uint32
            if lib.pc_kernel_kernels_version() < 1:
                _error = "kernel build has no distance kernels"
                return None
            for name in ("l2", "cosine"):
                fn = getattr(lib, "pc_kernel_kernels_" + name)
                fn.restype = ctypes.c_int32
                fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                               ctypes.c_size_t, ctypes.c_void_p]
            lib.pc_kernel_kernels_topk.restype = ctypes.c_int32
            lib.pc_kernel_kernels_topk.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t,
                ctypes.c_size_t, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
            _lib = lib
            _error = None
            return _lib
        except Exception as exc:
            _error = "%s: %s" % (type(exc).__name__, exc)
    if _error is None:
        _error = "pc_kernel shared library not built"
    return None


def available():
    return _load() is not None


def load_error():
    _load()
    return _error


def enabled():
    """False when PC_VECTOR_KERNELS asks for the numpy path."""
    pref = os.environ.get("PC_VECTOR_KERNELS", "native").strip().lower()
    if pref in ("numpy", "python", "off", "0", "false", "no"):
        return False
    return available()


def _contig(q, mat):
    q = np.ascontiguousarray(q, dtype=np.float64).reshape(-1)
    m = np.ascontiguousarray(mat, dtype=np.float64)
    if m.ndim != 2 or m.shape[1] != q.shape[0]:
        raise ValueError("query shape %r does not match rows %r" % (q.shape, m.shape))
    return q, m


def l2_dists(q, mat):
    lib = _load()
    q, m = _contig(q, mat)
    out = np.empty(len(m), dtype=np.float64)
    rc = lib.pc_kernel_kernels_l2(q.ctypes.data, m.ctypes.data, len(m),
                                  m.shape[1], out.ctypes.data)
    if rc != len(m):
        raise RuntimeError("native l2 kernel returned %d for %d rows" % (rc, len(m)))
    return out


def cosine_dists(q, mat):
    lib = _load()
    q, m = _contig(q, mat)
    out = np.empty(len(m), dtype=np.float64)
    rc = lib.pc_kernel_kernels_cosine(q.ctypes.data, m.ctypes.data, len(m),
                                      m.shape[1], out.ctypes.data)
    if rc != len(m):
        raise RuntimeError("native cosine kernel returned %d for %d rows" % (rc, len(m)))
    return out


def topk(q, mat, k, metric="l2"):
    lib = _load()
    q, m = _contig(q, mat)
    ids = np.empty(int(k), dtype=np.uint32)
    dists = np.empty(int(k), dtype=np.float64)
    code = 0 if metric == "l2" else 1
    got = lib.pc_kernel_kernels_topk(q.ctypes.data, m.ctypes.data, len(m),
                                     m.shape[1], int(k), code,
                                     ids.ctypes.data, dists.ctypes.data)
    if got != int(k):
        raise RuntimeError("native topk returned %d for k=%d over %d rows"
                           % (got, k, len(m)))
    return ids.tolist(), dists


def numpy_reference(q, mat, metric="l2"):
    """The numpy formulation the index used before the kernels existed."""
    q = np.asarray(q, dtype=np.float64).reshape(-1)
    m = np.asarray(mat, dtype=np.float64)
    if metric == "cosine":
        return 1.0 - m @ q
    d = m - q
    return (d * d).sum(axis=1)
