'''Client for the native durable queue log (pc_kernel qlog).

Every push and every pop is a CRC-checked record, so reopening the file
replays the exact queue. A torn tail is counted and dropped; a corrupted
record stops replay instead of guessing.
'''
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
            lib.pc_kernel_qlog_open.restype = ctypes.c_void_p
            lib.pc_kernel_qlog_open.argtypes = [ctypes.c_char_p]
            lib.pc_kernel_qlog_push.restype = ctypes.c_int64
            lib.pc_kernel_qlog_push.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                ctypes.c_size_t]
            lib.pc_kernel_qlog_pop.restype = ctypes.c_int64
            lib.pc_kernel_qlog_pop.argtypes = [ctypes.c_void_p]
            for name in ('last', 'peek'):
                fn = getattr(lib, 'pc_kernel_qlog_' + name)
                fn.restype = ctypes.c_int64
                fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
            lib.pc_kernel_qlog_len.restype = ctypes.c_uint64
            lib.pc_kernel_qlog_len.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_qlog_flush.restype = ctypes.c_int32
            lib.pc_kernel_qlog_flush.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_qlog_stats.restype = ctypes.c_int32
            lib.pc_kernel_qlog_stats.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            lib.pc_kernel_qlog_replay.restype = ctypes.c_int32
            lib.pc_kernel_qlog_replay.argtypes = [ctypes.c_void_p]
            lib.pc_kernel_qlog_close.restype = ctypes.c_int32
            lib.pc_kernel_qlog_close.argtypes = [ctypes.c_void_p]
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


class NativeQueue:
    '''FIFO queue whose state is its log.'''

    BUF = 1 << 16

    def __init__(self, path):
        lib = _load()
        if lib is None:
            raise RuntimeError(load_error())
        self._lib = lib
        self.path = str(path)
        self._h = lib.pc_kernel_qlog_open(self.path.encode('utf-8'))
        if not self._h:
            raise RuntimeError('native qlog refused to open %s' % self.path)
        self._buf = (ctypes.c_ubyte * self.BUF)()

    def push(self, payload):
        b = bytes(payload)
        if not b:
            raise ValueError('empty payloads are refused')
        buf = (ctypes.c_ubyte * len(b)).from_buffer_copy(b)
        rc = self._lib.pc_kernel_qlog_push(self._h, buf, len(b))
        if rc < 0:
            raise RuntimeError('native qlog refused a push of %d bytes' % len(b))
        return int(rc)

    def pop(self):
        n = self._lib.pc_kernel_qlog_pop(self._h)
        if n < 0:
            return None
        return self._copy(self._lib.pc_kernel_qlog_last, n)

    def peek(self):
        n = self._lib.pc_kernel_qlog_peek(self._h, self._buf, self.BUF)
        if n < 0:
            return None
        return bytes(self._buf[:n])

    def _copy(self, fn, n):
        got = fn(self._h, self._buf, self.BUF)
        if got < 0:
            return None
        return bytes(self._buf[:n])

    def __len__(self):
        return int(self._lib.pc_kernel_qlog_len(self._h))

    def flush(self):
        return int(self._lib.pc_kernel_qlog_flush(self._h)) == 1

    def replay(self):
        return int(self._lib.pc_kernel_qlog_replay(self._h)) == 1

    def stats(self):
        out = (ctypes.c_uint64 * 7)()
        n = self._lib.pc_kernel_qlog_stats(self._h, out)
        if n != 7:
            raise RuntimeError('native qlog stats returned %d' % n)
        return {'len': out[0], 'pushes': out[1], 'pops': out[2],
                'records_replayed': out[3], 'truncated_bytes': out[4],
                'corrupt': bool(out[5]), 'file_bytes': out[6]}

    def close(self):
        if self._h:
            self._lib.pc_kernel_qlog_close(self._h)
            self._h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
