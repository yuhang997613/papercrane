# remote.py - papercrane.unified B3 real network transport for the
# remote-executor protocol (papercrane.remote-executor.v1).
#
# The v1 envelope built by AgentScheduler.make_remote_envelope /
# submit_remote is transport agnostic. The file handshake (sched/imports)
# is one transport; this module adds a REAL network RPC layer over
# HTTP/1.1 + TCP using only the Python standard library, so a remote
# node can be any process/host running a NodeRpcServer:
#
#   NodeRpcServer(scheduler, host='127.0.0.1', port=0, workspace=None)
#       serves a node:  POST /executor/v1/submit executes one envelope on
#       the local scheduler (execute_remote_envelope -> local pool or
#       AgentDaemon watch) and answers with the result record; the
#       GET  /executor/v1/health endpoint is the liveness probe.
#
#   NodeRpcClient(base_url, timeout=60)
#       submit(envelope) -> result record (raises NodeRpcError on RPC or
#       HTTP failure); health() -> {'healthy': True, ...};
#       submit_remote(image_name, ...) builds the envelope with the SAME
#       factory the file handshake uses, then POSTs it.
#
# Same envelope/ack semantics as the file handshake; only the transport
# differs, so a caller can swap transports (file handshake for offline /
# firewalled stores, HTTP RPC for connected nodes) without touching the
# protocol.
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROTOCOL = 'papercrane.remote-executor.v1'


class NodeRpcError(Exception):
    """RPC-level failure (transport, HTTP status, malformed answer)."""
    pass


class NodeRpcServer:
    """A remote-executor node exposed over HTTP/1.1 (stdlib only).

    One NodeRpcServer wraps one AgentScheduler; any process or host that
    can reach the TCP port may submit envelopes to it. Execution goes
    through scheduler.execute_remote_envelope so the semantics are exactly
    those of the file handshake poll (jobs on the local pool, service
    envelopes registered into the local AgentDaemon, acks written back to
    reply_to stores when present)."""

    def __init__(self, scheduler, host='127.0.0.1', port=0, workspace=None):
        self.scheduler = scheduler
        self.workspace = workspace
        self.host = str(host)
        self.port = int(port)
        self._srv = None
        self._thread = None

    # ------------------------------------------------------------- http
    def _handler_type(self):
        sched = self.scheduler
        ws = self.workspace

        class _Handler(BaseHTTPRequestHandler):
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
                if path.endswith('/executor/v1/health'):
                    self._send(200, {'healthy': True,
                                     'protocol': PROTOCOL,
                                     'node': 'remote-executor'})
                else:
                    self._send(404, {'error': 'not-found', 'path': path})

            def do_POST(self):
                path = self.path.rstrip('/')
                if not path.endswith('/executor/v1/submit'):
                    self._send(404, {'error': 'not-found', 'path': path})
                    return
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    raw = self.rfile.read(n) if n > 0 else b'{}'
                    req = json.loads(raw.decode('utf-8'))
                except Exception as e:
                    self._send(400, {'error': 'bad-request: %s' % (e,)})
                    return
                if not isinstance(req, dict) or req.get('protocol') != PROTOCOL:
                    self._send(400, {'error': 'unsupported protocol',
                                     'protocol': req.get('protocol')
                                     if isinstance(req, dict) else None})
                    return
                try:
                    rec = sched.execute_remote_envelope(req, workspace=ws,
                                                        write_ack=True)
                    self._send(200, rec)
                except Exception as e:
                    self._send(500, {'job_id': req.get('job_id'),
                                     'state': 'FAILED',
                                     'error': str(e)[:300]})

            def log_message(self, *args):  # keep the node log quiet
                pass

        return _Handler

    # --------------------------------------------------------- lifecycle
    def start(self):
        """Bind + serve in a daemon thread. Returns self (chainable)."""
        if self._srv is None:
            self._srv = ThreadingHTTPServer((self.host, self.port),
                                            self._handler_type())
            self._srv.daemon_threads = True
            self.host, self.port = self._srv.server_address[:2]
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._srv.serve_forever,
                                            daemon=True,
                                            name='node-rpc')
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
        return 'http://%s:%d' % (self.host, self.port)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False


class NodeRpcClient:
    """HTTP RPC client for a remote-executor node."""

    def __init__(self, base_url, timeout=120.0):
        self.base = str(base_url).rstrip('/')
        self.timeout = float(timeout)

    def _request(self, method, path, obj=None):
        import urllib.error
        import urllib.request
        url = self.base + path
        body = None
        headers = {}
        if obj is not None:
            body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode('utf-8'))
            except Exception:
                err = {'error': 'http-%d' % e.code}
            raise NodeRpcError('%s %s -> %s: %s'
                               % (method, path, e.code, err))
        except Exception as e:
            raise NodeRpcError('%s %s failed: %s' % (method, path, e))

    def health(self):
        """Liveness probe of the node (GET /executor/v1/health)."""
        return self._request('GET', '/executor/v1/health')

    def submit(self, envelope):
        """Execute one remote-executor envelope on the remote node and
        return its result record (DEPLOYED / FAILED / SERVICE-REGISTERED
        ...)."""
        if not isinstance(envelope, dict):
            raise NodeRpcError('envelope must be a dict')
        return self._request('POST', '/executor/v1/submit', envelope)

    def submit_remote(self, image_name, tag='latest', priority='NORMAL',
                      owner='SYSTEM', kind='cli', note='', reply_to=None,
                      service=False, interval_s=2.0, failover_root=None,
                      max_restarts=1):
        """Build the envelope with the shared factory (same fields as the
        file-handshake submit_remote) and POST it over HTTP."""
        from .agentsched import make_remote_envelope
        env = make_remote_envelope(
            image_name, tag=tag, priority=priority, owner=owner,
            kind=kind, note=note, reply_to=reply_to, service=service,
            interval_s=interval_s, failover_root=failover_root,
            max_restarts=max_restarts)
        rec = self.submit(env)
        rec.setdefault('job_id', env['job_id'])
        return rec
