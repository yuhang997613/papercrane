# ha.py - papercrane.unified high availability: leader leases, automatic
# election, fencing tokens and split-brain defence (v1.3.0).
from __future__ import annotations

import time


class HaError(Exception):
    """Lease / election protocol violation."""


class LeaderLease:
    """A TTL lease in the global redis (SET key value NX EX ttl works on
    real redis and on the self-built server)."""

    CLUSTER_NS = 'pc:cluster:'

    def __init__(self, runtime, name='pool-leader', ttl_s=10.0,
                 namespace=None):
        self.rt = runtime
        self.name = str(name)
        self.ttl_s = float(ttl_s)
        # HA locks are CLUSTER scoped: per-store namespaces would hand every
        # store its own lock and split the brain
        import os as _os
        self.namespace = (namespace
                          or _os.environ.get('PC_HA_NAMESPACE')
                          or self.CLUSTER_NS)

    @property
    def key(self):
        return '%spc:ha:%s' % (self.namespace, self.name)

    @property
    def token_key(self):
        return '%spc:ha:%s:fence' % (self.namespace, self.name)

    def _store(self):
        return self.rt.store

    def acquire(self, node_id):
        node_id = str(node_id)
        try:
            self._store().set(self.key, node_id,
                              ex=int(max(1, self.ttl_s)), nx=True)
        except Exception as e:
            raise HaError('lease acquire failed: %s' % e)
        return self.holder() == node_id

    def renew(self, node_id):
        if self.holder() != str(node_id):
            return False
        try:
            self._store().set(self.key, node_id, ex=int(max(1, self.ttl_s)))
            return self.holder() == str(node_id)
        except Exception:
            return False

    def holder(self):
        try:
            v = self._store().get(self.key)
        except Exception:
            return None
        if v is None:
            return None
        return v.decode() if isinstance(v, bytes) else str(v)

    def release(self, node_id):
        if self.holder() != str(node_id):
            return False
        try:
            return int(self._store().delete(self.key) or 0) > 0
        except Exception:
            return False

    def next_token(self):
        try:
            st = self._store()
            # official redis-py has no execute(): use whichever surface the
            # injected store exposes (redis-py, FullRedisClient, fakeredis)
            if hasattr(st, 'execute'):
                raw = st.execute('INCR', self.token_key)
            else:
                raw = st.incr(self.token_key)
        except Exception as e:
            raise HaError('fence token failed: %s' % e)
        if isinstance(raw, bytes):
            raw = raw.decode()
        return int(raw)

    def current_token(self):
        try:
            raw = self._store().get(self.token_key)
        except Exception:
            return 0
        if raw is None:
            return 0
        return int(raw.decode() if isinstance(raw, bytes) else raw)


class Election:
    """Automatic leader election + fencing over the global redis."""

    def __init__(self, runtime, node_id, name='pool-leader', ttl_s=10.0,
                 tx=None, namespace=None):
        self.rt = runtime
        self.node_id = str(node_id)
        self.lease = LeaderLease(runtime, name=name, ttl_s=ttl_s,
                                 namespace=namespace)
        self.token = 0
        self.tx = tx
        self.history = []

    def is_leader(self):
        return self.lease.holder() == self.node_id

    def leader(self):
        return self.lease.holder()

    def campaign(self):
        """Run for election (idempotent). True when this node leads."""
        if self.is_leader():
            self.lease.renew(self.node_id)
            return True
        got = self.lease.acquire(self.node_id)
        if got:
            self.token = self.lease.next_token()
            self.history.append({'node': self.node_id, 'token': self.token,
                                 'ts': time.time(), 'event': 'elected'})
            if self.tx is not None:
                try:
                    self.tx.promote(self.node_id)
                except Exception:
                    pass
        return got

    def heartbeat(self):
        if not self.is_leader():
            return False
        return self.lease.renew(self.node_id)

    def step_down(self):
        ok = self.lease.release(self.node_id)
        if ok:
            self.history.append({'node': self.node_id, 'token': self.token,
                                 'ts': time.time(), 'event': 'step-down'})
        return ok

    def fence(self):
        return self.token or self.lease.current_token()

    def validate(self, token, owner):
        """Write gate: stale tokens or non-holders are refused."""
        cur = self.lease.current_token()
        owner = None if owner is None else str(owner)
        if owner != self.lease.holder():
            return {'ok': False, 'reason': 'not-current-leader',
                    'leader': self.lease.holder()}
        if int(token or 0) < int(cur or 0):
            return {'ok': False, 'reason': 'stale-fence-token',
                    'token': int(token or 0), 'current': int(cur or 0)}
        return {'ok': True, 'token': int(token or 0), 'current': int(cur)}

    def status(self):
        return {'node': self.node_id, 'leader': self.lease.holder(),
                'is_leader': self.is_leader(), 'ttl_s': self.lease.ttl_s,
                'fence_token': self.fence(),
                'current_token': self.lease.current_token(),
                'history': self.history[-5:]}


def failover(runtime, nodes, name='pool-leader', ttl_s=10.0, tx=None):
    """Campaign once with every candidate (drill helper)."""
    out = []
    for n in nodes:
        el = Election(runtime, n, name=name, ttl_s=ttl_s, tx=tx)
        out.append({'node': n, 'leader': el.campaign(),
                    'token': el.fence()})
    return out
