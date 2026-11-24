# redis_server.py - papercrane.unified self-built redis (v0.16).
#
# A small RESP2-compatible redis implemented with ONLY the standard
# library, covering exactly the list-ops surface that MessageBus (redis
# backend) and RedisTxCoordinator speak:
#
#   server: MiniRedisServer - TCP server speaking RESP2 (PING ECHO SELECT
#     FLUSHALL DEL EXISTS TYPE LPUSH RPUSH LPOP RPOP BRPOP RPOPLPUSH
#     LRANGE LLEN). BRPOP blocks with a timeout (10ms poll granularity).
#     Thread-safe: one condition per store, notify on every push.
#
#   client: MiniRedisClient - minimal RESP2 client with the same method
#     surface as the redis-py client used elsewhere (lpush/rpush/lpop/
#     rpop/brpop/rpoplpush/lrange/llen/delete/exists/flushall/ping), so
#     probe_redis_store can hand it to MessageBus as the shared store.
#
# Why: the queue/2PC layer must not depend on an external redis install.
# probe_redis_store(url) now tries, in order: official redis-py against
# the endpoint ('real-redis'), the self-built RESP2 client against the
# endpoint ('self-redis'), and reports 'unreachable:<reason>' otherwise -
# so the 'real TCP redis' path is exercised end-to-end by a redis we own.
from __future__ import annotations

import socket
import socketserver
import threading
import time
from collections import deque


def _b(v):
    """Encode str/int payloads to bytes for the wire."""
    if isinstance(v, bytes):
        return v
    if isinstance(v, str):
        return v.encode('utf-8')
    if isinstance(v, int):
        return str(v).encode('utf-8')
    return str(v).encode('utf-8')


def _read_command(f):
    """Read one RESP2 command from a buffered reader -> list of bytes."""
    line = f.readline()
    if not line:
        return None
    line = line.rstrip(b'\r\n')
    if not line:
        return _read_command(f)
    if line.startswith(b'*'):
        try:
            n = int(line[1:])
        except ValueError:
            return None
        if n <= 0:
            return []
        args = []
        for _ in range(n):
            bl = f.readline()
            if not bl:
                return None
            bl = bl.rstrip(b'\r\n')
            if not bl.startswith(b'$'):
                return None
            try:
                ln = int(bl[1:])
            except ValueError:
                return None
            data = f.read(ln + 2)  # payload + CRLF
            if len(data) < ln:
                return None
            args.append(data[:ln])
        return args
    return line.split()  # inline command


class MiniRedisServer:
    """Self-built RESP2 redis (list-ops subset) on a TCP port."""

    def __init__(self, host='127.0.0.1', port=0):
        self.host = str(host)
        self.port = int(port)
        self._lock = threading.Condition()
        self._data = {}          # key -> deque[bytes]
        self._srv = None
        self._thread = None

    # ------------------------------------------------------------- data
    def _push(self, key, values, left):
        with self._lock:
            dq = self._data.setdefault(_b(key), deque())
            for v in values:
                if left:
                    dq.appendleft(_b(v))
                else:
                    dq.append(_b(v))
            self._lock.notify_all()
            return len(dq)

    def _pop(self, key, left):
        with self._lock:
            dq = self._data.get(_b(key))
            if dq is None or not dq:
                return None
            v = dq.popleft() if left else dq.pop()
            if not dq:
                self._data.pop(_b(key), None)
            return v

    def _brpop(self, keys, timeout):
        deadline = time.time() + max(0.0, float(timeout))
        while True:
            with self._lock:
                for k in keys:
                    kb = _b(k)
                    dq = self._data.get(kb)
                    if dq is not None and dq:
                        v = dq.pop()
                        if not dq:
                            self._data.pop(kb, None)
                        return kb, v
                if time.time() >= deadline:
                    return None
                self._lock.wait(0.05)

    # -------------------------------------------------------------- resp
    @staticmethod
    def _enc_int(n):
        return b':' + str(int(n)).encode('utf-8') + b'\r\n'

    @staticmethod
    def _enc_bulk(v):
        if v is None:
            return b'$-1\r\n'
        vb = _b(v)
        return b'$' + str(len(vb)).encode('utf-8') + b'\r\n' + vb + b'\r\n'

    @staticmethod
    def _enc_array(items):
        out = [b'*' + str(len(items)).encode('utf-8') + b'\r\n']
        for it in items:
            out.append(it)
        return b''.join(out)

    @staticmethod
    def _enc_err(msg):
        return b'-ERR ' + _b(msg) + b'\r\n'

    # ---------------------------------------------------------- dispatch
    def _dispatch(self, args, out):
        if not args:
            out.write(b'\r\n')
            return
        cmd = args[0].upper()
        a = args[1:]
        try:
            if cmd == b'PING':
                out.write(b'+PONG\r\n' if not a
                          else self._enc_bulk(a[0]))
            elif cmd == b'ECHO':
                out.write(self._enc_bulk(a[0] if a else b''))
            elif cmd == b'SELECT':
                out.write(b'+OK\r\n')
            elif cmd == b'FLUSHALL':
                with self._lock:
                    self._data.clear()
                    self._lock.notify_all()
                out.write(b'+OK\r\n')
            elif cmd == b'DEL':
                n = 0
                with self._lock:
                    for k in a:
                        if self._data.pop(_b(k), None) is not None:
                            n += 1
                out.write(self._enc_int(n))
            elif cmd == b'EXISTS':
                n = 0
                with self._lock:
                    for k in a:
                        if _b(k) in self._data:
                            n += 1
                out.write(self._enc_int(n))
            elif cmd == b'TYPE':
                with self._lock:
                    out.write(self._enc_bulk(
                        'list' if _b(a[0]) in self._data else 'none'))
            elif cmd in (b'LPUSH', b'RPUSH'):
                if len(a) < 2:
                    out.write(self._enc_err('wrong number of args'))
                    return
                n = self._push(a[0], a[1:], left=(cmd == b'LPUSH'))
                out.write(self._enc_int(n))
            elif cmd in (b'LPOP', b'RPOP'):
                v = self._pop(a[0], left=(cmd == b'LPOP')) if a else None
                out.write(self._enc_bulk(v))
            elif cmd == b'RPOPLPUSH':
                if len(a) < 2:
                    out.write(self._enc_err('wrong number of args'))
                    return
                v = self._pop(a[0], left=False)
                if v is None:
                    out.write(b'$-1\r\n')
                else:
                    self._push(a[1], [v], left=False)
                    out.write(self._enc_bulk(v))
            elif cmd == b'LRANGE':
                if len(a) < 3:
                    out.write(self._enc_err('wrong number of args'))
                    return
                start = int(a[1])
                stop = int(a[2])
                with self._lock:
                    dq = self._data.get(_b(a[0]))
                    items = list(dq) if dq else []
                if stop < 0:
                    stop = len(items) - 1
                items = items[start:stop + 1]
                out.write(self._enc_array([self._enc_bulk(x)
                                           for x in items]))
            elif cmd == b'LLEN':
                with self._lock:
                    dq = self._data.get(_b(a[0]))
                    out.write(self._enc_int(len(dq) if dq else 0))
            elif cmd == b'BRPOP':
                timeout = float(a[-1]) if len(a) >= 2 else 0.0
                keys = a[:-1] if len(a) >= 2 else a
                res = self._brpop([k.decode('utf-8', 'replace')
                                   for k in keys], timeout)
                if res is None:
                    out.write(b'*-1\r\n')
                else:
                    out.write(self._enc_array(
                        [self._enc_bulk(res[0]), self._enc_bulk(res[1])]))
            else:
                out.write(self._enc_err('unknown command ' + cmd.decode(
                    'utf-8', 'replace')))
        except Exception as e:
            out.write(self._enc_err(str(e)[:200]))

    # --------------------------------------------------------- lifecycle
    def _serve_conn(self, conn):
        try:
            conn.settimeout(300.0)
            f = conn.makefile('rb')
            out = conn.makefile('wb')
            while True:
                try:
                    cmd = _read_command(f)
                except Exception:
                    break
                if cmd is None:
                    break
                self._dispatch(cmd, out)
                try:
                    out.flush()
                except Exception:
                    break
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def start(self):
        """Bind and serve in a daemon thread. Returns self."""
        if self._srv is None:
            class _Srv(socketserver.ThreadingTCPServer):
                allow_reuse_address = True
                daemon_threads = True
            self._srv = _Srv((self.host, self.port), _ConnHandler)
            self._srv.server = self
            self.host, self.port = self._srv.server_address[:2]
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._srv.serve_forever,
                                            daemon=True,
                                            name='mini-redis')
            self._thread.start()
        return self

    def stop(self):
        if self._srv is not None:
            try:
                self._srv.shutdown()
            except Exception:
                pass
            try:
                self._srv.server_close()
            except Exception:
                pass
            self._srv = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        return self

    @property
    def url(self):
        return 'redis://%s:%d' % (self.host, self.port)


class _ConnHandler(socketserver.StreamRequestHandler):
    """One thread per connection; delegates to the owning server."""

    def handle(self):
        srv = getattr(self.server, 'server', None)
        if srv is not None:
            srv._serve_conn(self.connection)


class MiniRedisClient:
    """Minimal RESP2 client with the redis-py method surface MessageBus
    and RedisTxCoordinator use. Thread-safe (one lock per client)."""

    def __init__(self, host='127.0.0.1', port=6379, timeout=5.0):
        self.host = str(host)
        self.port = int(port)
        self.timeout = float(timeout)
        self._sock = None
        self._f = None
        self._lock = threading.Lock()
        self._connect()

    def _connect(self):
        self._sock = socket.create_connection((self.host, self.port),
                                              timeout=self.timeout)
        self._f = self._sock.makefile('rb')

    def _read_reply(self):
        line = self._f.readline()
        if not line:
            raise ConnectionError('mini-redis closed')
        line = line.rstrip(b'\r\n')
        if not line:
            return self._read_reply()
        t, rest = line[:1], line[1:]
        if t == b'+':
            return rest
        if t == b'-':
            raise RuntimeError('mini-redis error: %s'
                               % rest.decode('utf-8', 'replace'))
        if t == b':':
            return int(rest)
        if t == b'$':
            n = int(rest)
            if n < 0:
                return None
            data = self._f.read(n + 2)
            return data[:n]
        if t == b'*':
            n = int(rest)
            if n < 0:
                return None
            return [self._read_reply() for _ in range(n)]
        return rest

    def _cmd(self, *args):
        with self._lock:
            parts = [b'*' + str(len(args)).encode('utf-8') + b'\r\n']
            for a in args:
                ab = _b(a)
                parts.append(b'$' + str(len(ab)).encode('utf-8')
                             + b'\r\n' + ab + b'\r\n')
            self._sock.sendall(b''.join(parts))
            return self._read_reply()

    # -------------------------------------------- redis-py surface
    def ping(self):
        return self._cmd('PING') == b'PONG'

    def lpush(self, key, *values):
        return self._cmd('LPUSH', key, *values)

    def rpush(self, key, *values):
        return self._cmd('RPUSH', key, *values)

    def lpop(self, key):
        return self._cmd('LPOP', key)

    def rpop(self, key):
        return self._cmd('RPOP', key)

    def brpop(self, key, timeout=1):
        res = self._cmd('BRPOP', key, int(max(0, timeout)))
        if res is None:
            return None
        return res[0], res[1]

    def rpoplpush(self, src, dst):
        return self._cmd('RPOPLPUSH', src, dst)

    def lrange(self, key, start=0, stop=-1):
        return self._cmd('LRANGE', key, start, stop)

    def llen(self, key):
        return self._cmd('LLEN', key)

    def delete(self, *keys):
        return self._cmd('DELETE', *keys)

    def exists(self, key):
        return self._cmd('EXISTS', key)

    def flushall(self):
        return self._cmd('FLUSHALL') == b'OK'

    def close(self):
        try:
            if self._sock is not None:
                self._sock.close()
        except Exception:
            pass
        self._sock = None
