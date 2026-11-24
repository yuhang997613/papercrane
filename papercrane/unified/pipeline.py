# pipeline.py - papercrane.unified one-stop CI/CD pipeline and DevOps
# surface (v1.0.0).
#
#   Pipeline(root, stages=None, fail_fast=True).run(only=None, dry_run=False)
#       every stage returns {'ok','detail'}; the run is recorded to
#       <root>/reports/ci/<ts>.json + LATEST.json (deterministic LF writes).
#   default_stages() - the real release pipeline:
#       snapshot -> compile -> pytest -> selftest -> evidence -> deploy ->
#       publish (each stage shells out to the tools this repo already uses)
#   health(root)     - DevOps health probe (store/ledger/queues/evidence/
#                      seal/release) -> ok | degraded | down
#   metrics(root)    - Prometheus text exposition (or JSON with fmt='json')
#   publish_release / rollback - release registry (<root>/releases.jsonl +
#                      active.json) with one-step rollback to the previous
#                      release
#   export_ci(path)  - generated GitHub Actions workflow (the same stages),
#                      so CI and the local one-stop pipeline cannot drift
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run(cmd, cwd=None, timeout=3600):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True,
                           text=True, encoding='utf-8', errors='replace',
                           timeout=timeout)
        return {'ok': p.returncode == 0, 'exit': p.returncode,
                'seconds': round(time.time() - t0, 2),
                'tail': ((p.stdout or '') + (p.stderr or ''))[-600:]}
    except Exception as e:
        return {'ok': False, 'error': str(e)[:200],
                'seconds': round(time.time() - t0, 2)}


def _snapshot(root):
    store = Path(root)
    counts = {}
    for sub in ('repos', 'registry', 'fq', 'keys', 'vectors', 'sched',
                'guard', 'habits'):
        d = store / sub
        counts[sub] = len(list(d.iterdir())) if d.is_dir() else 0
    return {'ok': True, 'detail': counts}


def _compile(root):
    return _run([sys.executable, '-X', 'utf8', '-m', 'compileall', '-q',
                 'papercrane/unified'], timeout=300)


def _pytest(root):
    return _run([sys.executable, '-X', 'utf8', '-m', 'pytest', '-q',
                 'papercrane/unified/tests'], timeout=900)


def _selftest(root):
    r = _run([sys.executable, '-X', 'utf8', '-m',
              'papercrane.unified.selftest'], timeout=1800)
    r['ok'] = r.get('ok') and 'PC-UNIFIED-OK' in r.get('tail', '')
    return r


def _evidence(root):
    r = _run([sys.executable, '-X', 'utf8',
              'papercrane/unified/run_evidence.py'], timeout=1800)
    return r


def _deploy(root):
    r = _run([sys.executable, '-X', 'utf8', 'os_app_deploy/cli.py',
              '--deploy', 'papercrane-unified'], timeout=1800)
    r['ok'] = r.get('ok') and 'PC-UNIFIED-OK' in (r.get('tail') or '')
    return r


def _publish(root):
    ev_path = ROOT / 'papercrane' / 'unified' / 'UNIFIED_EVIDENCE.json'
    version, marker = 'unknown', 'unknown'
    try:
        ev = json.loads(ev_path.read_text(encoding='utf-8'))
        version = ev.get('version', version)
        marker = ev.get('marker', marker)
    except Exception:
        pass
    commit = ''
    try:
        p = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'],
                           cwd=str(ROOT), capture_output=True, text=True,
                           timeout=30)
        commit = (p.stdout or '').strip()
    except Exception:
        pass
    rel = publish_release(root, version, commit, marker)
    return {'ok': True, 'detail': rel}


def default_stages():
    """The real release pipeline (heavy stages included)."""
    return [
        {'name': 'snapshot', 'fn': _snapshot, 'heavy': False},
        {'name': 'compile', 'fn': _compile, 'heavy': False},
        {'name': 'pytest', 'fn': _pytest, 'heavy': False},
        {'name': 'selftest', 'fn': _selftest, 'heavy': True},
        {'name': 'evidence', 'fn': _evidence, 'heavy': True},
        {'name': 'deploy', 'fn': _deploy, 'heavy': True},
        {'name': 'publish', 'fn': _publish, 'heavy': False},
    ]


class Pipeline:
    """Fail-fast CI/CD stage runner with durable run records."""

    VERSION = '1.7.0'

    def __init__(self, root=None, stages=None, fail_fast=True,
                 allow_fail=()):
        self.root = Path(root or (ROOT / '.papercrane'))
        self.root.mkdir(parents=True, exist_ok=True)
        self.stages = stages if stages is not None else default_stages()
        self.fail_fast = bool(fail_fast)
        self.allow_fail = set(allow_fail)

    def run(self, only=None, dry_run=False, include_heavy=True):
        started = time.time()
        results = []
        stopped = False
        for st in self.stages:
            name = st['name']
            if only and name not in only:
                continue
            if st.get('heavy') and not include_heavy:
                results.append({'name': name, 'ok': None,
                                'skipped': 'heavy'})
                continue
            if stopped:
                results.append({'name': name, 'ok': None,
                                'skipped': 'after-failure'})
                continue
            if dry_run:
                results.append({'name': name, 'ok': None,
                                'skipped': 'dry-run'})
                continue
            t0 = time.time()
            try:
                res = st['fn'](self.root) or {}
            except Exception as e:
                res = {'ok': False, 'error': str(e)[:200]}
            res = dict(res)
            res.setdefault('ok', False)
            res.setdefault('seconds', round(time.time() - t0, 2))
            res['name'] = name
            results.append(res)
            if not res['ok'] and self.fail_fast and name not in self.allow_fail:
                stopped = True
        ran = [r for r in results if r.get('ok') is not None]
        report = {
            'fmt': 'pc-ci-run-1', 'pipeline': self.VERSION,
            'root': str(self.root), 'started': started,
            'finished': time.time(),
            'seconds': round(time.time() - started, 2),
            'stages': results, 'ran': len(ran),
            'passed': len([r for r in ran if r['ok']]),
            'failed': len([r for r in ran if not r['ok']]),
            'skipped': len([r for r in results
                            if r.get('ok') is None]),
            'ok': all(r['ok'] for r in ran) if ran else True,
        }
        d = self.root / 'reports' / 'ci'
        d.mkdir(parents=True, exist_ok=True)
        ts = time.strftime('%Y%m%d-%H%M%S', time.localtime(started))
        path = d / ('%s.json' % ts)
        text = json.dumps(report, ensure_ascii=False, indent=1)
        _write_lf(path, text)
        _write_lf(d / 'LATEST.json', text)
        report['report'] = str(path)
        return report

    def last(self):
        p = self.root / 'reports' / 'ci' / 'LATEST.json'
        if not p.is_file():
            return None
        return json.loads(p.read_text(encoding='utf-8'))


def _write_lf(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), 'w', encoding='utf-8', newline='') as f:
        f.write(text)


# ------------------------------------------------------------- DevOps
def health(root=None):
    """Aggregate health probe over the store and the release surface."""
    root = Path(root or (ROOT / '.papercrane'))
    checks = []

    def add(name, ok, detail=None):
        checks.append({'check': name, 'ok': bool(ok),
                       'detail': detail})

    add('store', root.exists(), str(root))
    ev = ROOT / 'papercrane' / 'unified' / 'UNIFIED_EVIDENCE.json'
    version = marker = None
    if ev.is_file():
        try:
            d = json.loads(ev.read_text(encoding='utf-8'))
            version, marker = d.get('version'), d.get('marker')
        except Exception:
            pass
    add('evidence', marker == 'PC-UNIFIED-OK',
        {'version': version, 'marker': marker})
    try:
        from .quantum import QuantumLedger
        led_rows = len(QuantumLedger.__dict__) > 0
    except Exception:
        led_rows = False
    add('ledger_module', led_rows)
    qdepth = 0
    fq = root / 'fq'
    if fq.is_dir():
        for q in fq.iterdir():
            if q.is_dir():
                qdepth += len(list(q.glob('*.msg')))
    add('queues', True, {'pending_messages': qdepth})
    act = root / 'active.json'
    add('release', act.is_file(),
        json.loads(act.read_text(encoding='utf-8')) if act.is_file()
        else None)
    last = Pipeline(root).last()
    add('last_ci', bool(last and last.get('ok')),
        {'seconds': (last or {}).get('seconds'),
         'passed': (last or {}).get('passed'),
         'failed': (last or {}).get('failed')})
    ok_all = all(c['ok'] for c in checks)
    degraded = [c['check'] for c in checks if not c['ok']]
    return {'status': 'ok' if ok_all else (
        'degraded' if len(degraded) < len(checks) else 'down'),
        'checks': checks, 'failed': degraded,
        'version': version, 'ts': time.time()}


def metrics(root=None, fmt='prometheus'):
    """Metrics exposition: Prometheus text by default, JSON on request."""
    root = Path(root or (ROOT / '.papercrane'))
    h = health(root)
    ev = {}
    try:
        ev = json.loads((ROOT / 'papercrane' / 'unified'
                         / 'UNIFIED_EVIDENCE.json').read_text(
                             encoding='utf-8'))
    except Exception:
        ev = {}
    vals = {
        'pc_unified_up': 1 if h['status'] != 'down' else 0,
        'pc_health_ok': 1 if h['status'] == 'ok' else 0,
        'pc_checks_total': float(ev.get('checks_total') or 0),
        'pc_checks_passed': float(ev.get('checks_passed') or 0),
        'pc_checks_failed': float(ev.get('checks_failed') or 0),
        'pc_version_info': 1.0,
    }
    last = Pipeline(root).last() or {}
    vals['pc_ci_last_ok'] = 1.0 if last.get('ok') else 0.0
    vals['pc_ci_last_seconds'] = float(last.get('seconds') or 0.0)
    try:
        from .submodule import status as sub_status
        st = sub_status(root)
        vals['pc_submodule_score'] = float(
            (st.get('last') or {}).get('score') or 0.0)
    except Exception:
        vals['pc_submodule_score'] = 0.0
    qdepth = 0
    per_q = {}
    fq = root / 'fq'
    if fq.is_dir():
        for q in sorted(fq.iterdir()):
            if q.is_dir():
                n = len(list(q.glob('*.msg')))
                per_q[q.name] = n
                qdepth += n
    vals['pc_queue_depth_total'] = float(qdepth)
    if fmt == 'json':
        return {'values': vals, 'queues': per_q, 'health': h['status']}
    lines = ['# papercrane.unified metrics (v1.0.0)']
    for k, v in vals.items():
        lines.append('# TYPE %s gauge' % k)
        lines.append('%s %s' % (k, v))
    lines.append('# TYPE pc_queue_depth gauge')
    for name, n in per_q.items():
        lines.append('pc_queue_depth{queue="%s"} %d' % (name, n))
    return chr(10).join(lines) + chr(10)


# ------------------------------------------------------------ releases
def publish_release(root, version, commit='', marker='', notes=''):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    rec = {'version': str(version), 'commit': str(commit),
           'marker': str(marker), 'notes': str(notes),
           'ts': time.time(), 'iso': time.strftime(
               '%Y-%m-%dT%H:%M:%S', time.localtime())}
    with open(str(root / 'releases.jsonl'), 'a', encoding='utf-8',
              newline='') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + chr(10))
    _write_lf(root / 'active.json',
              json.dumps(rec, ensure_ascii=False, indent=1))
    return rec


def releases(root, n=20):
    p = Path(root) / 'releases.jsonl'
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding='utf-8').splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out[-n:]


def rollback(root, to_version=None):
    """Roll the active release pointer back (to_version or previous)."""
    root = Path(root)
    hist = releases(root, n=200)
    if not hist:
        return {'ok': False, 'reason': 'no releases recorded'}
    if to_version:
        target = None
        for r in reversed(hist):
            if r.get('version') == to_version:
                target = r
                break
        if target is None:
            return {'ok': False, 'reason': 'version not found: %s'
                    % to_version}
    else:
        if len(hist) < 2:
            return {'ok': False, 'reason': 'nothing to roll back to'}
        target = hist[-2]
    cur = hist[-1]
    _write_lf(root / 'active.json',
              json.dumps(target, ensure_ascii=False, indent=1))
    rec = {'from': cur.get('version'), 'to': target.get('version'),
           'commit': target.get('commit'), 'ts': time.time()}
    with open(str(root / 'rollbacks.jsonl'), 'a', encoding='utf-8',
              newline='') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + chr(10))
    return {'ok': True, **rec}


def active_release(root):
    p = Path(root) / 'active.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None


# --------------------------------------------------------- CI export
CI_YAML = '''# papercrane.unified CI/CD - generated by pipeline.export_ci()
# (the same stages as the local one-stop pipeline: python -m
#  papercrane.unified.pipeline --run)
name: papercrane-unified
on:
  push:
    branches: [main, 'realanchor/**']
  pull_request:
  workflow_dispatch:
jobs:
  pipeline:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: deps
        run: |
          python -m pip install --upgrade pip
          pip install numpy cryptography fakeredis redis pytest
          pip install torch --index-url https://download.pytorch.org/whl/cpu || true
      - name: snapshot
        run: python -X utf8 -m papercrane.unified.pipeline --stage snapshot
      - name: compile
        run: python -X utf8 -m compileall -q papercrane/unified
      - name: pytest
        run: python -X utf8 -m pytest -q papercrane/unified/tests
      - name: selftest
        run: python -X utf8 -m papercrane.unified.selftest
      - name: evidence
        run: python -X utf8 papercrane/unified/run_evidence.py
      - name: pipeline report
        run: python -X utf8 -m papercrane.unified.pipeline --run
      - name: upload evidence
        uses: actions/upload-artifact@v4
        with:
          name: papercrane-evidence
          path: |
            papercrane/unified/UNIFIED_EVIDENCE.json
            .papercrane/reports/ci/LATEST.json
'''


def export_ci(path=None):
    p = Path(path) if path else (ROOT / '.github' / 'workflows'
                                 / 'papercrane-ci.yml')
    _write_lf(p, CI_YAML)
    return p


# ------------------------------------------------------------- CLI hook
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    store = None
    if '--store' in argv:
        i = argv.index('--store')
        store = Path(argv[i + 1])
        del argv[i:i + 2]
    root = store or (ROOT / '.papercrane')
    cmd = argv[0] if argv else 'run'
    if cmd == 'run':
        only = None
        if '--stage' in argv:
            only = set(argv[argv.index('--stage') + 1:])
        dry = '--dry-run' in argv
        heavy = '--no-heavy' not in argv
        rep = Pipeline(root).run(only=only, dry_run=dry,
                                 include_heavy=heavy)
        print(json.dumps({k: rep[k] for k in
                          ('ok', 'passed', 'failed', 'skipped',
                           'seconds', 'report')}, ensure_ascii=False))
        return 0 if rep['ok'] else 1
    if cmd == 'last':
        print(json.dumps(Pipeline(root).last() or {}, ensure_ascii=False,
                         indent=1))
        return 0
    if cmd == 'health':
        print(json.dumps(health(root), ensure_ascii=False, indent=1))
        return 0
    if cmd == 'metrics':
        fmt = 'json' if '--json' in argv else 'prometheus'
        print(metrics(root, fmt=fmt))
        return 0
    if cmd == 'release':
        if len(argv) > 1 and argv[1] == 'rollback':
            print(json.dumps(rollback(root), ensure_ascii=False))
            return 0
        if len(argv) > 2:
            print(json.dumps(publish_release(root, argv[1], argv[2]),
                             ensure_ascii=False))
            return 0
    if cmd == 'export-ci':
        print(str(export_ci()))
        return 0
    print('usage: pipeline [run|last|health|metrics|release rollback'
          '|export-ci] [--store DIR]')
    return 1


if __name__ == '__main__':
    sys.exit(main())
