"""Native vector block storage (pc_kernel vstore) as a Python client.

The index above this file does not change: it still asks for a matrix and a
row. What changes is where the bytes live and what happens when the store fills
up. The native store maps the file once, keeps the base pointer stable, and
appends rows by moving a counter - so the numpy view built at open time stays
valid and the growth path never copies, drops, gc-collects or remaps.

Honest boundaries: capacity is a reservation, not infinite; when it is
exhausted append raises BufferError instead of migrating silently. Bytes reach
the file through the mapping and flush() forces them out.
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
_f64p = ctypes.POINTER(ctypes.c_double)


def _load():
    global _lib, _error
    if _lib is not None or _error is not None:
        return _lib
    override = os.environ.get("PC_KERNEL_LIB")
    cands = [Path(override)] if override else _CANDIDATES
    for cand in cands:
        if not cand.exists():
            continue
        try:
            lib = ctypes.CDLL(str(cand))
            lib.pc_kernel_abi.restype = ctypes.c_uint32
            if lib.pc_kernel_abi() != 1:
                _error = "kernel abi mismatch in %s" % cand
                return None
            lib.pc_kernel_vstore_open.restype = ctypes.c_void_p
            lib.pc_kernel_vstore_open.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_size_t]
            lib.pc_kernel_vstore_open_ro.restype = ctypes.c_void_p
            lib.pc_kernel_vstore_open_ro.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_size_t]
            lib.pc_kernel_vstore_base.restype = ctypes.c_void_p
            lib.pc_kernel_vstore_base.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_vstore_data_ptr.restype = ctypes.c_void_p
            lib.pc_kernel_vstore_data_ptr.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_vstore_header_bytes.restype = ctypes.c_size_t
            lib.pc_kernel_vstore_header_bytes.argtypes = []
            lib.pc_kernel_vstore_append_rows.restype = ctypes.c_int64
            lib.pc_kernel_vstore_append_rows.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
            for name in ("rows", "capacity", "map_events", "hash"):
                fn = getattr(lib, "pc_kernel_vstore_" + name)
                fn.restype = ctypes.c_uint64
                fn.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_vstore_flush.restype = ctypes.c_int32
            lib.pc_kernel_vstore_flush.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_vstore_read_row.restype = ctypes.c_int32
            lib.pc_kernel_vstore_read_row.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p]
            lib.pc_kernel_vstore_close.restype = ctypes.c_int32
            lib.pc_kernel_vstore_close.argtypes = [ctypes.c_void_p]
            _lib = lib
            _error = None
            return _lib
        except Exception as exc:
            _error = "%s: %s" % (type(exc).__name__, exc)
    if _error is None:
        _error = "pc_kernel shared library not built (cargo build --release in rust/pc_kernel)"
    return None


def available():
    return _load() is not None


def load_error():
    _load()
    return _error


def fnv1a64(data):
    """Independent FNV-1a; must agree with the native implementation."""
    h = 0xCBF29CE484222325
    for byte in bytes(data):
        h ^= byte
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


class NativeVectorBlock:
    """File-backed, zero-copy-growing vector block."""

    def __init__(self, path, dim, capacity_rows, read_only=False):
        lib = _load()
        if lib is None:
            raise RuntimeError(load_error())
        self._lib = lib
        self.path = str(path)
        self.dim = int(dim)
        self.capacity_rows = int(capacity_rows)
        # read_only is a real read-only mapping of the file, not a flag we
        # promise to respect: the kernel opens the view with read access only
        self.read_only = bool(read_only)
        opener = lib.pc_kernel_vstore_open_ro if self.read_only else lib.pc_kernel_vstore_open
        self._s = opener(self.path.encode("utf-8"), self.dim, self.capacity_rows)
        if not self._s:
            raise RuntimeError("native vstore refused to open %s" % self.path)
        self.header_bytes = int(lib.pc_kernel_vstore_header_bytes())
        base = lib.pc_kernel_vstore_data_ptr(self._s)
        if not base:
            raise RuntimeError("native vstore returned no data pointer")
        buf = (ctypes.c_double * (self.dim * self.capacity_rows)).from_address(base)
        self._full = np.ctypeslib.as_array(buf).reshape(self.capacity_rows, self.dim)

    # ------------------------------------------------------------- reading
    @property
    def rows(self):
        return int(self._lib.pc_kernel_vstore_rows(self._s))

    def matrix(self):
        """A view of exactly the committed rows: correct length for the index,
        zero copy, and stable for the lifetime of the store."""
        return self._full[: self.rows]

    def row(self, i):
        return self._full[i]

    def base_ptr(self):
        """The data pointer. Stable for the life of the store - that stability
        is what removes the remap from the growth path."""
        return int(self._lib.pc_kernel_vstore_data_ptr(self._s))

    def hash_native(self):
        return int(self._lib.pc_kernel_vstore_hash(self._s))

    def map_events(self):
        return int(self._lib.pc_kernel_vstore_map_events(self._s))

    # ------------------------------------------------------------- writing
    def append(self, vec):
        return self.append_many(np.asarray(vec, dtype=np.float64).reshape(1, -1))

    def append_many(self, arr):
        if self.read_only:
            raise BufferError('this store was opened read-only')
        a = np.ascontiguousarray(arr, dtype=np.float64)
        if a.ndim != 2 or a.shape[1] != self.dim:
            raise ValueError("expected (n, %d) float64, got %r" % (self.dim, a.shape))
        start = self._lib.pc_kernel_vstore_append_rows(self._s, a.ctypes.data, len(a))
        if start < 0:
            raise BufferError(
                "native store refused %d rows: capacity %d, rows %d (no silent migration)"
                % (len(a), self.capacity_rows, self.rows)
            )
        return int(start)

    def flush(self):
        return int(self._lib.pc_kernel_vstore_flush(self._s)) == 1

    def stats(self):
        return {
            "rows": self.rows,
            "capacity_rows": int(self._lib.pc_kernel_vstore_capacity(self._s)),
            "dim": self.dim,
            "map_events": self.map_events(),
            "base_ptr": self.base_ptr(),
            "hash": self.hash_native(),
        }

    def close(self):
        if self._s:
            self._lib.pc_kernel_vstore_close(self._s)
            self._s = None
            self._full = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
