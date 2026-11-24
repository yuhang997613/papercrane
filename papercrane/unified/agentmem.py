# agentmem.py - sub-agent KV memory layer built on papercrane.unified.
#
# WHY THIS FILE EXISTS
# --------------------
# The raw primitives are good, but three measured defects make them unsafe to
# use directly as a sub-agent memory store. This layer fixes all three WITHOUT
# changing the behaviour of the underlying modules (their 584-check selftest
# and the branch semantics other code depends on stay untouched):
#
#   1. WRITE AMPLIFICATION (measured 2026-09-24)
#      VectorStore.add() saves the whole index per item:
#         N=1000 -> 7.50 ms/item, N=4000 -> 23.02 ms, N=16000 -> 81.87 ms
#      and HNSWIndex.append() is worse (180 ms/item) because it still rewrites
#      graph.json and argsorts against every existing vector.
#      -> remember() touches only the RESP2 hot layer (O(1)); the semantic
#         index is rebuilt in bulk by index(): measured ~15,000 items/s.
#
#   2. TOMBSTONE LEAK (measured 2026-09-24)
#      HNSWIndex.delete() only adds to a `deleted` set - "graph not rewired" -
#      so live 8->7 while vectors stays 8->8. Rows are never reclaimed.
#      -> compact() rebuilds from the live set, so vectors == live afterwards.
#
#   3. BRANCH TRAP (measured 2026-09-24)
#      Repo.checkout_branch() moves the ref only (worktree keeps trial text);
#      Repo.checkout(cid) rmtree-clears the whole worktree and destroys
#      uncommitted files. -> snapshot()/restore() commit first, then restore by
#      commit id, and re-import into the hot layer.
#
# NOT PROVIDED: text -> vector. This layer stores and retrieves vectors; it
# does not embed. Callers supply the vector (as any LLM/KV-cache embedding).
"""Sub-agent memory: hot KV layer + bulk-rebuilt semantic index + snapshots."""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _enc(v):
    return v.encode('utf-8') if isinstance(v, str) else v


def _dec(v):
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode('utf-8', 'replace')
    return v


class _FileLock:
    """Cross-process exclusive advisory lock (defect: multi-process races).

    Measured 2026-09-25: with four real OS processes sharing one store,
    concurrent index() rebuilds and concurrent snapshot() commits both failed
    with PermissionError - several processes writing the same files at once.
    The RESP2 hot layer is already process-safe (one server, TCP clients), so
    this lock only guards the file-backed parts: the HNSW directory and the
    snapshot repo.

    Implementation is an OS-level lock, not a "lock file exists" convention,
    so a crashed process cannot leave a stale lock behind.
    """

    def __init__(self, path, timeout=120.0, poll=0.05):
        self.path = Path(path)
        self.timeout = float(timeout)
        self.poll = float(poll)
        self._fh = None
        self.waited = 0.0

    def _try(self):
        import sys
        try:
            self._fh = open(str(self.path), 'a+b')
        except OSError:
            return False
        try:
            if sys.platform.startswith('win'):
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fh.fileno(),
                            fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            try:
                self._fh.close()
            except Exception:
                pass
            self._fh = None
            return False

    def _release(self):
        if self._fh is None:
            return
        try:
            import sys
            if sys.platform.startswith('win'):
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                self._fh.close()
            except Exception:
                pass
            self._fh = None

    def __enter__(self):
        import time
        t0 = time.perf_counter()
        while not self._try():
            self.waited = time.perf_counter() - t0
            if self.waited > self.timeout:
                raise TimeoutError('could not lock %s within %.1fs - another '
                                   'process holds the store' % (self.path,
                                                                self.timeout))
            time.sleep(self.poll)
        self.waited = time.perf_counter() - t0
        return self

    def __exit__(self, *exc):
        self._release()
        return False


class AgentMemory:
    """Per-agent memory over the self-built RESP2 server + HNSW index.

    Layout on disk (all under `root`):
        mem.aof        RESP2 append-only log (hot layer survives restart)
        vectors/<c>/   HNSW semantic index (cold layer, bulk rebuilt)
        repo/          versioned snapshots of the exported memories
    """

    PREFIX = 'am'

    def __init__(self, root, collection='agent_mem', dbs=16, aof=True,
                 dim=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.collection = str(collection)
        self.dbs = int(dbs)
        self.dim = dim
        self.aof_path = str(self.root / 'mem.aof') if aof else None
        self._srv = None
        self._cli = None
        self._ix = None             # in-memory semantic index
        self._vs = None             # lazily created only if someone asks
        self._repo = None
        # graph params (lower ef_construction than the 200 default: this index
        # is rebuilt often, so build time matters more than last-mile recall)
        self.M = 16
        self.ef_construction = 100
        self.ef_search = 48
        self._dirty = False          # remembered/forgotten since last index()
        self._forgotten = set()      # tombstones not yet physically reclaimed
        self._ix_mtime = 0.0         # mtime of the index we hold in memory

    # ------------------------------------------------------------ lifecycle
    def start(self):
        if self._srv is not None:
            return self
        from .redis_full import FullRedisServer, FullRedisClient
        self._srv = FullRedisServer(host='127.0.0.1', port=0, dbs=self.dbs,
                                    aof=self.aof_path)
        self._srv.start()
        self._cli = FullRedisClient(port=self._srv.port)
        return self

    def attach(self, host='127.0.0.1', port=6379):
        """Join an already-running store from ANOTHER PROCESS.

        start() embeds the RESP2 server in the calling process, so a second
        process cannot call it (the port is taken). Multi-process setups use
        one process that start()s the store and workers that attach() to it.
        """
        from .redis_full import FullRedisClient
        self._srv = None
        self._cli = FullRedisClient(host=str(host), port=int(port))
        return self

    @property
    def port(self):
        return None if self._srv is None else self._srv.port

    def stop(self):
        if self._srv is not None:
            try:
                self._srv.stop()
            finally:
                self._srv = None
                self._cli = None
        else:
            # attached to someone else's server: close our socket only
            cli, self._cli = self._cli, None
            if cli is not None:
                try:
                    cli.close()
                except Exception:
                    pass

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False

    @property
    def cli(self):
        if self._cli is None:
            raise RuntimeError('AgentMemory is not started; call start()')
        return self._cli

    # ------------------------------------------------------------- keyspace
    def _k(self, agent, key):
        return '%s:%s:%s' % (self.PREFIX, agent, key)

    def remember(self, agent, key, text='', vec=None, meta=None, ttl=None):
        """Write one memory. O(1): touches the hot layer only."""
        k = self._k(agent, key)
        m = dict(meta or {})
        m['agent'] = agent
        m['key'] = key
        m['ts'] = time.time()
        self.cli.hset(k, 'agent', _enc(agent))
        self.cli.hset(k, 'text', _enc(text))
        self.cli.hset(k, 'meta', _enc(json.dumps(m, ensure_ascii=False)))
        self.cli.hset(k, 'vec', _enc(json.dumps([float(x) for x in vec])
                                     if vec is not None else ''))
        if ttl:
            self.cli.execute('EXPIRE', k, int(ttl))
        self._dirty = True
        return k

    def fetch(self, agent, key):
        h = self.cli.hgetall(self._k(agent, key))
        if not h:
            return None
        raw_vec = _dec(h.get(b'vec') or b'')
        return {
            'agent': _dec(h.get(b'agent')),
            'text': _dec(h.get(b'text')),
            'meta': json.loads(_dec(h.get(b'meta')) or '{}'),
            'vec': json.loads(raw_vec) if raw_vec else None,
        }

    def forget(self, agent, key):
        """Forget in two stages, so recall stops returning it immediately
        while the physical reclaim is deferred to compact():

          stage 1 (here, O(1)): drop the hot record and tombstone the in-memory
                  index row. The tombstone is NOT saved - saving would rewrite
                  the whole index and reintroduce the write amplification this
                  layer exists to avoid.
          stage 2 (compact()) : rebuild from the live set, so vectors == live.

        Without stage 1 a forgotten memory stays retrievable until the next
        rebuild, which is a correctness bug, not just a leak.
        """
        k = self._k(agent, key)
        n = self.cli.execute('DEL', k)
        if not n:
            return False
        if self._ix is not None:
            self._ix.delete(k)
        self._forgotten.add(k)
        self._dirty = True
        return True

    def keys(self, agent=None):
        pat = ('%s:%s:*' % (self.PREFIX, agent)) if agent else \
              ('%s:*' % self.PREFIX)
        return [_dec(x) for x in (self.cli.keys(_enc(pat)) or [])]

    def expire(self, agent, key, ttl_s):
        return self.cli.execute('EXPIRE', self._k(agent, key), int(ttl_s))

    def ttl(self, agent, key):
        return self.cli.execute('TTL', self._k(agent, key))

    # --------------------------------------------------------- store lock
    @property
    def lock_path(self):
        return self.root / '.agentmem.lock'

    def _lock(self, timeout=120.0):
        """Exclusive cross-process lock over the file-backed parts."""
        return _FileLock(self.lock_path, timeout=timeout)

    # --------------------------------------------------------- cold layer
    @property
    def cold_dir(self):
        return self.root / 'vectors' / self.collection

    def _vectors(self):
        """Back-compat shim: a VectorStore view over the same directory."""
        if self._vs is None:
            from .vector import VectorStore
            self._vs = VectorStore(self.root / 'vectors')
        return self._vs

    def _index_mtime(self):
        g = self.cold_dir / 'graph.json'
        try:
            return g.stat().st_mtime
        except OSError:
            return 0.0

    def _load_ix(self):
        """Load the persisted index, or build it from the hot layer.

        Refreshes when another process rebuilt the index underneath us: the
        in-memory copy is only reused while its mtime still matches disk.
        """
        if self._ix is not None and self._ix_mtime == self._index_mtime():
            return self._ix
        from .vector import HNSWIndex
        d = self.cold_dir
        if (d / 'graph.json').is_file():
            try:
                self._ix = HNSWIndex.load(d, writable=False)
                self._ix_mtime = self._index_mtime()
                return self._ix
            except Exception:
                self._ix = None
        if not self.index(force=True).get('items'):
            return None
        return self._ix

    def _live_items(self):
        """(key, vec, meta) for every live memory that carries a vector."""
        items = []
        for k in self.keys():
            h = self.cli.hgetall(_enc(k))
            raw = _dec(h.get(b'vec') or b'')
            if not raw:
                continue
            meta = json.loads(_dec(h.get(b'meta')) or '{}')
            meta['text'] = (_dec(h.get(b'text')) or '')[:200]
            items.append((k, json.loads(raw), meta))
        return items

    def _release(self, vs):
        """Drop the cached index so a rebuild can recreate its files.

        Windows will not reopen a mapped file while a handle is still alive
        (the native vstore raises "refused to open"), so the old block is
        closed and the cache entry removed before build().
        """
        ix = getattr(vs, '_ix', {}).get(self.collection)
        if ix is None:
            return
        nat = getattr(ix, '_native', None)
        if nat is not None:
            try:
                nat.close()
            except Exception:
                pass
        try:
            vs._ix.pop(self.collection, None)
        except Exception:
            pass

    def index(self, force=False):
        """Bulk (re)build the semantic index. Does NOT write per item."""
        if not (force or self._dirty):
            return {'rebuilt': False, 'reason': 'clean'}
        items = self._live_items()
        if not items:
            self._dirty = False
            self._forgotten.clear()
            return {'rebuilt': False, 'reason': 'no vectors', 'items': 0}
        # NOTE: we build an HNSWIndex directly instead of going through
        # VectorStore.build(). VectorStore persists with mmap=True, which on
        # this backend opens a native vstore block that cannot be reopened for
        # a rebuild inside the same process ("refused to open"). Plain array
        # storage has no such handle, and this index is rebuilt often.
        from .vector import HNSWIndex
        dim = len(items[0][1])
        self.dim = dim
        self._ix = None
        t0 = time.perf_counter()
        ix = HNSWIndex(dim, M=self.M, ef_construction=self.ef_construction,
                       ef_search=self.ef_search)
        rep = ix.build_bulk(items)
        d = self.cold_dir
        d.mkdir(parents=True, exist_ok=True)
        # The write touches real files shared with other processes: serialise.
        with self._lock():
            ix.save(d)
        dt = time.perf_counter() - t0
        self._ix = ix
        self._ix_mtime = self._index_mtime()
        self._dirty = False
        self._forgotten.clear()      # rebuilt from the live set: nothing left
        out = {'rebuilt': True, 'items': len(items), 'seconds': round(dt, 4),
               'dim': dim, 'route': rep.get('route')}
        return out

    def recall(self, agent, vec, k=5, where=None, auto_index=True):
        """Semantic recall. Defaults to per-agent isolation."""
        ix = self._load_ix() if auto_index else self._ix
        if ix is None:
            return []
        q = {'agent': agent} if (where is None and agent) else where
        hits = ix.search(vec, k=k, where=q)
        if self._forgotten:
            hits = [h for h in hits if h.get('key') not in self._forgotten]
        return hits

    def compact(self):
        """Fix defect 2: rebuild from the live set so no tombstone rows remain.

        Returns the number of rows reclaimed (0 when nothing was leaked).
        """
        before = self._cold_counts()
        rep = self.index(force=True)
        after = self._cold_counts()
        after['reclaimed'] = max(0, before.get('vectors', 0) -
                                 after.get('vectors', 0))
        after['before'] = before
        after['rebuild'] = rep
        return after

    def _cold_counts(self):
        ix = self._ix
        if ix is None:
            return {'vectors': 0, 'live': 0}
        st = ix.stats()
        return {'vectors': st.get('vectors', len(ix.vectors)),
                'live': st.get('live', len(ix.vectors) - len(ix.deleted))}

    def stats(self):
        c = self._cold_counts()
        return {'agent_keys': len(self.keys()),
                'cold': c,
                'dirty': self._dirty,
                'dim': self.dim}

    # ------------------------------------------------------------ versions
    def _r(self):
        if self._repo is None:
            from .repo import Repo
            self._repo = Repo(self.root / 'repo')
        return self._repo

    def _export(self):
        """Write every live memory to the repo worktree, one file per agent."""
        r = self._r()
        fs = r.fs
        fs.mkdir('memories')
        by_agent = {}
        for k in self.keys():
            h = self.cli.hgetall(_enc(k))
            a = _dec(h.get(b'agent')) or '_'
            by_agent.setdefault(a, {})[_dec(k)] = {
                'text': _dec(h.get(b'text')),
                'meta': json.loads(_dec(h.get(b'meta')) or '{}'),
                'vec': json.loads(_dec(h.get(b'vec') or b'') or 'null'),
            }
        for a, blob in by_agent.items():
            fs.write('memories/%s.json' % a,
                     json.dumps(blob, ensure_ascii=False, indent=1))
        return by_agent

    def snapshot(self, message='memory snapshot'):
        """Commit the current memories. Safe: never wipes uncommitted work.

        Serialised across processes: concurrent commits on one repo raced and
        failed with PermissionError (measured, 2026-09-25).
        """
        with self._lock():
            self._export()
            return self._r().commit(message)

    def restore(self, cid, reindex=True, replace=True):
        """Restore a snapshot by commit id.

        replace=True (default) makes this a real rollback: live memories are
        dropped before the snapshot is imported, so restoring does not merge
        a stale working set back into an old state.

        Defect 3 guard: Repo.checkout() rmtree-clears the worktree, so any
        uncommitted state is committed FIRST instead of being destroyed.
        """
        r = self._r()
        auto, loaded = None, 0
        with self._lock():
            # Flush the current hot layer to the worktree first: otherwise the
            # newer memories live only in Redis and "uncommitted changes"
            # would always read as empty, so nothing would be checkpointed.
            self._export()
            st = r.status() or {}
            if st.get('changed'):
                auto = r.commit('auto: pre-restore checkpoint')
            r.checkout(cid)
            fs = r.fs
            if replace:
                for k in self.keys():
                    self.cli.execute('DEL', _enc(k))
            try:
                names = [x for x in fs.ls('memories') if str(x).endswith('.json')]
            except Exception:
                names = []
            for n in names:
                try:
                    blob = json.loads(fs.read('memories/%s' % n))
                except Exception:
                    continue
                for k, rec in blob.items():
                    self.cli.hset(k, 'agent',
                                  _enc(rec.get('meta', {}).get('agent', '')))
                    self.cli.hset(k, 'text', _enc(rec.get('text', '')))
                    self.cli.hset(k, 'meta',
                                  _enc(json.dumps(rec.get('meta', {}),
                                                  ensure_ascii=False)))
                    v = rec.get('vec')
                    self.cli.hset(k, 'vec', _enc(json.dumps(v) if v else ''))
                    loaded += 1
        self._dirty = True
        if reindex:
            self.index(force=True)      # takes its own lock
        return {'commit': cid, 'auto_checkpoint': auto, 'loaded': loaded}
