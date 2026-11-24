'''Client for the native HNSW builder (pc_kernel hnsw).

The graph comes back in the same shape the Python index already uses:
per-node level, per-level neighbour sets, entry point, top level. Only
construction moves; the existing search code is untouched.
'''
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[2]
_CANDIDATES = [
    _ROOT / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pc_kernel.dll',
    _ROOT / 'rust' / 'pc_kernel' / 'target' / 'release' / 'libpc_kernel.so',
]

_lib = None
_error = None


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
            lib.pc_kernel_hnsw_build.restype = ctypes.c_void_p
            lib.pc_kernel_hnsw_build.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                                 ctypes.c_size_t, ctypes.c_size_t,
                                                 ctypes.c_size_t, ctypes.c_uint32,
                                                 ctypes.c_uint64]
            lib.pc_kernel_hnsw_build_ms.restype = ctypes.c_double
            lib.pc_kernel_hnsw_build_ms.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_hnsw_dist_calls.restype = ctypes.c_uint64
            lib.pc_kernel_hnsw_dist_calls.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_hnsw_entry.restype = ctypes.c_int64
            lib.pc_kernel_hnsw_entry.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_hnsw_top.restype = ctypes.c_int32
            lib.pc_kernel_hnsw_top.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_hnsw_level.restype = ctypes.c_uint32
            lib.pc_kernel_hnsw_level.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            lib.pc_kernel_hnsw_links.restype = ctypes.c_int32
            lib.pc_kernel_hnsw_links.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                                 ctypes.c_size_t, ctypes.c_void_p,
                                                 ctypes.c_size_t]
            lib.pc_kernel_hnsw_drop.restype = ctypes.c_int32
            lib.pc_kernel_hnsw_drop.argtypes = [ctypes.c_void_p]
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


def build(mat, M=16, ef_construction=200, metric='l2', seed=7):
    '''Build the graph natively; returns the graph plus the builder report.'''
    lib = _load()
    if lib is None:
        raise RuntimeError(load_error())
    m = np.ascontiguousarray(mat, dtype=np.float64)
    if m.ndim != 2:
        raise ValueError('expected a (n, dim) block, got %r' % (m.shape,))
    n, dim = m.shape
    code = 0 if metric == 'l2' else 1
    h = lib.pc_kernel_hnsw_build(m.ctypes.data, n, dim, int(M),
                                int(ef_construction), code, int(seed))
    if not h:
        raise RuntimeError('native builder refused %d x %d' % (n, dim))
    cap = max(4 * int(M) + 16, 64)
    buf = (ctypes.c_uint32 * cap)()
    try:
        levels = [int(lib.pc_kernel_hnsw_level(h, i)) for i in range(n)]
        links = []
        for i in range(n):
            per_level = []
            for lvl in range(levels[i] + 1):
                got = lib.pc_kernel_hnsw_links(h, i, lvl, buf, cap)
                if got < 0:
                    raise RuntimeError('native link read failed at node %d' % i)
                per_level.append(set(int(buf[k]) for k in range(got)))
            links.append(per_level)
        return {
            'nodes': n,
            'dim': dim,
            'levels': levels,
            'links': links,
            'entry': int(lib.pc_kernel_hnsw_entry(h)),
            'top_level': int(lib.pc_kernel_hnsw_top(h)),
            'build_ms': float(lib.pc_kernel_hnsw_build_ms(h)),
            'dist_calls': int(lib.pc_kernel_hnsw_dist_calls(h)),
        }
    finally:
        lib.pc_kernel_hnsw_drop(h)

class NativeGraph:
    '''A graph built and QUERIED in the kernel: the handle stays alive, so the
    beam search is the kernel own code rather than a Python control loop over
    kernel calls.'''

    def __init__(self, mat, M=16, ef_construction=200, metric='l2', seed=7):
        lib = _load()
        if lib is None:
            raise RuntimeError(load_error())
        lib.pc_kernel_hnsw_search.restype = ctypes.c_int32
        lib.pc_kernel_hnsw_search.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                              ctypes.c_size_t, ctypes.c_size_t,
                                              ctypes.c_void_p, ctypes.c_void_p]
        lib.pc_kernel_hnsw_dim.restype = ctypes.c_uint64
        lib.pc_kernel_hnsw_dim.argtypes = [ctypes.c_void_p]
        self._lib = lib
        m = np.ascontiguousarray(mat, dtype=np.float64)
        if m.ndim != 2:
            raise ValueError('expected a (n, dim) block, got %r' % (m.shape,))
        self.rows = m
        self.dim = int(m.shape[1])
        code = 0 if metric == 'l2' else 1
        self._h = lib.pc_kernel_hnsw_build(m.ctypes.data, len(m), self.dim,
                                           int(M), int(ef_construction), code,
                                           int(seed))
        if not self._h:
            raise RuntimeError('native builder refused %d x %d'
                               % (len(m), self.dim))
        self.build_ms = float(lib.pc_kernel_hnsw_build_ms(self._h))

    def search(self, q, k=10, ef=64):
        '''Returns (ids, distances) from the kernel query path.'''
        query = np.ascontiguousarray(q, dtype=np.float64).reshape(-1)
        if query.shape[0] != self.dim:
            raise ValueError('query dim %d != graph dim %d'
                             % (query.shape[0], self.dim))
        ids = np.empty(int(k), dtype=np.uint32)
        dists = np.empty(int(k), dtype=np.float64)
        got = self._lib.pc_kernel_hnsw_search(self._h, query.ctypes.data,
                                              int(k), int(ef),
                                              ids.ctypes.data, dists.ctypes.data)
        if got < 0:
            raise RuntimeError('native search refused the query')
        return ids[:got].tolist(), dists[:got]

    def close(self):
        if getattr(self, '_h', None):
            self._lib.pc_kernel_hnsw_drop(self._h)
            self._h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
