'''Client for the native two-tier store (pc_kernel tier, N7).

The store lives in the kernel; this module is a client of migration and never
its owner. It names row ids, reads back the measured cost, and can prove where
a row currently lives - but nothing here can make a row move by holding a
reference, which is the whole difference between explicit migration and a
transparent cache.

Two tiers exist on this machine: the hot reservation inside the kernel's own
address space, and a cold file. demote/promote move a row between them; both
are timed and byte-counted inside the kernel, not estimated here.
'''
from __future__ import annotations

import ctypes
import json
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

HOT = 0
COLD = 1
UNKNOWN = -1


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
            lib.pc_kernel_tier_open.restype = ctypes.c_void_p
            lib.pc_kernel_tier_open.argtypes = [ctypes.c_char_p, ctypes.c_char_p,
                                                ctypes.c_size_t, ctypes.c_size_t]
            lib.pc_kernel_tier_open_sized.restype = ctypes.c_void_p
            lib.pc_kernel_tier_open_sized.argtypes = [ctypes.c_char_p, ctypes.c_char_p,
                                                      ctypes.c_size_t, ctypes.c_size_t,
                                                      ctypes.c_size_t]
            lib.pc_kernel_tier_append.restype = ctypes.c_int64
            lib.pc_kernel_tier_append.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                  ctypes.c_size_t]
            lib.pc_kernel_tier_demote.restype = ctypes.c_int64
            lib.pc_kernel_tier_demote.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                  ctypes.c_size_t]
            lib.pc_kernel_tier_promote.restype = ctypes.c_int64
            lib.pc_kernel_tier_promote.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                   ctypes.c_size_t]
            lib.pc_kernel_tier_touch.restype = ctypes.c_int64
            lib.pc_kernel_tier_touch.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                 ctypes.c_size_t]
            lib.pc_kernel_tier_enforce.restype = ctypes.c_int64
            lib.pc_kernel_tier_enforce.argtypes = [ctypes.c_void_p, ctypes.c_double]
            lib.pc_kernel_tier_read_row.restype = ctypes.c_int32
            lib.pc_kernel_tier_read_row.argtypes = [ctypes.c_void_p, ctypes.c_uint64,
                                                    ctypes.c_void_p]
            lib.pc_kernel_tier_demand_read.restype = ctypes.c_int32
            lib.pc_kernel_tier_demand_read.argtypes = [ctypes.c_void_p, ctypes.c_uint64,
                                                       ctypes.c_void_p]
            lib.pc_kernel_tier_tier_of.restype = ctypes.c_int64
            lib.pc_kernel_tier_tier_of.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
            lib.pc_kernel_tier_access_of.restype = ctypes.c_int64
            lib.pc_kernel_tier_access_of.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
            lib.pc_kernel_tier_stats_json.restype = ctypes.c_int64
            lib.pc_kernel_tier_stats_json.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                      ctypes.c_size_t]
            lib.pc_kernel_tier_flush.restype = ctypes.c_int32
            lib.pc_kernel_tier_flush.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_tier_dirty.restype = ctypes.c_uint64
            lib.pc_kernel_tier_dirty.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_tier_open_reporting.restype = ctypes.c_void_p
            lib.pc_kernel_tier_open_reporting.argtypes = [
                ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_size_t,
                ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
            lib.pc_kernel_tier_close.restype = ctypes.c_int32
            lib.pc_kernel_tier_close.argtypes = [ctypes.c_void_p]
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


def _ids(seq):
    '''Ids travel as one contiguous uint64 block. A Python list is not a
    pointer, and building the block in the caller is where an FFI shape error
    would otherwise hide.'''
    arr = np.asarray(seq, dtype=np.uint64).reshape(-1)
    return np.ascontiguousarray(arr)


def open_reported(hot_path, cold_path, dim, hot_capacity, cold_capacity=None):
    '''Open and hand back the reason instead of a bare failure. See
    TierStore.open_reported.'''
    return TierStore.open_reported(hot_path, cold_path, dim, hot_capacity, cold_capacity)


class TierStore:
    '''A two-tier store: rows are addressed by id, and an id reads the same
    wherever it currently is. Close (or flush) writes the ledger, so the next
    open resumes the same rows, the same tiers and the same counters.'''

    def __init__(self, hot_path, cold_path, dim, hot_capacity, cold_capacity=None):
        store, reason = self.open_reported(hot_path, cold_path, dim, hot_capacity,
                                           cold_capacity)
        if store is None:
            raise RuntimeError('tier store refused %s / %s: %s'
                               % (hot_path, cold_path, reason))
        self.__dict__.update(store.__dict__)

    @classmethod
    def open_reported(cls, hot_path, cold_path, dim, hot_capacity, cold_capacity=None):
        '''Open and hand back the reason instead of a bare failure.

        A refusal here is a decision about whether the ledger on disk describes
        these containers, so the caller can only act on it when it is told which
        check failed. Returns (store or None, reason).'''
        lib = _load()
        if lib is None:
            return None, load_error()
        cap = 512
        err = ctypes.create_string_buffer(cap)
        h = lib.pc_kernel_tier_open_reporting(
            str(hot_path).encode('utf-8'), str(cold_path).encode('utf-8'),
            int(dim), int(hot_capacity),
            int(cold_capacity) if cold_capacity is not None else int(hot_capacity) * 8,
            err, cap)
        if not h:
            return None, err.value.decode('utf-8', 'replace')
        store = cls.__new__(cls)
        store._lib = lib
        store.dim = int(dim)
        store.hot_path = str(hot_path)
        store.cold_path = str(cold_path)
        store.ledger_path = str(hot_path) + '.ledger'
        store._h = h
        return store, ''

    # ── ingest ──
    def append(self, rows):
        '''Append a (n, dim) block at the hot tier. Returns the first id, or -1
        when the hot reservation cannot hold the rows.'''
        m = np.ascontiguousarray(rows, dtype=np.float64)
        if m.ndim == 1:
            m = m.reshape(1, -1)
        if m.shape[1] != self.dim:
            raise ValueError('row dim %d != store dim %d' % (m.shape[1], self.dim))
        return int(self._lib.pc_kernel_tier_append(self._h, m.ctypes.data, len(m)))

    # ── reads ──
    def read_row(self, row_id, out=None):
        if out is None:
            out = np.empty(self.dim, dtype=np.float64)
        ok = self._lib.pc_kernel_tier_read_row(self._h, int(row_id), out.ctypes.data)
        if ok != 1:
            raise KeyError('row %r is not resident' % (row_id,))
        return out

    def read_rows(self, ids):
        out = np.empty((len(ids), self.dim), dtype=np.float64)
        flat = out.reshape(-1)
        for k, rid in enumerate(ids):
            self.read_row(rid, out=flat[k * self.dim:(k + 1) * self.dim])
        return out

    def demand_read(self, row_id, out=None):
        '''Read through the demand path: a cold row is promoted first.'''
        if out is None:
            out = np.empty(self.dim, dtype=np.float64)
        ok = self._lib.pc_kernel_tier_demand_read(self._h, int(row_id), out.ctypes.data)
        if ok != 1:
            raise KeyError('row %r is unknown' % (row_id,))
        return out

    # ── migration ──
    def demote(self, ids):
        arr = _ids(ids)
        return int(self._lib.pc_kernel_tier_demote(self._h, arr.ctypes.data, len(arr)))

    def promote(self, ids):
        arr = _ids(ids)
        return int(self._lib.pc_kernel_tier_promote(self._h, arr.ctypes.data, len(arr)))

    def touch(self, ids):
        arr = _ids(ids)
        return int(self._lib.pc_kernel_tier_touch(self._h, arr.ctypes.data, len(arr)))

    def enforce_target(self, hot_ratio):
        return int(self._lib.pc_kernel_tier_enforce(self._h, float(hot_ratio)))

    # ── durability ──
    def flush(self):
        '''Force the row bytes and the ledger to disk. True means the container
        is reopenable: the dirty word is cleared only once the ledger is down.'''
        return int(self._lib.pc_kernel_tier_flush(self._h)) == 1

    def dirty(self):
        '''1 when mutations have happened since the last ledger write. A
        container that is left dirty is refused at the next open, because its
        ledger no longer describes it.'''
        return int(self._lib.pc_kernel_tier_dirty(self._h))

    # ── observation ──
    def tier_of(self, row_id):
        return int(self._lib.pc_kernel_tier_tier_of(self._h, int(row_id)))

    def access_of(self, row_id):
        return int(self._lib.pc_kernel_tier_access_of(self._h, int(row_id)))

    def stats(self):
        buf = ctypes.create_string_buffer(2048)
        got = self._lib.pc_kernel_tier_stats_json(self._h, buf, len(buf))
        if got < 0:
            raise RuntimeError('stats record did not fit the buffer')
        return json.loads(buf.value.decode('utf-8'))

    def close(self):
        if getattr(self, '_h', None):
            self._lib.pc_kernel_tier_close(self._h)
            self._h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
