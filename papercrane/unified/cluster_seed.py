# cluster_seed.py - papercrane.unified LAN seed/discovery for the
# multi-machine scheduler (v1.0.0).
#
# The remote-executor protocol already knows how to run an envelope on a
# node; what was missing is how nodes FIND each other on a LAN. This
# module adds the seed layer:
#
#   SeedRegistry(root)          HTTP seed service
#       POST /seed/v1/announce {node_id, url, tags} -> {'peers': [...]}
#       GET  /seed/v1/peers                          -> {'peers': [...]}
#       GET  /seed/v1/health                         -> {'ok': True, ...}
#       peers expire after ttl_s (default 120) so dead nodes drop out.
#
#   SeedClient(url)             announce() / peers() / health()
#   SeedNode(manager_root, registry_url)  = NodeRpcServer + heartbeat
#       thread: announces its LAN-reachable URL and keeps it fresh.
#
# lan_ip() picks the local LAN address (no traffic is sent) so nodes
# advertise an address their peers can actually dial; the registry binds
# 0.0.0.0 by default.
from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROTOCOL = 'papercrane.seed.v1'


def lan_ip():
    """Best-effort local LAN IPv4 (no packets are actually sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        return s.getsockname()[0]
    except Exception:
        return '127.0.0.1'
    finally:
        try:
            s.close()
        except Exception:
            pass


class SeedError(Exception):
    pass


class SeedRegistry:
    """LAN seed/discovery service (HTTP, stdlib only)."""

    def __init__(self, root=None, host='0.0.0.0', port=0, ttl_s=120.0):
        self.root = Path(root) if root else None
        self.host = str(host)
        self.port = int(port)
        self.ttl_s = float(ttl_s)
        self._peers = {}
        # RLock: announce() holds the lock while collecting the peer list
        self._lock = threading.RLock()
        self._srv = None
        self._thread = None

    # ---------------------------------------------------------- registry
    def announce(self, node_id, url, tags=None, meta=None, urls=None):
        with self._lock:
            ulist = [str(u) for u in (urls or []) if u]
            if url and str(url) not in ulist:
                ulist.insert(0, str(url))
            self._peers[str(node_id)] = {
                'node_id': str(node_id), 'url': str(url),
                'urls': ulist or [str(url)],
                'tags': list(tags or []), 'meta': dict(meta or {}),
                'ts': time.time()}
            return self.peers()

    def beat(self, node_id):
        with self._lock:
            p = self._peers.get(str(node_id))
            if p is not None:
                p['ts'] = time.time()
                return True
        return False

    def drop(self, node_id):
        with self._lock:
            return self._peers.pop(str(node_id), None) is not None

    def peers(self, exclude=None):
        now = time.time()
        with self._lock:
            dead = [k for k, v in self._peers.items()
                    if now - v['ts'] > self.ttl_s]
            for k in dead:
                self._peers.pop(k, None)
            out = [dict(v, age_s=round(now - v['ts'], 2))
                   for v in self._peers.values()
                   if v['node_id'] != exclude]
        return sorted(out, key=lambda x: x['node_id'])

    def save(self):
        if self.root is None:
            return None
        self.root.mkdir(parents=True, exist_ok=True)
        p = self.root / 'seeds.json'
        with open(str(p), 'w', encoding='utf-8', newline='') as f:
            f.write(json.dumps(self.peers(), ensure_ascii=False, indent=1))
        return p

    # -------------------------------------------------------------- http
    def _handler(self):
        reg = self

        class _H(BaseHTTPRequestHandler):
            def _send(self, code, obj):
                body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(int(code))
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_GET(self):
                path = self.path.rstrip('/')
                if path.endswith('/seed/v1/peers'):
                    self._send(200, {'protocol': PROTOCOL,
                                     'peers': reg.peers()})
                elif path.endswith('/seed/v1/health'):
                    self._send(200, {'ok': True, 'protocol': PROTOCOL,
                                     'peers': len(reg.peers()),
                                     'ttl_s': reg.ttl_s})
                else:
                    self._send(404, {'error': 'not-found'})

            def do_POST(self):
                path = self.path.rstrip('/')
                if not path.endswith('/seed/v1/announce'):
                    self._send(404, {'error': 'not-found'})
                    return
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    req = json.loads((self.rfile.read(n) if n else b'{}')
                                     .decode('utf-8'))
                except Exception as e:
                    self._send(400, {'error': 'bad-request: %s' % (e,)})
                    return
                if req.get('protocol') not in (None, PROTOCOL):
                    self._send(400, {'error': 'unsupported protocol'})
                    return
                if not req.get('node_id') or not req.get('url'):
                    self._send(400, {'error': 'node_id and url required'})
                    return
                peers = reg.announce(req['node_id'], req['url'],
                                     req.get('tags'), req.get('meta'),
                                     req.get('urls'))
                reg.save()
                self._send(200, {'protocol': PROTOCOL, 'peers': peers})

            def log_message(self, *a):
                pass

        return _H

    def start(self):
        if self._srv is None:
            self._srv = ThreadingHTTPServer((self.host, self.port),
                                            self._handler())
            self._srv.daemon_threads = True
            self.host, self.port = self._srv.server_address[:2]
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._srv.serve_forever,
                                            daemon=True, name='seed-reg')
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
        """Dialable URL: a wildcard bind (0.0.0.0/::) is advertised as the
        local LAN address, because clients cannot connect to 0.0.0.0."""
        host = self.host
        if host in ('0.0.0.0', '::', '', '0:0:0:0:0:0:0:0'):
            host = lan_ip()
        return 'http://%s:%d' % (host, self.port)

    @property
    def local_url(self):
        """Loopback URL for same-host clients."""
        return 'http://127.0.0.1:%d' % self.port

    @property
    def urls(self):
        """Every dialable address of this registry (LAN first)."""
        out = [self.url]
        if self.local_url not in out:
            out.append(self.local_url)
        return out

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False


class SeedClient:
    """Client for a seed registry."""

    def __init__(self, base_url, timeout=10.0):
        self.base = str(base_url).rstrip('/')
        self.timeout = float(timeout)

    def _req(self, method, path, obj=None):
        import urllib.error
        import urllib.request
        data = None
        headers = {}
        if obj is not None:
            data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode('utf-8'))
            except Exception:
                raise SeedError('http-%d %s' % (e.code, path))
        except Exception as e:
            raise SeedError('%s %s failed: %s' % (method, path, e))

    def health(self):
        return self._req('GET', '/seed/v1/health')

    def peers(self):
        return self._req('GET', '/seed/v1/peers').get('peers', [])

    def announce(self, node_id, url, tags=None, meta=None, urls=None):
        res = self._req('POST', '/seed/v1/announce',
                        {'protocol': PROTOCOL, 'node_id': node_id,
                         'url': url, 'urls': list(urls or []),
                         'tags': list(tags or []),
                         'meta': dict(meta or {})})
        return res.get('peers', [])


class SeedNode:
    """A scheduler node that serves the remote-executor protocol and
    announces itself to a LAN seed registry (heartbeat thread)."""

    def __init__(self, manager, registry_url, node_id=None, tags=None,
                 host='0.0.0.0', workspace=None, interval_s=20.0,
                 advertise=None):
        from .remote import NodeRpcServer
        self.manager = manager
        self.node_id = str(node_id or ('node-' + str(
            int(time.time() * 1000) % 100000)))
        self.reg = SeedClient(registry_url)
        self.tags = list(tags or [])
        self.interval_s = float(interval_s)
        self.server = NodeRpcServer(manager.sched(), host=host, port=0,
                                   workspace=workspace).start()
        ip = advertise or lan_ip()
        self.url = 'http://%s:%d' % (ip, self.server.port)
        self.urls = [self.url,
                     'http://127.0.0.1:%d' % self.server.port]
        self._stop = threading.Event()
        self._thread = None
        self.peers = []

    def announce(self):
        self.peers = self.reg.announce(self.node_id, self.url,
                                       self.tags,
                                       {'pid': __import__('os').getpid()},
                                       urls=self.urls)
        return self.peers

    def start(self):
        self.announce()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True,
                                            name='seed-beat')
            self._thread.start()
        return self

    def _loop(self):
        while not self._stop.wait(self.interval_s):
            try:
                self.announce()
            except Exception:
                pass

    def other_peers(self):
        return [p for p in self.peers if p['node_id'] != self.node_id]

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        try:
            self.server.stop()
        except Exception:
            pass
        return self

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False
