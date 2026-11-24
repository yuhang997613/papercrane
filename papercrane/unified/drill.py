# drill.py - papercrane.unified real multi-process cluster drill (v1.3.0).
#
# Spawns N real node processes (papercrane.unified.node), each with its
# own store, all sharing ONE redis (the drill's embedded/real instance),
# then exercises the availability story end to end:
#
#   start()        -> spawn + wait for executor/seed health
#   status()       -> per-node executor/seed/leader/fence snapshot
#   leader()       -> current leader node id
#   kill_leader()  -> SIGTERM the leader and wait for the lease to expire
#   failover()     -> assert a new leader took over with a HIGHER fence
#   tx_drill()     -> 2PC across two queues on the shared redis, then a
#                     coordinator takeover + journal adopt (epoch bump)
#   report()/stop()
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DrillError(Exception):
    pass


class ClusterDrill:
    def __init__(self, root, nodes=2, base_port=8800, ttl_s=3.0,
                 redis_url=None, image='drill'):
        self.root = Path(root)
        self.nodes = int(nodes)
        self.base_port = int(base_port)
        self.ttl_s = float(ttl_s)
        self.redis_url = redis_url
        self.image = image
        self.procs = {}
        self.urls = {}
        self.started = None
        self.log = []
        self._embedded = None

    # ------------------------------------------------------------ setup
    def _ensure_redis(self):
        if self.redis_url:
            return self.redis_url
        from .redis_full import FullRedisServer
        self._embedded = FullRedisServer().start()
        self.redis_url = self._embedded.url
        return self.redis_url

    def start(self):
        url = self._ensure_redis()
        env0 = dict(os.environ)
        env0['PYTHONPATH'] = str(ROOT) + os.pathsep + env0.get('PYTHONPATH', '')
        for i in range(self.nodes):
            node_id = 'node-%d' % i
            store = self.root / node_id
            store.mkdir(parents=True, exist_ok=True)
            env = dict(env0)
            env.update({'PC_STORE': str(store), 'PC_NODE_ID': node_id,
                        'PC_REDIS_URL': url,
                        'PC_NODE_HOST': '127.0.0.1',
                        'PC_NODE_EXEC_PORT': str(self.base_port + 2 * i),
                        'PC_NODE_SEED_PORT': str(self.base_port + 2 * i + 1),
                        'PC_HA_TTL': str(self.ttl_s)})
            p = subprocess.Popen(
                [sys.executable, '-X', 'utf8', '-m',
                 'papercrane.unified.node'],
                cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            self.procs[node_id] = p
            self.urls[node_id] = 'http://127.0.0.1:%d' % (
                self.base_port + 2 * i)
        self.started = time.time()
        self.log.append({'event': 'start', 'nodes': self.nodes,
                         'redis': url, 'ts': self.started})
        return self

    def wait_ready(self, timeout=90.0):
        deadline = time.time() + float(timeout)
        ready = {}
        while time.time() < deadline:
            for node_id, url in self.urls.items():
                if node_id in ready:
                    continue
                try:
                    import urllib.request
                    with urllib.request.urlopen(
                            url + '/executor/v1/health', timeout=2) as r:
                        if json.loads(r.read().decode()).get('healthy'):
                            ready[node_id] = url
                except Exception:
                    continue
            if len(ready) == len(self.urls):
                self.log.append({'event': 'ready', 'nodes': sorted(ready),
                                 'ts': time.time()})
                return {'ok': True, 'ready': sorted(ready),
                        'seconds': round(time.time() - self.started, 2)}
            time.sleep(0.5)
        return {'ok': False, 'ready': sorted(ready),
                'seconds': round(time.time() - self.started, 2)}

    # ------------------------------------------------------------ state
    def node_status(self, node_id):
        p = self.root / node_id / 'node.json'
        if not p.is_file():
            return {'node_id': node_id, 'error': 'no node.json'}
        try:
            rec = json.loads(p.read_text(encoding='utf-8'))
        except Exception as e:
            return {'node_id': node_id, 'error': str(e)[:60]}
        rec['alive'] = (self.procs.get(node_id) is not None and
                        self.procs[node_id].poll() is None)
        return rec

    def status(self):
        st = {nid: self.node_status(nid) for nid in self.urls}
        # a dead node's node.json still says is_leader=true (it was written
        # while it held the lease) - leadership only counts for live nodes
        leaders = [n for n, r in st.items()
                   if r.get('is_leader') and r.get('alive')]
        return {'nodes': st, 'leaders': leaders,
                'leader': leaders[0] if leaders else None,
                'alive': [n for n, r in st.items() if r.get('alive')]}

    def leader(self, wait_s=15.0):
        """Current live leader; waits briefly for the first election so
        callers do not race the HA loop."""
        deadline = time.time() + float(wait_s)
        while time.time() < deadline:
            lead = self.status().get('leader')
            if lead:
                return lead
            time.sleep(0.5)
        return None

    def election(self):
        from .ha import Election
        from .redis_global import RedisRuntime
        rt = RedisRuntime(None, url=self.redis_url, namespace='pc:drill:')
        el = Election(rt, 'drill-observer', name='node-leader',
                      namespace='pc:cluster:')
        return {'leader': el.leader(), 'fence': el.lease.current_token(),
                'status': el.status()}

    # --------------------------------------------------------- failover
    def kill_leader(self, wait_s=15.0):
        lead = self.leader(wait_s=wait_s)
        if lead is None:
            return {'ok': False, 'reason': 'no leader elected yet'}
        p = self.procs.get(lead)
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=10)
            except Exception:
                p.kill()
        self.log.append({'event': 'kill-leader', 'node': lead,
                         'ts': time.time()})
        return {'ok': True, 'killed': lead, 'fence_before':
                self.election().get('fence')}

    def failover(self, timeout=30.0):
        """Wait for a surviving node to take the lease with a higher
        fencing token (automatic promotion, no admin action)."""
        before = self.election()
        deadline = time.time() + float(timeout)
        while time.time() < deadline:
            now = self.election()
            if (now.get('leader') and now['leader'] != before.get('leader')
                    and int(now.get('fence') or 0)
                    > int(before.get('fence') or 0)):
                self.log.append({'event': 'failover',
                                 'from': before.get('leader'),
                                 'to': now.get('leader'),
                                 'fence': now.get('fence'),
                                 'seconds': round(time.time()
                                                  - self.started, 2)})
                return {'ok': True, 'from': before.get('leader'),
                        'to': now.get('leader'), 'fence_before':
                        before.get('fence'), 'fence_after': now.get('fence')}
            time.sleep(0.5)
        return {'ok': False, 'reason': 'no failover within timeout',
                'before': before, 'now': self.election()}

    # ------------------------------------------------------------- 2PC
    def tx_drill(self):
        """2PC on the shared redis + coordinator takeover with journal
        adopt (the epoch story from the HA module)."""
        from . import Manager
        from .redis_global import RedisRuntime
        from .tx import RedisTxCoordinator
        rt = RedisRuntime(None, url=self.redis_url, namespace='pc:drill:')
        q1 = rt.queue('drill-q1')
        q2 = rt.queue('drill-q2')
        crd = rt.coordinator(coordinator_id='node-0')
        crd.add_bus(q1).add_bus(q2)
        tid = crd.begin(['drill-q1', 'drill-q2'])
        crd.stage(tid, 'drill-q1', {'n': 1})
        crd.stage(tid, 'drill-q2', {'n': 2})
        crd.prepare(tid)
        doc = crd._load(tid)
        doc['decision'] = 'COMMITTED'       # crash right after the decision
        crd._save(doc)
        # the standby coordinator must share the crashed coordinator's
        # journal root, otherwise it has nothing to replay
        standby = rt.coordinator(coordinator_id='node-1')
        standby.add_bus(q1).add_bus(q2)
        acts = standby.recover()
        g1 = q1.get(0.5)
        g2 = q2.get(0.5)
        return {'tx': tid, 'recovered': [a.get('action') for a in acts],
                'delivered': [bool(g1), bool(g2)],
                'committed': g1 is not None and g1.get('n') == 1 and
                g2 is not None and g2.get('n') == 2}

    def service_drill(self, requester_url=None):
        """Submit a job envelope to a live node over the real network."""
        from .agentsched import make_remote_envelope
        import urllib.request
        target = requester_url or list(self.urls.values())[0]
        env = make_remote_envelope(self.image, kind='cli',
                                   note='drill')
        req = urllib.request.Request(
            target + '/executor/v1/submit',
            data=json.dumps(env).encode(),
            headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            return {'error': str(e)[:150]}

    # ------------------------------------------------------------ teardown
    def stop(self):
        for nid, p in self.procs.items():
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except Exception:
                    p.kill()
        if self._embedded is not None:
            self._embedded.stop()
            self._embedded = None
        return self

    def report(self):
        return {'fmt': 'pc-cluster-drill-1', 'nodes': self.nodes,
                'redis': self.redis_url, 'status': self.status(),
                'election': self.election(), 'log': self.log}
