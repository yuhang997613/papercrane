# Multi-process tests: real OS processes against one shared store.
#
# Threads are not enough to prove this. Everything here spawns actual
# subprocesses, because the defects being guarded against (concurrent index
# rebuilds, concurrent repo commits) only appear across processes:
# measured 2026-09-25, 4 processes -> index 3/4 ok, snapshot 1/4 ok, both
# failing with PermissionError on shared files.
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pytest

from papercrane.unified.agentmem import AgentMemory

WORKER = str(Path(__file__).with_name('mp_worker.py'))
NW = 4
N = 40


def _spawn(store, port, mode, n=N, iters=1, nolock=False, workers=NW):
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    if nolock:
        env['PC_MP_NOLOCK'] = '1'
    procs = []
    for w in range(workers):
        procs.append(subprocess.Popen(
            [sys.executable, '-X', 'utf8', WORKER, str(store), str(port),
             str(w), str(n), mode, str(iters)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            env=env, cwd=str(ROOT)))
    out = []
    for p in procs:
        o, _ = p.communicate(timeout=300)
        got = False
        for line in o.splitlines():
            if line.startswith('RESULT '):
                out.append(json.loads(line[7:]))
                got = True
        if not got:
            out.append({'wid': '?', 'ok': False, 'error': (o or '')[-160:],
                        'commits': 0})
    return out


@pytest.fixture
def store(tmp_path):
    mem = AgentMemory(tmp_path / 'store')
    mem.start()
    try:
        yield mem
    finally:
        mem.stop()


def test_mp_hot_writes_lose_nothing(store, tmp_path):
    """Several processes writing memories concurrently: the hot layer is safe."""
    res = _spawn(tmp_path / 'store', store.port, 'write')
    assert all(r['ok'] for r in res), [r.get('error') for r in res]
    assert len(store.keys()) == NW * N, 'hot layer lost writes across processes'


def test_mp_concurrent_rebuilds_are_serialised(store, tmp_path):
    """Concurrent index() rebuilds must all succeed and leave a whole index."""
    res = _spawn(tmp_path / 'store', store.port, 'index', iters=2)
    assert all(r['ok'] for r in res), [r.get('error') for r in res]
    store.index(force=True)
    cold = store._cold_counts()
    assert cold['vectors'] == NW * N, 'index incomplete after concurrent builds'
    assert cold['live'] == cold['vectors']


def test_mp_concurrent_snapshots_all_commit(store, tmp_path):
    """Concurrent snapshot() (repo commits) must not corrupt or drop commits."""
    res = _spawn(tmp_path / 'store', store.port, 'snapshot', iters=3)
    assert all(r['ok'] for r in res), [r.get('error') for r in res]
    assert sum(r['commits'] for r in res) == NW * 3, 'commits were dropped'
    log = store._r().log()
    assert len(log) >= NW * 3, 'repo log lost entries: %d' % len(log)


def test_mp_index_refreshes_in_a_peer_process(tmp_path):
    """A process holding an old index must see a peer's rebuild, not stale data.

    Without the mtime check this returns the index as of the first build.
    """
    here = AgentMemory(tmp_path / 'store')
    peer = AgentMemory(tmp_path / 'store')
    here.start()
    try:
        rng = np.random.default_rng(0)
        for i in range(20):
            here.remember('a0', 'k%d' % i, 't%d' % i,
                          vec=rng.normal(size=64).astype('float32'))
        here.index(force=True)
        peer.attach('127.0.0.1', here.port)
        first = peer._load_ix()
        assert len(first.vectors) == 20

        for i in range(20, 40):
            here.remember('a0', 'k%d' % i, 't%d' % i,
                          vec=rng.normal(size=64).astype('float32'))
        here.index(force=True)

        refreshed = peer._load_ix()
        assert len(refreshed.vectors) == 40, (
            'peer kept a stale index: %d vectors' % len(refreshed.vectors))
        peer.stop()
    finally:
        here.stop()


def test_store_lock_is_actually_required(store, tmp_path):
    """REVERSE CONTROL: with the lock disabled, concurrency must break.

    If this ever passes, either the lock stopped mattering or the race stopped
    reproducing - either way the guard above has become untested.
    """
    res = _spawn(tmp_path / 'store', store.port, 'snapshot', iters=3,
                 nolock=True, workers=6)
    failed = [r for r in res if not r['ok']]
    expected = NW * 3
    got = sum(r['commits'] for r in res)
    print('\n  no-lock control: %d/%d workers failed, commits %d/%d'
          % (len(failed), len(res), got, 6 * 3))
    assert failed or got < 6 * 3, (
        'control failed to reproduce the race - the lock test proves nothing')
