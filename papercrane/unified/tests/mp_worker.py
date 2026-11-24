# Spawned helper for the multi-process tests (not a test itself).
#
# Usage: python mp_worker.py <root> <port> <wid> <n> <mode> [iterations]
#
# PC_MP_NOLOCK=1 disables the store lock so the tests can prove the lock is
# actually required (the reverse control).
import contextlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from papercrane.unified.agentmem import AgentMemory

root, port, wid, n, mode = sys.argv[1:6]
iters = int(sys.argv[6]) if len(sys.argv) > 6 else 1
n = int(n)
D = 64
rng = np.random.default_rng(1000 + int(wid))

if os.environ.get('PC_MP_NOLOCK') == '1':
    AgentMemory._lock = lambda self, timeout=120.0: contextlib.nullcontext()

mem = AgentMemory(root)
mem.attach('127.0.0.1', int(port))
out = {'wid': wid, 'ok': True, 'error': None, 'commits': 0}

try:
    for i in range(n):
        mem.remember('a%s' % wid, 'k%d' % i, 'mem %d from %s' % (i, wid),
                     vec=rng.normal(size=D).astype('float32'))
    for _ in range(iters):
        if mode in ('index', 'all'):
            rep = mem.index(force=True)
            out['index_items'] = rep.get('items')
        if mode in ('snapshot', 'all'):
            cid = mem.snapshot('snap from %s' % wid)
            if cid:
                out['commits'] += 1
except Exception as e:
    out['ok'] = False
    out['error'] = '%s: %s' % (type(e).__name__, str(e)[:140])

mem.stop()
print('RESULT ' + json.dumps(out))
