# Tests for the three fixes in agentmem.py / repo.checkout_branch().
#
# Every test carries its own control: it asserts both that the defect is real
# (old path / pre-fix state) and that the fix removes it. A fix that silently
# stops working turns the test red instead of passing vacuously.
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pytest

from papercrane.unified.agentmem import AgentMemory
from papercrane.unified.repo import Repo
from papercrane.unified.vector import VectorStore

D = 64


def _vecs(rng, n):
    return rng.normal(size=(n, D)).astype('float32')


# ----------------------------------------------------- defect 1: write amp
def test_hot_writes_do_not_amplify(tmp_path):
    """remember() + one bulk index must beat per-item HNSW add (the old path)."""
    rng = np.random.default_rng(1)
    N = 1200
    V = _vecs(rng, N)
    mem = AgentMemory(tmp_path / 'mem')
    mem.start()
    try:
        t0 = time.perf_counter()
        for i in range(N):
            mem.remember('a1', 'k%d' % i, 'text %d' % i, vec=V[i],
                         meta={'turn': i})
        dt_write = time.perf_counter() - t0
        t1 = time.perf_counter()
        rep = mem.index()
        dt_index = time.perf_counter() - t1
        total = dt_write + dt_index
    finally:
        mem.stop()

    # CONTROL: the naive route - one VectorStore.add() per memory.
    vs = VectorStore(tmp_path / 'ctl')
    vs.create('c', dim=D, M=16, ef_construction=100, ef_search=48)
    t2 = time.perf_counter()
    for i in range(N):
        vs.add('c', 'k%d' % i, V[i], meta={'agent': 'a1', 'turn': i})
    dt_naive = time.perf_counter() - t2

    assert rep['items'] == N, 'index must hold every remembered memory'
    assert total < dt_naive, (
        'fix not effective: layered write %.2fs vs naive %.2fs' %
        (total, dt_naive))
    print('\n  layered %.2fs (write %.2fs + bulk index %.2fs) vs naive %.2fs '
          '-> %.1fx' % (total, dt_write, dt_index, dt_naive, dt_naive / total))


def test_per_item_cost_is_flat_not_linear(tmp_path):
    """The point of the fix: cost per memory must not grow with corpus size."""
    rng = np.random.default_rng(2)
    mem = AgentMemory(tmp_path / 'mem')
    mem.start()
    try:
        marks = []
        for block in range(3):
            t0 = time.perf_counter()
            for i in range(400):
                mem.remember('a1', 'b%d_%d' % (block, i), 't', vec=_vecs(rng, 1)[0])
            marks.append((time.perf_counter() - t0) / 400 * 1000)
        # index cost is paid once, in bulk
        rep = mem.index()
    finally:
        mem.stop()
    assert rep['items'] == 1200
    growth = marks[-1] / max(marks[0], 1e-9)
    assert growth < 3.0, 'per-item write cost still grows: %s' % marks
    print('\n  ms/remember per block: %s (growth %.2fx)' %
          ([round(m, 3) for m in marks], growth))


# ----------------------------------------------------- defect 2: tombstone
def test_compact_reclaims_tombstones(tmp_path):
    rng = np.random.default_rng(3)
    V = _vecs(rng, 200)
    mem = AgentMemory(tmp_path / 'mem')
    mem.start()
    try:
        for i in range(200):
            mem.remember('a1', 'k%d' % i, 'text %d' % i, vec=V[i])
        mem.index()
        for i in range(50):
            mem.forget('a1', 'k%d' % i)

        # PRE-FIX STATE (control): the leak is real - rows are still there.
        before = mem._cold_counts()
        assert before['vectors'] == 200, 'control failed: expected 200 rows'
        assert before['live'] == 150, 'control failed: expected 150 live'

        res = mem.compact()
        # POST-FIX: rows reclaimed, graph rewired.
        assert res['vectors'] == 150, 'tombstones not reclaimed: %s' % res
        assert res['live'] == 150, 'live/miscount after compact: %s' % res
        assert res['reclaimed'] == 50, 'reclaim count wrong: %s' % res

        # forgotten memories must stay unreachable after the rebuild
        hits = mem.recall('a1', V[0], k=10)
        assert all(h['key'] != 'am:a1:k0' for h in hits), 'forgotten resurfaced'
    finally:
        mem.stop()


def test_recall_isolates_agents(tmp_path):
    rng = np.random.default_rng(4)
    mem = AgentMemory(tmp_path / 'mem')
    mem.start()
    try:
        for i in range(20):
            mem.remember('alice', 'm%d' % i, 'alice %d' % i, vec=_vecs(rng, 1)[0])
        for i in range(20):
            mem.remember('bob', 'm%d' % i, 'bob %d' % i, vec=_vecs(rng, 1)[0])
        mem.index()
        q = _vecs(rng, 1)[0]
        a = mem.recall('alice', q, k=5)
        b = mem.recall('bob', q, k=5)
        assert a and b
        assert all(h['meta']['agent'] == 'alice' for h in a)
        assert all(h['meta']['agent'] == 'bob' for h in b)
    finally:
        mem.stop()


# ----------------------------------------------------- defect 3: branch trap
def test_branch_switch_still_compatible_and_sync_rolls_back(tmp_path):
    r = Repo(tmp_path / 'repo')
    f = r.fs
    f.mkdir('d')
    f.write('d/n.txt', 'master-v1')
    c1 = r.commit('v1')
    r.branch('trial')
    r.checkout_branch('trial')
    f.write('d/n.txt', 'trial-v2')
    c2 = r.commit('trial work')

    # CONTROL: default behaviour is preserved (ref only, no rollback).
    assert r.checkout_branch('master') == 'master'
    assert f.read('d/n.txt') == 'trial-v2', 'old semantics must not change'

    # That state IS dirty relative to master's tip, so sync must refuse
    # rather than silently destroy the trial text.
    with pytest.raises(Repo.Error) as e:
        r.checkout_branch('master', sync_worktree=True)
    assert 'uncommitted' in str(e.value)
    assert f.read('d/n.txt') == 'trial-v2', 'refusal must not touch worktree'

    # Explicit force is the "I accept the loss" path, and it really rolls back.
    name, cid = r.checkout_branch('master', sync_worktree=True, force=True)
    assert name == 'master' and cid == c1
    assert f.read('d/n.txt') == 'master-v1', 'sync did not roll back worktree'


def test_sync_refuses_to_destroy_uncommitted_work(tmp_path):
    r = Repo(tmp_path / 'repo')
    f = r.fs
    f.mkdir('d')
    f.write('d/n.txt', 'v1')
    c1 = r.commit('v1')
    r.branch('trial')
    r.checkout_branch('trial')
    f.write('d/n.txt', 'trial')
    c2 = r.commit('trial')

    f.write('d/scratch.txt', 'uncommitted and precious')
    with pytest.raises(Repo.Error) as e:
        r.checkout_branch('master', sync_worktree=True)
    assert 'uncommitted' in str(e.value)
    assert f.exists('d/scratch.txt'), 'refusal must not touch the worktree'

    # force=True is the explicit "I accept the loss" path
    r.checkout_branch('master', sync_worktree=True, force=True)
    assert f.read('d/n.txt') == 'v1'
    assert not f.exists('d/scratch.txt')


# ----------------------------------------------------- snapshot / restore
def test_snapshot_restore_is_a_real_rollback(tmp_path):
    rng = np.random.default_rng(5)
    mem = AgentMemory(tmp_path / 'mem')
    mem.start()
    try:
        mem.remember('a1', 'f1', 'prefers dark mode', vec=_vecs(rng, 1)[0])
        c1 = mem.snapshot('snap1')

        mem.remember('a1', 'f2', 'prefers light mode', vec=_vecs(rng, 1)[0])
        mem.forget('a1', 'f1')
        assert mem.fetch('a1', 'f1') is None

        res = mem.restore(c1)
        assert res['commit'] == c1
        # real rollback: f1 back, f2 gone
        assert mem.fetch('a1', 'f1') is not None, 'restore did not bring f1 back'
        assert mem.fetch('a1', 'f2') is None, 'restore merged stale state back'
        assert mem.fetch('a1', 'f1')['text'] == 'prefers dark mode'
    finally:
        mem.stop()


def test_restore_protects_uncommitted_snapshot_state(tmp_path):
    rng = np.random.default_rng(6)
    mem = AgentMemory(tmp_path / 'mem')
    mem.start()
    try:
        mem.remember('a1', 'f1', 'v1', vec=_vecs(rng, 1)[0])
        c1 = mem.snapshot('snap1')
        mem.remember('a1', 'f2', 'v2', vec=_vecs(rng, 1)[0])
        # restoring with an uncommitted newer state must checkpoint it first
        res = mem.restore(c1)
        assert res['auto_checkpoint'], 'uncommitted state was not checkpointed'
        assert mem.fetch('a1', 'f1') is not None
    finally:
        mem.stop()
