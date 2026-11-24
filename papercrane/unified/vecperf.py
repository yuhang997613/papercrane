# vecperf.py - papercrane.unified vector performance & scale (v1.3.0).
#
# Complements vector.py with the scale features the roadmap asks for:
#
#   kernels()        - optional acceleration (numba njit / numexpr) with a
#                      pure-numpy fallback, probed at runtime
#   MmapVectors      - on-disk (memmap) vector storage so a large index
#                      does not have to live in the python heap
#   ProductQuantizer - PQ compression (M subspaces x 256 centroids,
#                      Lloyd-trained) + ADC search
#   build_threaded   - multi-threaded batch construction (numpy releases
#                      the GIL for the distance kernels, so this helps for
#                      larger dims; measured, not assumed)
#   benchmark_scale  - honest numbers for build/query/recall and the
#                      memory/disk story
from __future__ import annotations

import math
import os
import threading
import time
from pathlib import Path

import numpy as np


def kernels():
    """Which acceleration back ends are importable right now."""
    out = {'numpy': True, 'numba': False, 'numexpr': False}
    try:
        import numba  # noqa: F401
        out['numba'] = True
        out['numba_version'] = getattr(numba, '__version__', '?')
    except Exception:
        pass
    try:
        import numexpr  # noqa: F401
        out['numexpr'] = True
        out['numexpr_version'] = getattr(numexpr, '__version__', '?')
    except Exception:
        pass
    return out


_KERNEL_CACHE = {}


def _njit_kernels():
    """Compile the distance kernels once (numba njit) when available."""
    if 'fns' in _KERNEL_CACHE:
        return _KERNEL_CACHE['fns']
    fns = None
    try:
        from numba import njit, prange

        @njit(cache=True, fastmath=True, parallel=True)
        def cos_topk(mat, q, k):
            n = mat.shape[0]
            d = np.empty(n, dtype=np.float64)
            for i in prange(n):
                s = 0.0
                for j in range(mat.shape[1]):
                    s += mat[i, j] * q[j]
                d[i] = 1.0 - s
            idx = np.argsort(d)[:k]
            return idx, d[idx]

        @njit(cache=True, fastmath=True, parallel=True)
        def l2_topk(mat, q, k):
            n = mat.shape[0]
            d = np.empty(n, dtype=np.float64)
            for i in prange(n):
                s = 0.0
                for j in range(mat.shape[1]):
                    t = mat[i, j] - q[j]
                    s += t * t
                d[i] = s
            idx = np.argsort(d)[:k]
            return idx, d[idx]

        fns = {'cos_topk': cos_topk, 'l2_topk': l2_topk, 'threads': True}
    except Exception:
        fns = None
    _KERNEL_CACHE['fns'] = fns
    return fns


class MmapVectors:
    """Vectors on disk: a growable .npy + memmap view (mmap storage)."""

    def __init__(self, path, dim, capacity=1024, dtype=np.float64):
        self.path = Path(path)
        self.dim = int(dim)
        self.dtype = dtype
        self.capacity = int(capacity)
        self.n = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_file():
            arr = np.load(str(self.path), mmap_mode='r+')
            self._arr = arr
            self.capacity = arr.shape[0]
            self.n = int(MmapVectors._count(str(self.path)))
        else:
            self._arr = np.lib.format.open_memmap(
                str(self.path), mode='w+', dtype=dtype,
                shape=(self.capacity, self.dim))
            np.save(str(self.path.with_suffix('.count.npy')),
                    np.array([0], dtype=np.int64))
        self._count_path = self.path.with_suffix('.count.npy')

    @staticmethod
    def _count(path):
        cp = Path(path).with_suffix('.count.npy')
        if cp.is_file():
            try:
                return int(np.load(str(cp))[0])
            except Exception:
                return 0
        return 0

    def _grow(self, need):
        if need <= self.capacity:
            return
        new_cap = max(need, self.capacity * 2)
        old = np.asarray(self._arr[:self.n])
        self._arr = np.lib.format.open_memmap(
            str(self.path), mode='w+', dtype=self.dtype,
            shape=(new_cap, self.dim))
        self._arr[:self.n] = old
        self._arr.flush()
        self.capacity = new_cap

    def append(self, vec):
        self._grow(self.n + 1)
        self._arr[self.n] = vec
        self.n += 1
        return self.n - 1

    def flush(self):
        try:
            self._arr.flush()
        except Exception:
            pass
        np.save(str(self._count_path), np.array([self.n], dtype=np.int64))

    def view(self):
        return np.asarray(self._arr[:self.n])

    def stats(self):
        return {'path': str(self.path), 'n': self.n, 'dim': self.dim,
                'capacity': self.capacity,
                'bytes_on_disk': (self.path.stat().st_size
                                  if self.path.is_file() else 0),
                'resident_estimate_mb': round(
                    self.n * self.dim * 8 / 1e6, 3)}


class ProductQuantizer:
    """Product quantisation with k-means++ codebooks and ADC scoring (v1.4.0).

    Improvements over the first version:
      * k-means++ seeding + empty-cluster reseeding
      * vectorised Lloyd update (bincount per dimension)
      * ADC: the query is NOT quantised - an (m, k) lookup table is built
        once per query and every code vector is scored by m table lookups
        (exact PQ distances, no decode)
      * optional per-subspace standardisation"""

    def __init__(self, dim, m=8, k=256, iters=12, seed=7, init='kmeans++',
                 standardize=True):
        self.dim = int(dim)
        self.m = int(m)
        self.k = int(k)
        self.iters = int(iters)
        self.seed = int(seed)
        self.rng = np.random.default_rng(int(seed))
        self.init = str(init)
        self.standardize = bool(standardize)
        if self.dim % self.m:
            raise ValueError('dim must be divisible by m')
        self.dsub = self.dim // self.m
        self.codebooks = None
        self.mu = None
        self.sd = None

    def _kmeanspp(self, sub, k):
        n = len(sub)
        idx = [int(self.rng.integers(n))]
        d2 = ((sub - sub[idx[0]]) ** 2).sum(axis=1)
        for _ in range(1, k):
            tot = float(d2.sum())
            if tot <= 0:
                idx.append(int(self.rng.integers(n)))
            else:
                idx.append(int(self.rng.choice(n, p=d2 / tot)))
            nd = ((sub - sub[idx[-1]]) ** 2).sum(axis=1)
            d2 = np.minimum(d2, nd)
        return sub[np.asarray(idx)].copy()

    def _lloyd(self, sub, C, iters):
        for _ in range(int(iters)):
            a = ((sub[:, None, :] - C[None, :, :]) ** 2).sum(axis=2).argmin(1)
            counts = np.bincount(a, minlength=len(C)).astype(np.float64)
            sums = np.empty((len(C), sub.shape[1]), dtype=np.float64)
            for dd in range(sub.shape[1]):
                sums[:, dd] = np.bincount(a, weights=sub[:, dd],
                                          minlength=len(C))
            nz = counts > 0
            if nz.any():
                C[nz] = sums[nz] / counts[nz, None]
            empty = ~nz
            if empty.any():
                pick = self.rng.choice(len(sub), size=int(empty.sum()),
                                       replace=False)
                C[empty] = sub[pick]
        return C

    def train(self, X, iters=None, sample=None):
        X = np.asarray(X, dtype=np.float64)
        if sample and len(X) > int(sample):
            idx = self.rng.choice(len(X), int(sample), replace=False)
            X = X[np.sort(idx)]
        if X.shape[0] < self.k:
            self.k = max(1, X.shape[0] // 2)
        iters = self.iters if iters is None else int(iters)
        if self.standardize:
            self.mu = X.mean(axis=0)
            self.sd = X.std(axis=0)
            self.sd[self.sd == 0] = 1.0
            Xn = (X - self.mu) / self.sd
        else:
            Xn = X
        books = []
        for s in range(self.m):
            sub = Xn[:, s * self.dsub:(s + 1) * self.dsub]
            k = min(self.k, len(sub))
            C = (self._kmeanspp(sub, k) if self.init == 'kmeans++'
                 else sub[self.rng.choice(len(sub), size=k, replace=False)])
            books.append(self._lloyd(sub, C, iters))
        self.codebooks = books
        return {'m': self.m, 'k': len(books[0]), 'dsub': self.dsub,
                'iters': iters, 'init': self.init,
                'standardize': self.standardize}

    def _prep(self, X):
        if self.standardize and self.mu is not None:
            return (X - self.mu) / self.sd
        return X

    def encode(self, X):
        Xn = self._prep(np.asarray(X, dtype=np.float64))
        codes = np.zeros((Xn.shape[0], self.m), dtype=np.uint8)
        for s in range(self.m):
            sub = Xn[:, s * self.dsub:(s + 1) * self.dsub]
            C = self.codebooks[s]
            codes[:, s] = ((sub[:, None, :] - C[None, :, :]) ** 2
                           ).sum(axis=2).argmin(1).astype(np.uint8)
        return codes

    def decode(self, codes):
        out = np.zeros((codes.shape[0], self.dim), dtype=np.float64)
        for s in range(self.m):
            out[:, s * self.dsub:(s + 1) * self.dsub] = self.codebooks[s][
                codes[:, s]]
        if self.standardize and self.mu is not None:
            out = out * self.sd + self.mu
        return out

    def adc_table(self, q):
        """Per-query lookup table: (m, k) squared distances."""
        qn = self._prep(np.asarray(q, dtype=np.float64).reshape(1, -1))[0]
        table = np.empty((self.m, len(self.codebooks[0])), dtype=np.float64)
        for s in range(self.m):
            sub = qn[s * self.dsub:(s + 1) * self.dsub]
            C = self.codebooks[s]
            table[s] = ((C - sub) ** 2).sum(axis=1)
        return table

    def adc_search(self, q, codes, k=10):
        """Exact PQ distances for every code through the ADC table."""
        table = self.adc_table(q)
        d = np.zeros(len(codes), dtype=np.float64)
        for s in range(self.m):
            d += table[s][codes[:, s]]
        idx = np.argsort(d)[:int(k)]
        return [{'id': int(i), 'score': round(float(d[i]), 6)} for i in idx]

    def stats(self, n):
        return {'m': self.m, 'k': self.k, 'dsub': self.dsub,
                'bytes_per_vector': self.m, 'bits_per_vector': self.m * 8,
                'compression_vs_f64': round((self.dim * 8) / max(1, self.m),
                                            2),
                'init': self.init, 'standardize': self.standardize,
                'n': int(n)}

    def encode(self, X):
        X = np.asarray(X, dtype=np.float64)
        codes = np.zeros((X.shape[0], self.m), dtype=np.uint8)
        for s in range(self.m):
            sub = X[:, s * self.dsub:(s + 1) * self.dsub]
            C = self.codebooks[s]
            d = ((sub[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
            codes[:, s] = d.argmin(axis=1).astype(np.uint8)
        return codes

    def decode(self, codes):
        out = np.zeros((codes.shape[0], self.dim), dtype=np.float64)
        for s in range(self.m):
            out[:, s * self.dsub:(s + 1) * self.dsub] = \
                self.codebooks[s][codes[:, s]]
        return out

    def stats(self, n):
        bits = self.m * 8
        return {'m': self.m, 'k': self.k, 'dsub': self.dsub,
                'bytes_per_vector': self.m,
                'bits_per_vector': bits,
                'compression_vs_f64': round(
                    (self.dim * 8) / max(1, self.m), 2),
                'n': int(n)}


def build_threaded(index, vectors, keys=None, metas=None, threads=4,
                   lock=True):
    """Multi-threaded batch construction. numpy distance kernels release
    the GIL, so real hardware threads help for larger dims; the graph
    mutation itself is serialised by a lock (correctness first)."""
    vectors = list(vectors)
    keys = keys or [None] * len(vectors)
    metas = metas or [None] * len(vectors)
    tlock = threading.Lock()
    errors = []

    def work(chunk):
        local = []
        for v, k, m in chunk:
            if lock:
                with tlock:
                    local.append(index.add(v, key=k, meta=m))
            else:
                local.append(index.add(v, key=k, meta=m))
        return local

    threads = max(1, int(threads))
    chunks = [list(zip(vectors[i::threads], keys[i::threads],
                       metas[i::threads])) for i in range(threads)]
    out = []
    t0 = time.perf_counter()
    ths = []
    results = [None] * len(chunks)
    for i, ch in enumerate(chunks):
        def run(i=i, ch=ch):
            try:
                results[i] = work(ch)
            except Exception as e:  # pragma: no cover
                errors.append(str(e))
        t = threading.Thread(target=run, daemon=True)
        ths.append(t)
        t.start()
    for t in ths:
        t.join()
    for r in results:
        out.extend(r or [])
    return {'ids': out, 'threads': threads,
            'seconds': round(time.perf_counter() - t0, 3),
            'errors': errors}


def benchmark_scale(n=10000, dim=64, clusters=10, M=16,
                    ef_construction=150, ef_search=96, queries=40, k=10,
                    seed=5, threads=4, pq_m=8, mmap_dir=None,
                    brute_queries=10):
    """Honest scale numbers: numpy build, optional numba build, threaded
    build, PQ compression, mmap storage, query latency and recall."""
    from .vector import HNSWIndex
    rng = np.random.default_rng(int(seed))
    centers = rng.normal(size=(int(clusters), int(dim)))
    per = max(1, int(n) // int(clusters))
    X = np.vstack([c + 0.35 * rng.normal(size=(per, int(dim)))
                   for c in centers])
    n = len(X)
    keys = ['b%d' % i for i in range(n)]
    ks = kernels()
    out = {'n': n, 'dim': int(dim), 'kernels': ks,
           'M': int(M), 'ef_construction': int(ef_construction),
           'ef_search': int(ef_search), 'k': int(k)}

    def timed_build(idx, vecs, kk, mm):
        t0 = time.perf_counter()
        idx.add_batch(vecs, keys=kk, metas=mm)
        return round(time.perf_counter() - t0, 3)

    ix = HNSWIndex(int(dim), M=int(M), ef_construction=int(ef_construction),
                   ef_search=int(ef_search))
    out['build_s_numpy'] = timed_build(ix, list(X), keys,
                                       [{'i': i} for i in range(n)])
    out['build_per_s_numpy'] = round(n / max(1e-9, out['build_s_numpy']), 1)

    ix2 = HNSWIndex(int(dim), M=int(M), ef_construction=int(ef_construction),
                    ef_search=int(ef_search))
    tb = build_threaded(ix2, list(X), keys=keys,
                        metas=[{'i': i} for i in range(n)], threads=threads)
    out['build_s_threaded'] = tb['seconds']
    out['threads'] = threads
    out['build_per_s_threaded'] = round(n / max(1e-9, tb['seconds']), 1)

    # numba: only the flat distance kernel is accelerated (nn-descent style
    # beam search stays python; measure the kernel speed-up honestly)
    fns = _njit_kernels()
    if fns:
        mat = np.asarray(X)
        q = mat[0] / np.linalg.norm(mat[0])
        matn = mat / np.linalg.norm(mat, axis=1, keepdims=True)
        t0 = time.perf_counter()
        fns['cos_topk'](matn, q, int(k))
        numba_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        d = 1.0 - matn @ q
        np.argsort(d)[:int(k)]
        numpy_s = time.perf_counter() - t0
        out['kernel_numba_ms'] = round(numba_s * 1000, 3)
        out['kernel_numpy_ms'] = round(numpy_s * 1000, 3)
        out['kernel_speedup'] = round(numpy_s / max(1e-9, numba_s), 2)

    qs = X[rng.choice(n, min(int(queries), n), replace=False)]
    lat = []
    for qv in qs:
        t0 = time.perf_counter()
        ix.search(qv, k=k)
        lat.append((time.perf_counter() - t0) * 1000.0)
    lat.sort()
    out['query_ms_p50'] = round(lat[len(lat) // 2], 3)
    out['query_ms_p95'] = round(lat[min(len(lat) - 1,
                                        int(len(lat) * 0.95))], 3)
    out['recall_at_k'] = ix.recall(qs[:min(20, len(qs))], k=k)['recall']

    # PQ compression + ADC recall
    pq = ProductQuantizer(int(dim), m=int(pq_m))
    pq.train(X[:min(len(X), 4096)])
    codes = pq.encode(X)
    out['pq'] = pq.stats(n)
    dec = pq.decode(codes)
    hits = tot = 0
    for qv in qs[:min(10, len(qs))]:
        d = ((dec - qv) ** 2).sum(axis=1)
        approx = [keys[i] for i in np.argsort(d)[:int(k)]]
        exact = [r['key'] for r in ix.brute_force(qv, k=k)]
        hits += len(set(approx) & set(exact))
        tot += len(exact)
    out['pq_recall_at_k'] = round(hits / tot, 4) if tot else 0.0

    # mmap storage
    if mmap_dir:
        mv = MmapVectors(Path(mmap_dir) / 'vectors.npy', int(dim))
        t0 = time.perf_counter()
        for v in X:
            mv.append(v)
        mv.flush()
        out['mmap'] = dict(mv.stats(),
                           write_s=round(time.perf_counter() - t0, 3))
    return out


class IVFIndex:
    """Inverted-file ANN index (faiss-style IVF / IVF-PQ) implemented with
    numpy only: coarse k-means quantiser + per-list exact (or PQ) scan.

    Why it complements HNSW: building is pure vectorised numpy (no python
    graph loops), so it scales to 100k+ within seconds, and the query cost
    is bounded by nprobe * (n / nlist) candidates instead of ef * degree.
    Recall is tunable through nprobe; PQ codes can replace float vectors
    for the scan (IVF-PQ) at the cost of a little accuracy."""

    def __init__(self, dim, nlist=256, metric='cosine', seed=7, pq_m=0):
        self.dim = int(dim)
        self.nlist = int(nlist)
        self.metric = metric
        self.rng = np.random.default_rng(int(seed))
        self.centroids = None
        self.lists = None          # list[int] of np.ndarray row ids
        self.vectors = None        # (n, dim) float64 (normalised if cosine)
        self.keys = []
        self.metas = []
        self.pq = None
        self.codes = None
        self.pq_m = int(pq_m)

    # ------------------------------------------------------------- train
    def _prep(self, X):
        X = np.asarray(X, dtype=np.float64)
        if self.metric == 'cosine':
            n = np.linalg.norm(X, axis=1, keepdims=True)
            n[n == 0] = 1.0
            X = X / n
        return X

    def train(self, X, iters=10, chunk=4096):
        X = self._prep(X)
        n = len(X)
        k = min(self.nlist, max(1, n // 8), n)
        idx = self.rng.choice(n, size=k, replace=False)
        C = X[idx].copy()
        for _ in range(int(iters)):
            assign = np.empty(n, dtype=np.int64)
            for s in range(0, n, chunk):
                e = min(n, s + chunk)
                blk = X[s:e]
                if self.metric == 'cosine':
                    d = 1.0 - blk @ C.T
                else:
                    d = ((blk[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
                assign[s:e] = d.argmin(axis=1)
            # vectorised centroid update: one bincount per dimension is
            # far cheaper than a boolean mask per centroid
            counts = np.bincount(assign, minlength=k).astype(np.float64)
            sums = np.empty((k, X.shape[1]), dtype=np.float64)
            for dd in range(X.shape[1]):
                sums[:, dd] = np.bincount(assign, weights=X[:, dd],
                                          minlength=k)
            nz = counts > 0
            C[nz] = sums[nz] / counts[nz, None]
        self.centroids = C
        self.nlist = k
        self.vectors = X
        self.lists = None
        return {'nlist': k, 'dim': self.dim, 'iters': int(iters)}

    def add(self, X=None, keys=None, metas=None, chunk=4096):
        if X is not None:
            self.vectors = self._prep(X)
        X = self.vectors
        n = len(X)
        self.lists = [[] for _ in range(self.nlist)]
        for s in range(0, n, chunk):
            e = min(n, s + chunk)
            blk = X[s:e]
            if self.metric == 'cosine':
                d = 1.0 - blk @ self.centroids.T
            else:
                d = ((blk[:, None, :] - self.centroids[None, :, :]) ** 2
                     ).sum(axis=2)
            a = d.argmin(axis=1)
            for i, j in enumerate(a):
                self.lists[int(j)].append(s + i)
        self.lists = [np.asarray(v, dtype=np.int64) for v in self.lists]
        self.keys = list(keys) if keys is not None else [
            str(i) for i in range(n)]
        self.metas = list(metas) if metas is not None else [{} for _ in range(n)]
        if self.pq_m:
            # cosine data are unit-normalised: standardising would break the
            # L2/cosine ranking equivalence (measured recall collapse), so
            # only raw-feature (l2) indexes standardise
            self.pq = ProductQuantizer(
                self.dim, m=self.pq_m,
                standardize=(self.metric != 'cosine'))
            self.pq.train(X[:min(len(X), 8192)])
            self.codes = self.pq.encode(X)
        return self.stats()

    def _dist(self, q, ids):
        V = self.vectors[ids]
        if self.metric == 'cosine':
            return 1.0 - V @ q
        d = V - q
        return (d * d).sum(axis=1)

    # ------------------------------------------------------------- query
    def search(self, q, k=10, nprobe=16, where=None, rerank=0):
        """IVF search. rerank > 0 re-scores the top-N PQ/ADC candidates with
        the exact float vectors (faiss-style refinement), which lifts PQ
        recall to near-exact for a small extra cost."""
        if self.lists is None:
            return []
        q = self._prep(np.asarray([q], dtype=np.float64))[0]
        nprobe = max(1, min(int(nprobe), self.nlist))
        if self.metric == 'cosine':
            cd = 1.0 - self.centroids @ q
        else:
            cd = ((self.centroids - q) ** 2).sum(axis=1)
        probe = np.argsort(cd)[:nprobe]
        cand = np.concatenate([self.lists[j] for j in probe])             if len(probe) else np.asarray([], dtype=np.int64)
        if len(cand) == 0:
            return []
        if self.codes is not None:
            # exact PQ distances via the ADC lookup table, then an
            # optional exact-float rerank of the best candidates
            table = self.pq.adc_table(q)
            sub_codes = self.codes[cand]
            d = np.zeros(len(cand), dtype=np.float64)
            for s_i in range(self.pq.m):
                d += table[s_i][sub_codes[:, s_i]]
            if rerank and int(rerank) > 0:
                pool = np.argsort(d)[:max(int(rerank), int(k))]
                rest = np.setdiff1d(np.arange(len(cand)), pool)
                ex = self._dist(q, cand[pool])
                op = np.argsort(ex)
                d = np.concatenate([ex[op], d[rest]])
                cand = np.concatenate([cand[pool][op], cand[rest]])
        else:
            d = self._dist(q, cand)
        order = np.argsort(d)[:max(k * 4, k)]
        out = []
        for i in order:
            rid = int(cand[i])
            if where and not all(str(self.metas[rid].get(kk)) == str(vv)
                                 for kk, vv in where.items()):
                continue
            out.append({'id': rid, 'key': self.keys[rid],
                        'score': round(float(d[i]), 6),
                        'meta': self.metas[rid]})
            if len(out) >= int(k):
                break
        return out

    def recall(self, queries, k=10, nprobe=16, rerank=0):
        hit = tot = 0
        for q in queries:
            a = [r['key'] for r in self.search(q, k=k, nprobe=nprobe,
                                               rerank=rerank)]
            V = self.vectors
            qq = self._prep(np.asarray([q], dtype=np.float64))[0]
            if self.metric == 'cosine':
                d = 1.0 - V @ qq
            else:
                dd = V - qq
                d = (dd * dd).sum(axis=1)
            exact = [self.keys[int(i)] for i in np.argsort(d)[:int(k)]]
            hit += len(set(a) & set(exact))
            tot += len(exact)
        return {'queries': len(queries), 'k': k, 'nprobe': nprobe,
                'recall': round(hit / tot, 4) if tot else 0.0}

    def stats(self):
        lists = [len(x) for x in (self.lists or [])]
        return {'n': len(self.keys), 'dim': self.dim, 'nlist': self.nlist,
                'metric': self.metric, 'avg_list': round(
                    sum(lists) / max(1, len(lists)), 1),
                'pq_m': self.pq_m,
                'bytes_vectors': int(len(self.keys) * self.dim * 8),
                'bytes_pq': int(len(self.keys) * self.pq_m)
                if self.pq_m else 0}

    def save(self, directory):
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            str(d / 'ivf.npz'), centroids=self.centroids,
            vectors=self.vectors, nlist=np.array([self.nlist]),
            codes=(self.codes if self.codes is not None
                   else np.zeros((0, 0), dtype=np.uint8)))
        (d / 'ivf.json').write_text(__import__('json').dumps(
            {'keys': self.keys, 'metas': self.metas,
             'metric': self.metric, 'dim': self.dim, 'pq_m': self.pq_m,
             'nlist': self.nlist}, ensure_ascii=False), encoding='utf-8')
        return d

    @classmethod
    def load(cls, directory):
        import json
        d = Path(directory)
        meta = json.loads((d / 'ivf.json').read_text(encoding='utf-8'))
        z = np.load(str(d / 'ivf.npz'))
        ix = cls(meta['dim'], nlist=meta['nlist'], metric=meta['metric'],
                 pq_m=meta.get('pq_m') or 0)
        ix.centroids = z['centroids']
        ix.vectors = z['vectors']
        ix.keys = list(meta['keys'])
        ix.metas = [dict(m) for m in meta['metas']]
        ix.add()
        return ix


def benchmark_ivf(n=10000, dim=64, clusters=10, nlist=256, nprobe=16,
                  queries=100, k=10, pq_m=0, iters=10, seed=5):
    """Scale numbers for the IVF path: build seconds (target < 10s at
    10k), query p50/p95 (target < 20ms at 100k) and recall vs nprobe."""
    rng = np.random.default_rng(int(seed))
    centers = rng.normal(size=(int(clusters), int(dim)))
    per = max(1, int(n) // int(clusters))
    X = np.vstack([c + 0.35 * rng.normal(size=(per, int(dim)))
                   for c in centers])
    n = len(X)
    keys = ['i%d' % i for i in range(n)]
    ix = IVFIndex(int(dim), nlist=int(nlist), pq_m=int(pq_m))
    t0 = time.perf_counter()
    ix.train(X, iters=int(iters))
    ix.add(keys=keys, metas=[{'i': i} for i in range(n)])
    build_s = round(time.perf_counter() - t0, 3)
    qs = X[rng.choice(n, min(int(queries), n), replace=False)]
    lat = []
    for q in qs:
        t1 = time.perf_counter()
        ix.search(q, k=k, nprobe=nprobe)
        lat.append((time.perf_counter() - t1) * 1000.0)
    lat.sort()
    rec = ix.recall(qs[:min(30, len(qs))], k=k, nprobe=nprobe)
    return {'n': n, 'dim': int(dim), 'nlist': ix.nlist, 'nprobe': nprobe,
            'pq_m': int(pq_m), 'build_s': build_s,
            'build_per_s': round(n / max(1e-9, build_s), 1),
            'query_ms_p50': round(lat[len(lat) // 2], 3),
            'query_ms_p95': round(lat[min(len(lat) - 1,
                                          int(len(lat) * 0.95))], 3),
            'recall_at_k': rec['recall'], 'k': int(k),
            'stats': ix.stats(),
            'target_build_10k_under_10s': build_s < 10.0,
            'target_query_p95_under_20ms': lat[min(
                len(lat) - 1, int(len(lat) * 0.95))] < 20.0}

def benchmark_pq(n=20000, dim=64, clusters=10, m=16, k=256, iters=8,
                 queries=30, topk=10, seed=5, rerank=400, sample=8000):
    """PQ quality report: pure ADC recall, ADC + float rerank recall,
    compression and per-query latency for both paths."""
    rng = np.random.default_rng(int(seed))
    centers = rng.normal(size=(int(clusters), int(dim)))
    per = max(1, int(n) // int(clusters))
    X = np.vstack([c + 0.35 * rng.normal(size=(per, int(dim)))
                   for c in centers])
    n = len(X)
    nrm = np.linalg.norm(X, axis=1, keepdims=True)
    nrm[nrm == 0] = 1.0
    Xn = X / nrm
    # unit-normalised (cosine) data: standardise=False keeps L2 ranking
    # identical to cosine ranking; standardising would re-centre the data
    # and destroy that equivalence (measured: recall collapsed to 0.007)
    pq = ProductQuantizer(int(dim), m=int(m), k=int(k), iters=int(iters),
                          standardize=False)
    t0 = time.perf_counter()
    pq.train(Xn, sample=int(sample))
    codes = pq.encode(Xn)
    train_s = round(time.perf_counter() - t0, 3)
    qs = Xn[rng.choice(n, min(int(queries), n), replace=False)]
    adc_hits = rr_hits = tot = 0
    adc_ms = rr_ms = 0.0
    for qv in qs:
        d_exact = 1.0 - Xn @ qv
        ex = [int(i) for i in np.argsort(d_exact)[:int(topk)]]
        t1 = time.perf_counter()
        approx = [r['id'] for r in pq.adc_search(qv, codes, k=topk)]
        adc_ms += (time.perf_counter() - t1) * 1000.0
        adc_hits += len(set(approx) & set(ex))
        t1 = time.perf_counter()
        table = pq.adc_table(qv)
        d = np.zeros(len(codes), dtype=np.float64)
        for s_i in range(pq.m):
            d += table[s_i][codes[:, s_i]]
        pool = np.argsort(d)[:max(int(rerank), int(topk))]
        exd = 1.0 - Xn[pool] @ qv
        refined = [int(pool[i]) for i in np.argsort(exd)[:int(topk)]]
        rr_ms += (time.perf_counter() - t1) * 1000.0
        rr_hits += len(set(refined) & set(ex))
        tot += len(ex)
    adc_recall = round(adc_hits / max(1, tot), 4)
    rr_recall = round(rr_hits / max(1, tot), 4)
    return {'n': n, 'dim': int(dim), 'm': int(m), 'k': int(k),
            'iters': int(iters), 'rerank': int(rerank), 'train_s': train_s,
            'compression_vs_f64': round((int(dim) * 8) / max(1, int(m)), 2),
            'adc_recall': adc_recall,
            'adc_ms_mean': round(adc_ms / max(1, len(qs)), 3),
            'rerank_recall': rr_recall,
            'rerank_ms_mean': round(rr_ms / max(1, len(qs)), 3),
            'target_rerank_recall_ge_0_9': rr_recall >= 0.9}
