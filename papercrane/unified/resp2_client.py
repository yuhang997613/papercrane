"""RESP2 client and an independent reference implementation.

Speaks the protocol WITHOUT the native server: the reference executes the same
command set in Python over a deque, so native reply bytes are compared against
a second implementation rather than against themselves. It is an independent
implementation of the same written spec, not an external oracle, and it is
described that way on purpose.
"""
from __future__ import annotations

import ctypes
import socket
from collections import deque

from papercrane.unified import qlog_native as qn

OWNED_KEY = 'wsq'
CRLF = '\r\n'


def request(*args):
    out = ['*%d' % len(args)]
    for a in args:
        b = a if isinstance(a, bytes) else str(a).encode('utf-8')
        out.append('$%d' % len(b))
        out.append(b.decode('latin-1'))
    return (CRLF.join(out) + CRLF).encode('latin-1')


def _bulk(payload):
    return b'$' + str(len(payload)).encode() + b'\r\n' + payload + b'\r\n'


def reference_exec(state, req):
    """Independent implementation of the same command set (Python, deque)."""
    text = req.decode('latin-1')
    if not text.startswith('*'):
        return b'-ERR protocol error\r\n'
    parts = text.split(CRLF)
    try:
        n = int(parts[0][1:])
    except ValueError:
        return b'-ERR protocol error\r\n'
    args = []
    i = 1
    for _ in range(n):
        if i >= len(parts) or not parts[i].startswith('$'):
            return b'-ERR protocol error\r\n'
        ln = int(parts[i][1:])
        args.append(parts[i + 1][:ln].encode('latin-1'))
        i += 2
    if not args:
        return b'-ERR empty command\r\n'
    cmd = args[0].decode('latin-1').upper()
    keyerr = ('-ERR this server owns the queue ' + chr(39) + OWNED_KEY + chr(39) + CRLF).encode('latin-1')
    if cmd == 'PING':
        return b'+PONG\r\n'
    if cmd == 'QUIT':
        return b'+OK\r\n'
    if cmd == 'LLEN':
        if len(args) != 2:
            return b'-ERR LLEN takes one key\r\n'
        if args[1] != OWNED_KEY.encode():
            return keyerr
        return b':' + str(len(state)).encode() + b'\r\n'
    if cmd in ('LPUSH', 'RPUSH'):
        if len(args) < 3:
            return ('-ERR %s takes a key and at least one value' % cmd + CRLF).encode('latin-1')
        if args[1] != OWNED_KEY.encode():
            return keyerr
        for v in args[2:]:
            # RESP2 LPUSH inserts at the HEAD, so LPUSH+LPOP is LIFO and
            # LPUSH+BRPOP is FIFO. Modelling it as an append here was wrong.
            if cmd == 'LPUSH':
                state.appendleft(v)
            else:
                state.append(v)
        return b':' + str(len(state)).encode() + b'\r\n'
    if cmd in ('LPOP', 'RPOP'):
        if len(args) != 2:
            return ('-ERR %s takes one key' % cmd + CRLF).encode('latin-1')
        if args[1] != OWNED_KEY.encode():
            return keyerr
        if not state:
            return b'$-1\r\n'
        return _bulk(state.popleft() if cmd == 'LPOP' else state.pop())
    if cmd == 'ECHO':
        if len(args) != 2:
            return b'-ERR ECHO takes one value\r\n'
        return _bulk(args[1])
    if cmd == 'EXISTS':
        if len(args) != 2:
            return b'-ERR EXISTS takes one key\r\n'
        if args[1] != OWNED_KEY.encode():
            return keyerr
        return b':1\r\n' if state else b':0\r\n'
    if cmd == 'DBSIZE':
        if len(args) != 1:
            return b'-ERR DBSIZE takes no arguments\r\n'
        return b':' + str(len(state)).encode() + b'\r\n'
    if cmd == 'CLIENT':
        return b'+OK\r\n'
    return ('-ERR unknown command ' + chr(39) + cmd + chr(39) + CRLF).encode('latin-1')


def reference_run(stream):
    """Execute a stream with the reference; returns (replies, final state)."""
    state = deque()
    replies = [reference_exec(state, req) for req in stream]
    return replies, list(state)


def native_exec(handle, req, key=OWNED_KEY):
    """Run one request through the native protocol layer over a queue log."""
    lib = qn._load()
    if lib is None:
        raise RuntimeError(qn.load_error())
    lib.pc_kernel_resp_exec.restype = ctypes.c_int32
    lib.pc_kernel_resp_exec.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.c_char_p,
                                        ctypes.c_void_p, ctypes.c_size_t]
    out = ctypes.create_string_buffer(1 << 16)
    rc = lib.pc_kernel_resp_exec(handle, req, len(req), key.encode(), out, len(out))
    if rc < 0:
        raise RuntimeError('native resp layer returned %d' % rc)
    return out.raw[:rc]


def read_reply(sock):
    """Parse exactly one RESP2 reply from the socket."""
    head = b''
    while not head.endswith(b'\r\n'):
        chunk = sock.recv(1)
        if not chunk:
            raise EOFError('connection closed while reading a reply')
        head += chunk
    kind = head[:1]
    if kind in (b'+', b'-', b':'):
        return head
    if kind == b'*':
        n = int(head[1:-2])
        if n < 0:
            return head
        out = head
        for _ in range(n):
            out += read_reply(sock)
        return out
    if kind == b'$':
        n = int(head[1:-2])
        if n < 0:
            return head
        body = b''
        while len(body) < n + 2:
            body += sock.recv(n + 2 - len(body))
        return head + body
    raise ValueError('unknown reply type %r' % head)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port
