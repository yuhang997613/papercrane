# redis_global.py - papercrane.unified GLOBAL redis (v1.1.0).
#
# The queue/2PC layers already accept a redis store; this module makes
# redis a first-class GLOBAL service of a store:
#
#   RedisRuntime(manager, url=None, store=None, kind=None, namespace=None)
#       resolves the redis endpoint in this order:
#         1. explicit store=   (shared with other stores - tests/clusters)
#         2. explicit url=     (real redis via probe_redis_store)
#         3. env PC_REDIS_URL  (real redis)
#         4. embedded self-built redis (FullRedisServer, no install needed)
#       Every key lives under a per-store namespace prefix
#       ('pc:<store>:' by default) so several stores can share ONE redis
#       server without ever seeing each other's keys.
#
#   queue(name, kind='redis')  -> MessageBus bound to the global store,
#                                 prefixed and shareable across processes
#   coordinator()              -> RedisTxCoordinator on the same store
#   consumer(name)             -> ExactlyOnceConsumer on a global queue
#   globals()/keyspace()       -> namespaced key census
#   flush_scope()              -> delete ONLY this store's namespace
#   info()/close()
from __future__ import annotations

import os
from pathlib import Path

from .qc import probe_redis_store
from .tx import RedisTxCoordinator


class RedisRuntime:
    """Global redis service for one papercrane store."""

    def __init__(self, manager=None, url=None, store=None, kind=None,
                 namespace=None, prefix=None):
        self.manager = manager
        self.root = Path(manager.root) if manager is not None else None
        self.embedded = None
        self.url = url or os.environ.get('PC_REDIS_URL') or None
        if store is not None:
            self.store, self.kind = store, (kind or 'injected')
        elif self.url:
            st, kd = probe_redis_store(self.url)
            if st is None:
                raise RuntimeError('redis unreachable: %s' % kd)
            self.store, self.kind = st, kd
        else:
            from .redis_full import FullRedisServer
            self.embedded = FullRedisServer(host='127.0.0.1').start()
            self.url = self.embedded.url
            st, kd = probe_redis_store(self.url)
            if st is None:
                from .redis_full import FullRedisClient
                st, kd = (FullRedisClient(host=self.embedded.host,
                                          port=self.embedded.port),
                          'self-redis')
            self.store, self.kind = st, kd
        if prefix is None:
            base = self.root.name if self.root is not None else 'pc'
            prefix = 'pc:' + str(base) + ':'
        self.prefix = str(namespace if namespace is not None else prefix)

    # ------------------------------------------------------------ queues
    def queue(self, name, kind='redis', sec=None, subject=None):
        from .qc import MessageBus
        root = (self.root / 'gq') if self.root is not None else Path('.')
        return MessageBus(root, str(name), kind=kind, sec=sec,
                          subject=subject, redis_store=self.store,
                          prefix=self.prefix)

    def consumer(self, name, ack_store=None):
        from .qc import ExactlyOnceConsumer
        bus = self.queue(name)
        return ExactlyOnceConsumer(bus, ack_store=ack_store)

    def coordinator(self, coordinator_id=None):
        root = (self.root / 'gtx') if self.root is not None else Path('.')
        root.mkdir(parents=True, exist_ok=True)
        crd = RedisTxCoordinator(root, coordinator_id=coordinator_id,
                                 prefix=self.prefix)
        return crd

    # --------------------------------------------------------- inspection
    def _iter_keys(self, pattern='*'):
        """Namespace-scoped key iteration: SCAN cursor whenever the client
        supports it (redis-py and the self-built client both do) and only
        fall back to the blocking KEYS on a client with nothing else."""
        full = self.prefix + pattern
        st = self.store
        scan = getattr(st, 'scan_iter', None)
        if callable(scan):
            try:
                out = []
                for k in scan(match=full, count=200):
                    out.append(k.decode('utf-8', 'replace')
                               if isinstance(k, bytes) else str(k))
                return out
            except Exception:
                pass
        try:
            keys = st.keys(full)
        except Exception:
            return []
        return [k.decode('utf-8', 'replace') if isinstance(k, bytes)
                else str(k) for k in (keys or [])]

    def keyspace(self, pattern='*'):
        """Existing keys of THIS store (namespace-scoped, SCAN-based)."""
        return sorted(self._iter_keys(pattern))

    def globals(self):
        """Namespaced census: queues, tx state, other keys."""
        ks = self.keyspace()
        queues, txs, other = [], [], []
        for k in ks:
            rest = k[len(self.prefix):]
            if rest.startswith('pc:queue:'):
                queues.append(rest[len('pc:queue:'):])
            elif rest.startswith('pc:tx:'):
                txs.append(rest)
            else:
                other.append(rest)
        return {'kind': self.kind, 'url': self.url,
                'namespace': self.prefix, 'keys': len(ks),
                'queues': sorted(set(queues)), 'tx_keys': len(txs),
                'other': other[:20]}

    def flush_scope(self):
        """Delete every key of THIS store's namespace only."""
        ks = self.keyspace()
        if not ks:
            return 0
        try:
            return int(self.store.delete(*ks) or 0)
        except Exception:
            n = 0
            for k in ks:
                try:
                    n += int(self.store.delete(k) or 0)
                except Exception:
                    pass
            return n

    def info(self):
        try:
            raw = self.store.info()
        except Exception:
            raw = b''
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8', 'replace')
        return {'kind': self.kind, 'url': self.url,
                'namespace': self.prefix, 'server_info': raw}

    def close(self):
        if self.embedded is not None:
            self.embedded.stop()
            self.embedded = None
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
