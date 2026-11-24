"""Adapter for the native execution service.

Nothing here changes the application or the kernel API: this is a NEW thin
client that submits work to the binary. The service works in the kernel own
virtual memory and runs its tasks on the kernel own thread pool, so Python
submits and observes rather than performs.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import numpy as np

from papercrane.unified import policy_sandbox as _ps

_BOUND = False


def _lib():
    global _BOUND
    lib = _ps._load()
    if lib is None or _BOUND:
        return lib
    lib.pc_kernel_service_open.restype = ctypes.c_void_p
    lib.pc_kernel_service_open.argtypes = [ctypes.c_char_p, ctypes.c_size_t,
                                           ctypes.c_size_t, ctypes.c_size_t,
                                           ctypes.c_size_t]
    lib.pc_kernel_service_submit.restype = ctypes.c_int64
    lib.pc_kernel_service_submit.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    lib.pc_kernel_service_wait.restype = ctypes.c_int32
    lib.pc_kernel_service_wait.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.pc_kernel_service_results.restype = ctypes.c_int64
    lib.pc_kernel_service_results.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    lib.pc_kernel_service_stats.restype = ctypes.c_int32
    lib.pc_kernel_service_stats.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_service_data_ptr.restype = ctypes.c_void_p
    lib.pc_kernel_service_data_ptr.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_service_flush.restype = ctypes.c_int32
    lib.pc_kernel_service_flush.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_service_close.restype = ctypes.c_int32
    lib.pc_kernel_service_close.argtypes = [ctypes.c_void_p]
    _BOUND = True
    return lib


def available():
    return _lib() is not None


class NativeExecutionService:
    """Submit rows; the kernel stores them and runs one task per row."""

    def __init__(self, path, dim, capacity_rows, workers=4, passes=1):
        lib = _lib()
        if lib is None:
            raise RuntimeError(_ps.load_error())
        self._lib = lib
        self.path = str(path)
        self.dim = int(dim)
        self.capacity_rows = int(capacity_rows)
        self.passes = int(passes)
        self._h = lib.pc_kernel_service_open(self.path.encode(), self.dim,
                                             self.capacity_rows, int(workers),
                                             self.passes)
        if not self._h:
            raise RuntimeError("native service refused to open %s" % self.path)

    def submit(self, rows):
        a = np.ascontiguousarray(rows, dtype=np.float64)
        if a.ndim != 2 or a.shape[1] != self.dim:
            raise ValueError("expected (n, %d), got %r" % (self.dim, a.shape))
        start = self._lib.pc_kernel_service_submit(self._h, a.ctypes.data, len(a))
        if start < 0:
            raise BufferError("native service refused %d rows (capacity %d)"
                              % (len(a), self.capacity_rows))
        return int(start)

    def wait(self, timeout_ms=30000):
        return int(self._lib.pc_kernel_service_wait(self._h, int(timeout_ms))) == 1

    def results(self, n=None):
        take = int(n) if n is not None else self.stats()["rows"]
        out = np.empty(take, dtype=np.float64)
        got = self._lib.pc_kernel_service_results(self._h, out.ctypes.data, take)
        if got < 0:
            raise RuntimeError("native service returned no results")
        return out[:got]

    def stats(self):
        vals = (ctypes.c_uint64 * 5)()
        if self._lib.pc_kernel_service_stats(self._h, vals) != 5:
            raise RuntimeError("native service stats failed")
        return {"submitted": vals[0], "completed": vals[1], "peak_workers": vals[2],
                "live_workers": vals[3], "rows": vals[4]}

    def data_ptr(self):
        return int(self._lib.pc_kernel_service_data_ptr(self._h))

    def rows_view(self):
        """A numpy view over the kernel memory: the bytes never move."""
        n = self.stats()["rows"]
        buf = (ctypes.c_double * (n * self.dim)).from_address(self.data_ptr())
        return np.ctypeslib.as_array(buf).reshape(n, self.dim)

    def flush(self):
        return int(self._lib.pc_kernel_service_flush(self._h)) == 1

    def close(self):
        if self._h:
            self._lib.pc_kernel_service_close(self._h)
            self._h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
