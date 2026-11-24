# node.py - papercrane.unified long-running node (v1.3.0).
#
# One process = one cluster node: embedded self-built redis (or an
# external PC_REDIS_URL), the remote-executor HTTP endpoint, the seed
# registry endpoint and the HA leader election loop. Container/systemd/k8s
# manifests from deploy.Manifests all start this entry point.
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

PORT_EXECUTOR = 8765
PORT_SEED = 8766


class Node:
    def __init__(self, store=None, host=None, node_id=None,
                 executor_port=None, seed_port=None, elect=True,
                 ttl_s=None):
        from . import Manager
        self.store = Path(store or os.environ.get('PC_STORE', '.papercrane'))
        host = host or os.environ.get('PC_NODE_HOST', '0.0.0.0')
        executor_port = executor_port or int(
            os.environ.get('PC_NODE_EXEC_PORT') or PORT_EXECUTOR)
        seed_port = seed_port or int(
            os.environ.get('PC_NODE_SEED_PORT') or PORT_SEED)
        ttl_s = ttl_s or float(os.environ.get('PC_HA_TTL') or 15.0)
        self.host = str(host)
        self.node_id = str(node_id or os.environ.get('PC_NODE_ID')
                           or ('node-%d' % (os.getpid())))
        self.executor_port = int(executor_port)
        self.seed_port = int(seed_port)
        self.elect = bool(elect)
        self.ttl_s = float(ttl_s)
        self.mgr = Manager(self.store, with_sec=True)
        self.redis = self.mgr.redis()
        self.executor = None
        self.seed = None
        self.election = None
        self._stop = threading.Event()
        self._threads = []
        self.started = None
        self.status_file = self.store / 'node.json'

    def start(self):
        from .cluster_seed import SeedRegistry
        from .ha import Election
        from .remote import NodeRpcServer
        self.executor = NodeRpcServer(self.mgr.sched(), host=self.host,
                                      port=self.executor_port,
                                      workspace=str(self.store)).start()
        self.seed = SeedRegistry(self.store / 'seed', host=self.host,
                                 port=self.seed_port).start()
        self.election = Election(self.redis, self.node_id,
                                 name='node-leader', ttl_s=self.ttl_s,
                                 tx=self.mgr.tx(),
                                 namespace=os.environ.get(
                                     'PC_HA_NAMESPACE', 'pc:cluster:'))
        if self.elect:
            try:
                self.election.campaign()      # elect on startup, not later
            except Exception:
                pass
            t = threading.Thread(target=self._elect_loop, daemon=True,
                                 name='ha-elect')
            t.start()
            self._threads.append(t)
        self.started = time.time()
        self._write_status()
        return self

    def _elect_loop(self):
        while not self._stop.wait(max(1.0, self.ttl_s / 3.0)):
            try:
                self.election.campaign() or self.election.heartbeat()
                self._write_status()
            except Exception:
                pass

    def _write_status(self):
        try:
            rec = {'node_id': self.node_id, 'store': str(self.store),
                   'executor': self.executor.url if self.executor else None,
                   'seed': self.seed.url if self.seed else None,
                   'leader': self.election.leader() if self.election
                   else None,
                   'is_leader': self.election.is_leader()
                   if self.election else False,
                   'fence': self.election.fence() if self.election else 0,
                   'pid': os.getpid(), 'ts': time.time()}
            self.store.mkdir(parents=True, exist_ok=True)
            with open(str(self.status_file), 'w', encoding='utf-8',
                      newline='') as f:
                f.write(json.dumps(rec, ensure_ascii=False, indent=1))
            self.status = rec
            return rec
        except Exception:
            return None

    def health(self, timeout=3.0):
        import urllib.request
        out = {'node_id': self.node_id, 'executor': None, 'seed': None}
        for key, srv in (('executor', self.executor), ('seed', self.seed)):
            if srv is None:
                continue
            try:
                path = ('/executor/v1/health' if key == 'executor'
                        else '/seed/v1/health')
                with urllib.request.urlopen(srv.local_url + path,
                                            timeout=timeout) as r:
                    out[key] = json.loads(r.read().decode('utf-8'))
            except Exception as e:
                out[key] = {'error': str(e)[:80]}
        out['ok'] = all(isinstance(out[k], dict) and
                        (out[k].get('healthy') or out[k].get('ok'))
                        for k in ('executor', 'seed'))
        return out

    def run_forever(self, poll_s=1.0):
        try:
            while not self._stop.wait(poll_s):
                pass
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
        return 0

    def stop(self):
        self._stop.set()
        for srv in (self.executor, self.seed):
            try:
                if srv is not None:
                    srv.stop()
            except Exception:
                pass
        for t in self._threads:
            t.join(timeout=3)
        self._threads = []
        try:
            self.redis.close()
        except Exception:
            pass
        return self


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    store = os.environ.get('PC_STORE', '.papercrane')
    if '--store' in argv:
        i = argv.index('--store')
        store = argv[i + 1]
        del argv[i:i + 2]
    if '--health' in argv or '--status' in argv:
        p = Path(store) / 'node.json'
        if not p.is_file():
            print(json.dumps({'ok': False, 'reason': 'no node.json '
                              '(node not started)'}))
            return 1
        rec = json.loads(p.read_text(encoding='utf-8'))
        import urllib.request
        try:
            with urllib.request.urlopen(rec['executor']
                                        + '/executor/v1/health',
                                        timeout=3) as r:
                rec['executor_health'] = json.loads(r.read().decode())
                rec['ok'] = bool(rec['executor_health'].get('healthy'))
        except Exception as e:
            rec['ok'] = False
            rec['error'] = str(e)[:120]
        print(json.dumps(rec, ensure_ascii=False, indent=1))
        return 0 if rec.get('ok') else 1
    n = Node(store=store).start()
    print(json.dumps(n.status, ensure_ascii=False))
    return n.run_forever()


if __name__ == '__main__':
    sys.exit(main())
