# flakewatch.py - papercrane.unified self-check stability harness (v1.7.0)
# A selftest that fails one run in ten is worse than no gate at all, so the
# question "is the gate trustworthy" needs evidence rather than memory. This
# runs the suite N times, records every failing check with its run number, and
# appends the result to a log so a rare failure is captured when it happens
# instead of being argued about later.
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   'FLAKE_LOG.json')


def run_once(timeout=1800):
    r = subprocess.run([sys.executable, '-X', 'utf8', '-m',
                        'papercrane.unified.selftest'],
                       capture_output=True, text=True, timeout=timeout)
    fails = [l.split('[FAIL]', 1)[1].strip()
             for l in r.stdout.splitlines() if '[FAIL]' in l]
    m = re.search(r'checks: (\d+)/(\d+) OK', r.stdout)
    return {'passed': int(m.group(1)) if m else None,
            'total': int(m.group(2)) if m else None,
            'marker_ok': 'PC-UNIFIED-OK' in r.stdout, 'fails': fails}


def watch(runs=5, timeout=1800):
    entries = []
    for i in range(int(runs)):
        t0 = time.time()
        res = run_once(timeout=timeout)
        res['run'] = i + 1
        res['seconds'] = round(time.time() - t0, 1)
        entries.append(res)
        print('run %d: %s/%s marker=%s fails=%s (%.0fs)' %
              (res['run'], res['passed'], res['total'], res['marker_ok'],
               res['fails'] or 'none', res['seconds']))
    failing = {}
    for e in entries:
        for f in e['fails']:
            failing[f] = failing.get(f, 0) + 1
    out = {'runs': int(runs), 'unstable': bool(failing),
           'failing_checks': failing,
           'clean_runs': sum(1 for e in entries if not e['fails']),
           'entries': entries, 'ts': time.time()}
    hist = []
    if os.path.isfile(LOG):
        try:
            hist = json.load(open(LOG, encoding='utf-8'))
        except Exception:
            hist = []
    hist.append(out)
    with open(LOG, 'w', encoding='utf-8', newline='') as f:
        json.dump(hist, f, indent=1)
    print('unstable=%s failing=%s log=%s' % (out['unstable'],
                                             failing or 'none', LOG))
    return out


if __name__ == '__main__':
    watch(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
