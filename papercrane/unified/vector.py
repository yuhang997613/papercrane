# vector.py - papercrane.unified local ANN vector database (v1.0.0).
#
# Self-built HNSW (Hierarchical Navigable Small World) index - the same
# algorithm family behind hnswlib/faiss, implemented here with numpy
# only (no external ANN library), plus a multi-collection VectorStore
# with on-disk persistence.
#
#   HNSWIndex(dim, M=16, ef_construction=200, metric='cosine'|'l2')
#       add(vec, key=None, meta=None) -> id
#       search(vec, k=10, ef=None) -> [{key, score, meta, id}]
#       delete(key) / contains(key) / stats() / save(dir) / load(dir)
#       recall(queries, k) -> measured recall@k vs brute force
#
#   VectorStore(root)
#       create(name, dim, **params) / drop(name) / collections()
#       add / add_many / search / delete / save / load / stats
#       index_ledger(manager, name, n) - embed real quantum-ledger rows
#       (entropy/phase/amp/changed/hour) so the ledger becomes searchable
#
# Design notes:
#  - cosine: vectors are L2-normalised on insert/query, distance =
#    1 - dot, so scores are in [0, 2] (lower is closer).
#  - HNSW adds a node with a geometrically distributed max level, greedily
#    descends from the entry point, runs an ef_construction beam search per
#    layer and connects the node to its M nearest candidates (bidirectionally,
#    pruning the neighbour lists back to M by distance).
#  - deletes are tombstones (the graph is not rewired); search filters them.
#  - persistence is a plain numpy array plus a JSON graph file, both
#    deterministic, so an index round-trips byte-identically in structure.
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np


class VectorError(Exception):
    """Index/store protocol violation or unrecoverable error."""
    pass


def _store_backend():
    """Which vector store a mmap index should be persisted with.

    'native' is the default because the pc_kernel vstore removes the
    copy/gc/remap growth path entirely. PC_VECTOR_STORE=python falls back to
    the numpy memmap store, and so does a missing native library - the choice
    is reported rather than assumed."""
    import os
    # Default is native again: the v16 regression was traced to the native store
    # having NO read-only mode, so a read-only load came back writable and the
    # criterion that a read-only index refuses append failed. The store now maps
    # read-only for real (FILE_MAP_READ), the criterion passes, and the numpy
    # memmap store remains selectable with PC_VECTOR_STORE=python.
    pref = os.environ.get('PC_VECTOR_STORE', 'native').strip().lower()
    if pref in ('python', 'memmap', 'npy', 'off', '0', 'false', 'no'):
        return 'python'
    try:
        from papercrane.unified import vecnative
        return 'native' if vecnative.available() else 'python'
    except Exception:
        return 'python'


def _kernels_backend():
    """The native distance kernels, or None when numpy is requested or the
    library is absent. PC_VECTOR_KERNELS=numpy is the A/B and rollback knob."""
    import os
    if os.environ.get('PC_VECTOR_KERNELS', 'native').strip().lower() in (
            'numpy', 'python', 'off', '0', 'false', 'no'):
        return None
    try:
        from papercrane.unified import veckernels
        return veckernels if veckernels.available() else None
    except Exception:
        return None


class HNSWIndex:
    """Hierarchical Navigable Small World index (numpy only)."""

    def __init__(self, dim, M=16, ef_construction=200, ef_search=64,
                 metric='cosine', seed=7):
        if int(dim) <= 0:
            raise VectorError('dim must be > 0')
        if metric not in ('cosine', 'l2'):
            raise VectorError("metric must be 'cosine' or 'l2'")
        self.dim = int(dim)
        self.M = int(M)
        self.ef_construction = int(ef_construction)
        self.ef_search = int(ef_search)
        self.metric = metric
        self.rng = np.random.default_rng(int(seed))
        self._ml = 1.0 / math.log(max(2, self.M))
        self.vectors = []          # id -> np.ndarray(dim)
        self.keys = []             # id -> key
        self.metas = []            # id -> meta dict
        self.levels = []           # id -> max level
        self.links = []            # id -> [set() per level]
        self.deleted = set()       # tombstoned ids
        self.entry = None          # entry point id
        self.top_level = -1
        self._key2id = {}
        self._mat = None          # cached (n, dim) matrix (v1.1.0 perf)
        self._native = None       # pc_kernel vstore block when backend='native'
        self._kernels = _kernels_backend()   # native batch distance kernels
        self._migrations = 0      # explicit reservation-boundary migrations
        self._storage = 'array'   # 'array' | 'mmap' | 'native'
        self._dir = None          # directory this index was saved to / loaded from
        self.created = time.time()

    # ------------------------------------------------------------ helpers
    def _prep(self, vec):
        v = np.asarray(vec, dtype=np.float64).reshape(-1)
        if v.shape[0] != self.dim:
            raise VectorError('vector dim %d != index dim %d'
                              % (v.shape[0], self.dim))
        if self.metric == 'cosine':
            n = float(np.linalg.norm(v))
            # a zero vector has no direction: keep it as-is (distance 1 to
            # everything) instead of failing a whole indexing run
            if n > 0.0:
                v = v / n
        return v

    def _matrix(self):
        """Cached stacked matrix: distance math runs on ONE numpy array
        instead of rebuilding a stack per query (major speedup). A
        mmap-loaded index returns the memmap view directly - no copy."""
        mm = getattr(self, '_mmap', None)
        if mm is not None and len(mm) == len(self.vectors):
            return mm
        if self._mat is None or len(self._mat) != len(self.vectors):
            if self.vectors:
                self._mat = np.stack(self.vectors)
            else:
                self._mat = np.zeros((0, self.dim), dtype=np.float64)
        return self._mat

    def _dist(self, a, b):
        if self.metric == 'cosine':
            return float(1.0 - float(np.dot(a, b)))
        d = a - b
        return float(np.dot(d, d))

    def _dists(self, q, ids):
        if not ids:
            return []
        mat = self._matrix()
        M = (mat[ids] if len(ids) > 8
             else np.stack([self.vectors[i] for i in ids]))
        if self.metric == 'cosine':
            d = 1.0 - M @ q
        else:
            d = ((M - q) ** 2).sum(axis=1)
        return list(zip(d.tolist(), ids))

    def _score_ids(self, q, ids):
        """Distances for a whole candidate set in one call: the native kernel
        when enabled, otherwise the original per-candidate numpy path."""
        if self._kernels is None:
            return [(self._dist(q, self.vectors[i]), i) for i in ids]
        mat = self._matrix()
        sub = mat[ids] if len(ids) > 4 else np.stack([self.vectors[i] for i in ids])
        sub = np.ascontiguousarray(sub, dtype=np.float64)
        d = (self._kernels.cosine_dists(q, sub) if self.metric == 'cosine'
             else self._kernels.l2_dists(q, sub))
        return list(zip(d.tolist(), ids))

    # ------------------------------------------------------- layer search
    def _search_layer(self, q, entry_ids, ef, level):
        """Beam search on one layer with two heaps (v1.1.0 perf rewrite):
        candidates are explored in ascending distance while the result set
        is a bounded max-heap of the ef nearest. Returns [(dist, id)]
        ascending."""
        import heapq
        visited = set(entry_ids)
        cand = []
        best = []                      # max-heap via negated distance
        for i in entry_ids:
            d = self._dist(q, self.vectors[i])
            heapq.heappush(cand, (d, i))
            heapq.heappush(best, (-d, i))
        while cand:
            d, cid = heapq.heappop(cand)
            if len(best) >= ef and d > -best[0][0]:
                break
            links = (self.links[cid][level]
                     if level < len(self.links[cid]) else ())
            fresh = [nb for nb in links if nb not in visited]
            if fresh:
                visited.update(fresh)
                # one batch call scores the whole expansion; the traversal
                # decisions below are unchanged and in the same order
                for nd, nb in self._score_ids(q, fresh):
                    if len(best) < ef or nd < -best[0][0]:
                        heapq.heappush(cand, (nd, nb))
                        heapq.heappush(best, (-nd, nb))
                        if len(best) > ef:
                            heapq.heappop(best)
        return sorted((-d, i) for d, i in best)

    def _select_neighbors(self, cands, m):
        """Simple distance-based neighbour selection (M nearest)."""
        out = sorted(cands)[:m]
        return [i for _d, i in out]

    # -------------------------------------------------------------- write
    def add(self, vec, key=None, meta=None):
        """Insert one vector; returns its internal id. Re-adding an
        existing key replaces the vector in place (id kept)."""
        v = self._prep(vec)
        if key is not None and key in self._key2id:
            nid = self._key2id[key]
            self.vectors[nid] = v
            self.deleted.discard(nid)
            if meta is not None:
                self.metas[nid] = dict(meta)
            return nid
        nid = len(self.vectors)
        self.vectors.append(v)
        self._mat = None
        self.keys.append(key if key is not None else str(nid))
        self.metas.append(dict(meta or {}))
        lvl = int(math.floor(-math.log(max(1e-12, self.rng.random()))
                             * self._ml))
        lvl = max(0, min(lvl, 32))
        self.levels.append(lvl)
        self.links.append([set() for _ in range(lvl + 1)])
        if key is not None:
            self._key2id[key] = nid
        if self.entry is None:
            self.entry = nid
            self.top_level = lvl
            return nid
        ep = [self.entry]
        # greedy descent through the layers above this node's top level
        for l in range(self.top_level, lvl, -1):
            ep = [i for _d, i in self._search_layer(v, ep, 1, l)][:1] or ep
        # connect on every layer this node belongs to (bidirectional,
        # neighbour lists pruned back to M by distance)
        for l in range(min(lvl, self.top_level), -1, -1):
            W = self._search_layer(v, ep, self.ef_construction, l)
            nbs = self._select_neighbors(W, self.M)
            for nb in nbs:
                self.links[nid][l].add(nb)
                if l < len(self.links[nb]):
                    self.links[nb][l].add(nid)
                    cap = 2 * self.M if l == 0 else self.M
                    if len(self.links[nb][l]) > cap:
                        keep = self._select_neighbors(
                            self._dists(self.vectors[nb],
                                        list(self.links[nb][l])), cap)
                        # never drop the reciprocal edge to the newest node:
                        # pruning it turns the graph directed and severs
                        # older regions from newly inserted ones.
                        if nid not in keep:
                            keep = keep[:max(1, cap - 1)] + [nid]
                        self.links[nb][l] = set(keep)
            ep = [i for _d, i in W][:1] or ep
        if lvl > self.top_level:
            self.top_level = lvl
            self.entry = nid
        return nid

    def writable(self):
        if self._native is not None:
            return not self._native.read_only
        return bool(getattr(self, '_mmap', None) is not None and
                    getattr(self._mmap, 'mode', 'r') in ('r+', 'c'))

    def _grow_mmap(self, extra=1):
        """Grow a memmap-backed vector block.

        Windows will not let the same file be reopened for writing while a
        mapping is still alive, so the old mapping is copied out, dropped
        and garbage collected before the bigger one is created."""
        import gc
        old = self._mmap
        n, dim = len(old), self.dim
        new_n = max(n + int(extra), int(n * 1.5) + 1)
        path = Path(self._mmap_path)
        data = np.array(old[:len(self.vectors)], dtype=np.float64)  # copy
        self._mmap = None
        self._mat = None
        self.vectors = []
        del old
        gc.collect()
        new = np.lib.format.open_memmap(str(path), mode='w+',
                                        dtype=np.float64,
                                        shape=(new_n, dim))
        new[:len(data)] = data
        new.flush()
        self._mmap = new
        self.vectors = [new[i] for i in range(len(data))]
        return new_n

    def _migrate_native(self, extra=1):
        """Enlarge the native reservation: one explicit copy into a bigger
        block, then an atomic swap. Counted in self._migrations so the cost is
        visible instead of hidden inside a growth heuristic."""
        import os
        from papercrane.unified import vecnative
        need = self._native.rows + int(extra)
        new_cap = max(need + 256, int(need * 1.5) + 1)
        old = self._native
        path = Path(old.path)
        tmp = path.with_name(path.name + '.migrate')
        data = np.array(old.matrix(), dtype=np.float64)   # copy out of old map
        blk = vecnative.NativeVectorBlock(str(tmp), self.dim, new_cap)
        if len(data):
            blk.append_many(data)
        blk.flush()
        blk.close()
        old.close()
        try:
            os.replace(str(tmp), str(path))
        except OSError:
            path.write_bytes(tmp.read_bytes())
            tmp.unlink()
        self._native = vecnative.NativeVectorBlock(str(path), self.dim, new_cap)
        self._mmap = self._native.matrix()
        self.vectors = [self._native.row(k) for k in range(self._native.rows)]
        self._mat = None
        self._migrations += 1
        return new_cap

    def append(self, vec, key=None, meta=None):
        """Append to a WRITABLE index (writes through to disk)."""
        if getattr(self, '_mmap', None) is None:
            return self.add(vec, key=key, meta=meta)
        if not self.writable():
            raise VectorError('index was loaded read-only; load it with '
                              'writable=True to append')
        if self._native is None and len(self._mmap) <= len(self.vectors):
            self._grow_mmap()
        i = len(self.vectors)
        v = self._prep(vec)
        if self._native is not None:
            # the native store owns the rows: appending through it bumps the
            # committed count without remapping, and the view is re-sliced.
            # Crossing the reservation is an explicit, counted migration -
            # never a silent remap, and never a refusal in the steady state.
            if self._native.rows >= self._native.capacity_rows:
                self._migrate_native()
            self._native.append(v)
            self._mmap = self._native.matrix()
        else:
            self._mmap[i] = v
        self.vectors.append(self._mmap[i])
        self.keys.append(key if key is not None else str(i))
        self.metas.append(dict(meta or {}))
        self.levels.append(0)
        self.links.append([set()])
        if key is not None:
            self._key2id[key] = i
        # link to the nearest existing nodes (both directions, no pruning):
        # good enough for incremental appends on a disk-backed index
        if i > 0:
            mat = self._matrix()[:i]
            if self.metric == 'cosine':
                d = 1.0 - mat @ v
            else:
                dd = mat - v
                d = (dd * dd).sum(axis=1)
            order = np.argsort(d)[:self.M]
            for nb in order:
                nb = int(nb)
                self.links[i][0].add(nb)
                if 0 < len(self.links[nb]):
                    self.links[nb][0].add(i)
            # reachability: the beam search starts at the entry point, so an
            # appended node that nothing on the entry's frontier points to
            # would be invisible - link it there explicitly
            if self.entry is not None and 0 < len(self.links[self.entry]):
                self.links[self.entry][0].add(i)
        self._mat = None
        # the vector went through the memmap, but links/keys/metas live in
        # graph.json: without re-saving them a reloaded index would have a
        # vector row the graph knows nothing about
        try:
            self._save_graph(
                Path(self._mmap_path).parent, self._storage,
                capacity_rows=(self._native.capacity_rows
                               if self._native is not None else None))
            self._save_error = None
        except Exception as e:
            self._save_error = '%s: %s' % (type(e).__name__, str(e)[:100])
        return i

    def flush(self):
        if self._native is not None:
            return self._native.flush()
        mm = getattr(self, '_mmap', None)
        if mm is not None:
            try:
                mm.flush()
            except Exception:
                pass
        return True

    def reload(self):
        """Re-open the store from disk (verifies what was flushed)."""
        d = getattr(self, '_dir', None)
        if d is None:
            return self
        ix = HNSWIndex.load(d, writable=self.writable())
        if self._native is not None:
            self._native.close()
            self._native = None
        return ix

    def add_many(self, items):
        """items: iterable of (key, vec[, meta]) or (vec, key[, meta]);
        the order is detected from the first element. Returns ids."""
        out = []
        for it in items:
            first = it[0]
            if isinstance(first, str):
                k = first
                v = it[1]
                m = it[2] if len(it) > 2 else None
            else:
                v = first
                k = it[1] if len(it) > 1 else None
                m = it[2] if len(it) > 2 else None
            out.append(self.add(v, key=k, meta=m))
        return out

    def delete(self, key):
        """Tombstone a key (graph not rewired); True when it existed."""
        nid = self._key2id.get(key)
        if nid is None or nid in self.deleted:
            return False
        self.deleted.add(nid)
        return True

    def contains(self, key):
        nid = self._key2id.get(key)
        return nid is not None and nid not in self.deleted

    # --------------------------------------------------------------- read
    def _match(self, meta, where):
        if not where:
            return True
        for k, v in where.items():
            if str(meta.get(k)) != str(v):
                return False
        return True

    def search(self, vec, k=10, ef=None, where=None):
        """k-NN search; returns [{id, key, score, meta}] nearest first.

        where={...} applies a metadata filter (exact match on the stored
        meta fields); the beam over-fetches so k filtered hits are still
        returned when the index holds enough matching vectors."""
        if self.entry is None:
            return []
        q = self._prep(vec)
        need = int(k)
        ef = int(ef or max(self.ef_search, need * 4))
        if where:
            ef = max(ef, need * 16)
        ep = [self.entry]
        for l in range(self.top_level, 0, -1):
            ep = [i for _d, i in self._search_layer(q, ep, 1, l)][:1] or ep
        W = self._search_layer(q, ep, max(ef, need), 0)
        out = []
        for d, i in sorted(W):
            if i in self.deleted:
                continue
            if not self._match(self.metas[i], where):
                continue
            out.append({'id': i, 'key': self.keys[i],
                        'score': round(float(d), 6),
                        'meta': self.metas[i]})
            if len(out) >= need:
                break
        return out

    # ------------------------------------------------ SQ8 quantisation
    def quantize_codes(self):
        """Scalar-quantise every vector to int8 (SQ8) and return the codes
        plus the memory ratio vs float64 storage."""
        mat = self._matrix()
        if len(mat) == 0:
            return {'n': 0, 'ratio': 1.0}
        lo = mat.min(axis=0)
        hi = mat.max(axis=0)
        span = np.where(hi - lo == 0, 1.0, hi - lo)
        codes = np.round((mat - lo) / span * 255.0).astype(np.uint8)
        self._codes = {'codes': codes, 'lo': lo, 'span': span}
        f64 = mat.astype(np.float64).nbytes
        q8 = codes.nbytes + lo.nbytes + span.nbytes
        return {'n': len(mat), 'float_bytes': f64, 'sq8_bytes': int(q8),
                'ratio': round(q8 / max(1, f64), 4),
                'bits_per_value': 8}

    def dequantize(self):
        if not getattr(self, '_codes', None):
            self.quantize_codes()
        c = self._codes
        return c['lo'] + (c['codes'].astype(np.float64) / 255.0) * c['span']

    def search_quantized(self, vec, k=10, ef=None, where=None):
        """ANN search whose distances come from the SQ8 codes (memory
        small, accuracy slightly lower - measured by recall_quantized)."""
        if not getattr(self, '_codes', None):
            self.quantize_codes()
        codes = self._codes
        q = self._prep(vec)
        if self.metric == 'cosine':
            approx = codes['lo'] + (codes['codes'].astype(np.float64)
                                    / 255.0) * codes['span']
            norms = np.linalg.norm(approx, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            approx = approx / norms
            d = 1.0 - approx @ q
        else:
            approx = codes['lo'] + (codes['codes'].astype(np.float64)
                                    / 255.0) * codes['span']
            d = ((approx - q) ** 2).sum(axis=1)
        order = np.argsort(d)
        out = []
        for i in order:
            i = int(i)
            if i in self.deleted or not self._match(self.metas[i], where):
                continue
            out.append({'id': i, 'key': self.keys[i],
                        'score': round(float(d[i]), 6),
                        'meta': self.metas[i]})
            if len(out) >= int(k):
                break
        return out

    def recall_quantized(self, queries, k=5):
        hit = tot = 0
        for q in queries:
            a = [r['key'] for r in self.search_quantized(q, k=k)]
            b = [r['key'] for r in self.brute_force(q, k=k)]
            hit += len(set(a) & set(b))
            tot += len(b)
        return {'queries': len(queries), 'k': k,
                'recall': round(hit / tot, 4) if tot else 0.0}

    def add_batch(self, vectors, keys=None, metas=None):
        """Batch insert: one call, one cache invalidation (v1.3.0)."""
        keys = keys or [None] * len(vectors)
        metas = metas or [None] * len(vectors)
        ids = []
        for v, k, m in zip(vectors, keys, metas):
            ids.append(self.add(v, key=k, meta=m))
        self._mat = None
        return ids

    def brute_force(self, vec, k=10):
        """Exact k-NN over all live vectors (ground truth/recall)."""
        q = self._prep(vec)
        ids = [i for i in range(len(self.vectors)) if i not in self.deleted]
        ds = self._dists(q, ids)
        ds.sort()
        out = []
        for d, i in ds[:k]:
            out.append({'id': i, 'key': self.keys[i],
                        'score': round(float(d), 6), 'meta': self.metas[i]})
        return out

    def recall(self, queries, k=5):
        """Measured recall@k of the HNSW search against brute force."""
        n_q = len(queries) if queries is not None else 0
        if n_q == 0:
            return {'queries': 0, 'recall': 0.0}
        hit = 0
        tot = 0
        for q in queries:
            approx = [r['key'] for r in self.search(q, k=k)]
            exact = [r['key'] for r in self.brute_force(q, k=k)]
            hit += len(set(approx) & set(exact))
            tot += len(exact)
        return {'queries': n_q, 'k': k,
                'recall': round(hit / tot, 4) if tot else 0.0}

    def stats(self):
        links = sum(len(s) for node in self.links for s in node)
        return {'dim': self.dim, 'M': self.M, 'metric': self.metric,
                'vectors': len(self.vectors), 'live': len(self.vectors)
                - len(self.deleted), 'deleted': len(self.deleted),
                'levels': self.top_level + 1, 'links': links,
                'ef_construction': self.ef_construction,
                'ef_search': self.ef_search}

    # -------------------------------------------------------- persistence
    def _save_graph(self, d, storage='array', capacity_rows=None):
        """Write graph.json (links/keys/metas). Kept separate from
        the vector write so an append on a live memmap can persist
        the graph without reopening the mapped vector file."""
        d = Path(d)
        graph = {
            'fmt': 'pc-hnsw-1', 'dim': self.dim, 'M': self.M,
            'storage': storage, 'capacity_rows': capacity_rows,
            'metric': self.metric, 'ef_construction': self.ef_construction,
            'ef_search': self.ef_search, 'entry': self.entry,
            'top_level': self.top_level, 'keys': self.keys,
            'metas': self.metas, 'levels': self.levels,
            'deleted': sorted(self.deleted),
            'links': [[sorted(s) for s in node] for node in self.links],
        }
        (d / 'graph.json').write_text(
            json.dumps(graph, ensure_ascii=False), encoding='utf-8')
        return d

    def build_native(self, vectors, keys=None, metas=None, seed=7):
        '''Build the graph with the native builder, then use the normal search
        paths. The graph shape matches the incremental one, so only
        construction moves.'''
        from papercrane.unified import vecbuild
        mat = np.ascontiguousarray(np.asarray(vectors, dtype=np.float64))
        if mat.ndim != 2 or mat.shape[1] != self.dim:
            raise VectorError('expected (n, %d), got %r' % (self.dim, mat.shape))
        rep = vecbuild.build(mat, self.M, self.ef_construction, self.metric, seed)
        n = int(mat.shape[0])
        self.vectors = [mat[i] for i in range(n)]
        self.keys = list(keys) if keys is not None else [str(i) for i in range(n)]
        self.metas = ([dict(m) for m in metas] if metas is not None
                      else [{} for _ in range(n)])
        self.levels = list(rep['levels'])
        self.links = rep['links']
        self.entry = None if rep['entry'] < 0 else int(rep['entry'])
        self.top_level = int(rep['top_level'])
        self._key2id = {k: i for i, k in enumerate(self.keys)}
        self._mat = None
        self._native_build = rep
        return rep

    def build_bulk(self, items):
        '''Build this index from a batch. Uses the native builder by default;
        PC_VECTOR_BUILD=incremental forces the old per-vector add route.'''
        import os
        import time
        vectors, keys, metas = [], [], []
        for it in items:
            first = it[0]
            if isinstance(first, str):
                k = first
                v = it[1]
                m = it[2] if len(it) > 2 else None
            else:
                v = first
                k = it[1] if len(it) > 1 else None
                m = it[2] if len(it) > 2 else None
            vectors.append(self._prep(v))
            keys.append(k if k is not None else str(len(keys)))
            metas.append(dict(m or {}))
        pref = os.environ.get('PC_VECTOR_BUILD', 'native').strip().lower()
        native_ok = pref not in ('incremental', 'python', 'add', 'off', '0',
                                 'false', 'no')
        t0 = time.perf_counter()
        if native_ok:
            rep = self.build_native(vectors, keys=keys, metas=metas)
            route = 'native'
        else:
            self.vectors = []
            self.keys, self.metas, self.levels, self.links = [], [], [], []
            self.entry, self.top_level, self._key2id = None, -1, {}
            for i, v in enumerate(vectors):
                self.add(v, key=keys[i], meta=metas[i])
            rep = {'nodes': len(vectors), 'dist_calls': 0}
            route = 'incremental'
        rep['route'] = route
        rep['elapsed_s'] = time.perf_counter() - t0
        return rep

    def save(self, directory, mmap=False):
        """Persist the index. mmap=True writes the vector block as a real
        on-disk numpy memmap so a large index is paged in on demand instead
        of being materialised in the python heap."""
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        if self.vectors:
            mat = np.stack(self.vectors).astype(np.float64)
        else:
            mat = np.zeros((0, self.dim), dtype=np.float64)
        storage = 'array'
        if mmap:
            if _store_backend() == 'native':
                from papercrane.unified import vecnative
                rows = int(mat.shape[0])
                cap = max(rows + 256, int(rows * 1.5) + 1)
                blk = vecnative.NativeVectorBlock(str(d / 'vectors.bin'),
                                                 self.dim, cap)
                if rows:
                    blk.append_many(mat)
                blk.flush()
                blk.close()
                self._mmap_path = str(d / 'vectors.bin')
                storage = 'native'
            else:
                mm = np.lib.format.open_memmap(str(d / 'vectors.npy'),
                                               mode='w+', dtype=np.float64,
                                               shape=mat.shape)
                mm[:] = mat
                mm.flush()
                storage = 'mmap'
        else:
            np.save(str(d / 'vectors.npy'), mat)
        self._dir = str(d)
        self._storage = storage
        self._save_graph(d, storage,
                         capacity_rows=(cap if storage == 'native' else None))
        return d

    @classmethod
    def load(cls, directory, writable=False):
        d = Path(directory)
        graph = json.loads((d / 'graph.json').read_text(encoding='utf-8'))
        if graph.get('fmt') != 'pc-hnsw-1':
            raise VectorError('unsupported index format %r'
                              % graph.get('fmt'))
        ix = cls(graph['dim'], M=graph['M'], metric=graph['metric'],
                 ef_construction=graph['ef_construction'],
                 ef_search=graph['ef_search'])
        ix._mmap_path = str(d / 'vectors.npy')
        ix._dir = str(d)
        ix._storage = graph.get('storage', 'array')
        if ix._storage == 'native':
            from papercrane.unified import vecnative
            cap = int(graph.get('capacity_rows') or 0)
            if cap <= 0:
                raise VectorError('native store %r records no capacity'
                                  % str(d))
            blk = vecnative.NativeVectorBlock(str(d / 'vectors.bin'),
                                              graph['dim'], cap,
                                              read_only=(not writable))
            ix._native = blk
            ix._mmap_path = str(d / 'vectors.bin')
            ix._mmap = blk.matrix()
            ix.vectors = [blk.row(i) for i in range(blk.rows)]
        elif graph.get('storage') == 'mmap':
            # writable=True opens 'r+' (Windows needs a real write mapping
            # for append/flush; copy-on-write 'c' is used as a fallback)
            mode = 'r+'
            if writable:
                try:
                    arr = np.load(str(d / 'vectors.npy'), mmap_mode=mode)
                except Exception:
                    arr = np.load(str(d / 'vectors.npy'), mmap_mode='c')
            else:
                arr = np.load(str(d / 'vectors.npy'), mmap_mode='r')
            ix._mmap = arr
            ix.vectors = [arr[i] for i in range(len(arr))]
        else:
            arr = np.load(str(d / 'vectors.npy'))
            ix.vectors = [np.asarray(v, dtype=np.float64) for v in arr]
        ix.keys = list(graph['keys'])
        ix.metas = [dict(m) for m in graph['metas']]
        ix.levels = list(graph['levels'])
        ix.links = [[set(s) for s in node] for node in graph['links']]
        ix.deleted = set(graph['deleted'])
        ix.entry = graph['entry']
        ix.top_level = graph['top_level']
        ix._key2id = {k: i for i, k in enumerate(ix.keys)}
        ix._mat = None
        return ix


def benchmark(n=3000, dim=64, clusters=8, M=16, ef_construction=200,
              ef_search=64, queries=40, k=10, seed=5, metric='cosine'):
    """Measure this HNSW implementation: build throughput, query latency
    (p50/p95/mean), recall@k against brute force, and the brute-force
    speedup. Returns a JSON-friendly dict."""
    import numpy as _np
    import time as _t
    rng = _np.random.default_rng(int(seed))
    centers = rng.normal(size=(int(clusters), int(dim)))
    per = max(1, int(n) // int(clusters))
    X = _np.vstack([c + 0.35 * rng.normal(size=(per, int(dim)))
                    for c in centers])
    n = len(X)
    ix = HNSWIndex(int(dim), M=int(M), ef_construction=int(ef_construction),
                   ef_search=int(ef_search), metric=metric)
    t0 = _t.perf_counter()
    for i, v in enumerate(X):
        ix.add(v, key='b%d' % i)
    build_s = round(_t.perf_counter() - t0, 3)
    qs = X[rng.choice(n, min(int(queries), n), replace=False)]
    lats = []
    for q in qs:
        t1 = _t.perf_counter()
        ix.search(q, k=k)
        lats.append((_t.perf_counter() - t1) * 1000.0)
    lats.sort()
    brute = []
    for q in qs[:max(1, min(10, len(qs)))]:
        t1 = _t.perf_counter()
        ix.brute_force(q, k=k)
        brute.append((_t.perf_counter() - t1) * 1000.0)
    rec = ix.recall(qs[:min(20, len(qs))], k=k)['recall']
    ann_mean = sum(lats) / max(1, len(lats))
    brute_mean = sum(brute) / max(1, len(brute))
    return {'n': n, 'dim': int(dim), 'M': int(M), 'metric': metric,
            'ef_construction': int(ef_construction),
            'ef_search': int(ef_search), 'k': int(k),
            'build_s': build_s,
            'build_per_s': round(n / build_s, 1) if build_s else None,
            'query_ms_mean': round(ann_mean, 3),
            'query_ms_p50': round(lats[len(lats) // 2], 3),
            'query_ms_p95': round(lats[min(len(lats) - 1,
                                           int(len(lats) * 0.95))], 3),
            'brute_ms_mean': round(brute_mean, 3),
            'speedup_vs_brute': (round(brute_mean / ann_mean, 1)
                                 if ann_mean else None),
            'recall_at_k': rec, 'vectors': n,
            'levels': ix.top_level + 1,
            'links': sum(len(s) for node in ix.links for s in node)}


class VectorStore:
    """Multi-collection HNSW store persisted under <root>/<name>/."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._ix = {}

    # ------------------------------------------------------- collections
    def create(self, name, dim, M=16, ef_construction=200, ef_search=64,
               metric='cosine', overwrite=False):
        d = self.root / str(name)
        if d.exists() and not overwrite:
            raise VectorError('collection %r already exists' % (name,))
        ix = HNSWIndex(dim, M=M, ef_construction=ef_construction,
                       ef_search=ef_search, metric=metric)
        self._ix[str(name)] = ix
        ix.save(d)
        return ix.stats()

    def build(self, name, items, M=16, ef_construction=200, ef_search=64,
              metric='cosine', overwrite=False, save=True):
        '''Create a collection from a batch in one call.'''
        name = str(name)
        items = list(items)
        if not items:
            raise VectorError('build needs at least one item')
        first = items[0]
        dim = len(first[1] if isinstance(first[0], str) else first[0])
        self.create(name, dim, M=M, ef_construction=ef_construction,
                    ef_search=ef_search, metric=metric, overwrite=overwrite)
        ix = self._ix[name]
        rep = ix.build_bulk(items)
        if save:
            ix.save(self.root / name, mmap=True)
        rep['collection'] = name
        rep['dim'] = int(dim)
        rep['vectors'] = len(ix.vectors)
        return rep

    def get(self, name):
        name = str(name)
        if name not in self._ix:
            d = self.root / name
            if not (d / 'graph.json').is_file():
                raise VectorError('no collection %r' % (name,))
            self._ix[name] = HNSWIndex.load(d)
        return self._ix[name]

    def drop(self, name):
        import shutil
        d = self.root / str(name)
        self._ix.pop(str(name), None)
        if d.is_dir():
            shutil.rmtree(str(d))
            return True
        return False

    def collections(self):
        out = []
        for p in sorted(self.root.iterdir()):
            if p.is_dir() and (p / 'graph.json').is_file():
                try:
                    st = self.get(p.name).stats()
                except Exception as e:
                    st = {'error': str(e)[:80]}
                st['name'] = p.name
                out.append(st)
        return out

    # ------------------------------------------------------------- ops
    def add(self, name, key, vec, meta=None, save=True):
        ix = self.get(name)
        nid = ix.add(vec, key=key, meta=meta)
        if save:
            ix.save(self.root / str(name))
        return nid

    def add_many(self, name, items, save=True):
        ix = self.get(name)
        ids = ix.add_many(items)
        if save:
            ix.save(self.root / str(name))
        return ids

    def search(self, name, vec, k=10, ef=None, where=None):
        return self.get(name).search(vec, k=k, ef=ef, where=where)

    def delete(self, name, key, save=True):
        ix = self.get(name)
        ok = ix.delete(key)
        if ok and save:
            ix.save(self.root / str(name))
        return ok

    def stats(self):
        cols = self.collections()
        return {'root': str(self.root), 'collections': len(cols),
                'detail': cols,
                'vectors': sum(c.get('vectors', 0) for c in cols),
                'live': sum(c.get('live', 0) for c in cols)}

    # ------------------------------------------------ ledger integration
    def index_ledger(self, manager, name='ledger', n=500, dim=8):
        """Embed real quantum-ledger rows into a searchable collection.

        Feature vector (dim 8): quantum entropy, dominant phase (sin/cos),
        max amplitude, changed flag, hour of day (sin/cos), event index.
        Creates the collection on first use and upserts by row hash."""
        try:
            if not (self.root / str(name) / 'graph.json').is_file():
                self.create(name, dim)
        except VectorError:
            pass
        rows = []
        try:
            rows = manager.ledger().read(n)
        except Exception:
            rows = []
        items = []
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                continue
            ent = float(r.get('_entropy') or 0.0)
            ph = float(r.get('_phase') or 0.0)
            amp = float(r.get('_amp') or 0.0)
            chg = 1.0 if r.get('changed') else 0.0
            ts = str(r.get('ts') or '')
            try:
                hour = int(ts.split('T')[1][:2])
            except Exception:
                hour = 0
            vec = [ent, math.cos(ph), math.sin(ph), amp, chg,
                   math.sin(2 * math.pi * hour / 24.0),
                   math.cos(2 * math.pi * hour / 24.0),
                   (i % 10) / 10.0]
            if float(np.linalg.norm(np.asarray(vec, dtype=np.float64)))                     == 0.0:
                continue   # skip zero rows (no direction to index)
            key = '%s|%s|%s' % (r.get('kind'), r.get('target'),
                                r.get('ts'))
            items.append((vec, key, {'kind': r.get('kind'),
                                     'target': r.get('target'),
                                     'status': r.get('status'),
                                     'event': r.get('event')}))
        if items:
            self.add_many(name, items)
        return {'collection': name, 'indexed': len(items)}
