# ci.py - papercrane.unified CI/CD hardening & observability (v1.3.0).
#
#   perf_gate(baseline, current, tolerance) - benchmark regression gate
#   save_baseline(path, bench)              - record the reference numbers
#   sign_artifact(path, key)                - SHA256 + HMAC provenance
#   coverage_gate(min_pct, xml)             - coverage threshold from
#                                             coverage.xml (pytest-cov)
#   grafana_dashboard() / alert_rules()     - dashboard + alerting JSON
#   export_observability(dir)               - write both artefacts
from __future__ import annotations

import hashlib
import hmac
import json
import time
import xml.etree.ElementTree as ET
from pathlib import Path

METRICS = (('build_per_s', 'higher'), ('query_ms_p95', 'lower'),
           ('query_ms_p50', 'lower'), ('recall_at_k', 'higher'))


def save_baseline(path, bench, note=''):
    rec = {'fmt': 'pc-perf-baseline-1', 'ts': time.time(), 'note': note,
           'metrics': {k: bench.get(k) for k, _d in METRICS}}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(str(p), 'w', encoding='utf-8', newline='') as f:
        f.write(json.dumps(rec, ensure_ascii=False, indent=1))
    return rec


def perf_gate(baseline, current, tolerance=0.25):
    """Fail the pipeline when a metric regresses beyond tolerance."""
    base = (json.loads(Path(baseline).read_text(encoding='utf-8'))
            if isinstance(baseline, (str, Path)) else dict(baseline or {}))
    bm = base.get('metrics') or {}
    regressions = []
    for key, direction in METRICS:
        b = bm.get(key)
        c = (current or {}).get(key)
        if b in (None, 0) or c is None:
            continue
        if direction == 'higher':
            drop = (b - c) / abs(b)
            bad = drop > tolerance
            info = {'metric': key, 'baseline': b, 'current': c,
                    'change_pct': round(-100.0 * drop, 2)}
        else:
            rise = (c - b) / abs(b)
            bad = rise > tolerance
            info = {'metric': key, 'baseline': b, 'current': c,
                    'change_pct': round(100.0 * rise, 2)}
        if bad:
            regressions.append(info)
    return {'ok': not regressions, 'tolerance': tolerance,
            'regressions': regressions, 'baseline': base.get('ts'),
            'checked': [k for k, _ in METRICS if bm.get(k) is not None]}


def sign_artifact(path, key=None, out=None):
    """SHA256 (always) + HMAC (when a key is given) provenance record."""
    p = Path(path)
    data = p.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    rec = {'fmt': 'pc-artifact-signature-1', 'artifact': p.name,
           'path': str(p), 'bytes': len(data), 'sha256': sha,
           'ts': time.time()}
    if key:
        kb = key if isinstance(key, bytes) else str(key).encode()
        rec['alg'] = 'HMAC-SHA256'
        rec['hmac'] = hmac.new(kb, data, hashlib.sha256).hexdigest()
    sp = Path(out) if out else p.with_suffix(p.suffix + '.sig.json')
    with open(str(sp), 'w', encoding='utf-8', newline='') as f:
        f.write(json.dumps(rec, ensure_ascii=False, indent=1))
    rec['ok'] = True
    rec['signature_path'] = str(sp)
    return rec


def verify_artifact(path, key=None, sig=None):
    p = Path(path)
    sp = Path(sig) if sig else p.with_suffix(p.suffix + '.sig.json')
    if not sp.is_file():
        return {'ok': False, 'reason': 'no signature'}
    rec = json.loads(sp.read_text(encoding='utf-8'))
    data = p.read_bytes()
    ok_sha = hashlib.sha256(data).hexdigest() == rec.get('sha256')
    ok_hmac = True
    if rec.get('hmac'):
        kb = key if isinstance(key, bytes) else str(key or '').encode()
        ok_hmac = hmac.new(kb, data,
                           hashlib.sha256).hexdigest() == rec['hmac']
    return {'ok': bool(ok_sha and ok_hmac), 'sha256_ok': ok_sha,
            'hmac_ok': ok_hmac}


def coverage_gate(min_pct=60.0, xml=None):
    """Coverage threshold from a coverage.xml produced by pytest-cov."""
    p = Path(xml) if xml else Path('coverage.xml')
    if not p.is_file():
        return {'ok': False, 'reason': 'no coverage.xml', 'pct': None}
    try:
        root = ET.parse(str(p)).getroot()
        pct = float(root.get('line-rate') or 0.0) * 100.0
    except Exception as e:
        return {'ok': False, 'reason': str(e)[:80], 'pct': None}
    return {'ok': pct >= float(min_pct), 'pct': round(pct, 2),
            'min_pct': float(min_pct)}


def grafana_dashboard(title='papercrane.unified'):
    """Grafana dashboard JSON over the Prometheus metrics we expose."""
    def panel(pid, name, expr, x, y, unit='short'):
        return {'id': pid, 'title': name, 'type': 'timeseries',
                'gridPos': {'h': 8, 'w': 8, 'x': x, 'y': y},
                'fieldConfig': {'defaults': {'unit': unit}},
                'targets': [{'expr': expr, 'legendFormat': name,
                             'refId': 'A'}]}
    panels = [
        panel(1, 'selftest checks', 'pc_checks_total', 0, 0),
        panel(2, 'checks failed', 'pc_checks_failed', 8, 0),
        panel(3, 'health ok', 'pc_health_ok', 16, 0),
        panel(4, 'ci last seconds', 'pc_ci_last_seconds', 0, 8, 's'),
        panel(5, 'submodule score', 'pc_submodule_score', 8, 8),
        panel(6, 'queue depth', 'sum(pc_queue_depth)', 16, 8),
        panel(7, 'pool static saved W', 'pc_pool_static_saved_w', 0, 16),
        panel(8, 'pool order parameter', 'pc_pool_order_parameter', 8, 16),
        panel(9, 'pool hotspots', 'pc_pool_hotspots', 16, 16),
    ]
    return {'title': title, 'uid': 'papercrane-unified', 'version': 1,
            'timezone': 'browser', 'schemaVersion': 39, 'refresh': '30s',
            'panels': panels,
            'templating': {'list': []},
            'annotations': {'list': []}}


def alert_rules(group='papercrane-unified'):
    """Prometheus alerting rules for the same metrics."""
    return {'groups': [{
        'name': group, 'interval': '30s',
        'rules': [
            {'alert': 'PapercraneChecksFailing',
             'expr': 'pc_checks_failed > 0', 'for': '5m',
             'labels': {'severity': 'critical'},
             'annotations': {'summary': 'unified selftest has failures'}},
            {'alert': 'PapercraneHealthDown',
             'expr': 'pc_unified_up == 0', 'for': '2m',
             'labels': {'severity': 'critical'},
             'annotations': {'summary': 'unified health probe is down'}},
            {'alert': 'PapercraneDegraded',
             'expr': 'pc_health_ok == 0', 'for': '10m',
             'labels': {'severity': 'warning'},
             'annotations': {'summary': 'health degraded (see /devops '
                                        'health)'}},
            {'alert': 'PapercraneQueueBacklog',
             'expr': 'sum(pc_queue_depth) > 1000', 'for': '10m',
             'labels': {'severity': 'warning'},
             'annotations': {'summary': 'queue backlog above 1000'}},
            {'alert': 'PapercranePoolHotspot',
             'expr': 'pc_pool_hotspots > 0', 'for': '15m',
             'labels': {'severity': 'warning'},
             'annotations': {'summary': 'compute pool has sustained '
                                        'hotspots'}},
            {'alert': 'PapercraneCiFailing',
             'expr': 'pc_ci_last_ok == 0', 'for': '5m',
             'labels': {'severity': 'warning'},
             'annotations': {'summary': 'last CI pipeline run failed'}},
        ]}]}


def export_observability(target=None):
    """Write dashboard.json + alerts.yaml (+ return the objects)."""
    d = Path(target) if target else Path('observability')
    d.mkdir(parents=True, exist_ok=True)
    dash = grafana_dashboard()
    alerts = alert_rules()
    (d / 'grafana-dashboard.json').write_text(
        json.dumps(dash, ensure_ascii=False, indent=1), encoding='utf-8')
    yaml_lines = ['# generated by papercrane.unified ci.alert_rules',
                  'groups:']
    for g in alerts['groups']:
        yaml_lines += ['  - name: %s' % g['name'],
                       '    interval: %s' % g['interval'], '    rules:']
        for r in g['rules']:
            yaml_lines += ['      - alert: %s' % r['alert'],
                           '        expr: %s' % r['expr'],
                           '        for: %s' % r['for'],
                           '        labels:',
                           '          severity: %s'
                           % r['labels']['severity'],
                           '        annotations:',
                           '          summary: %s'
                           % r['annotations']['summary']]
    (d / 'alerts.yaml').write_text(chr(10).join(yaml_lines) + chr(10),
                                   encoding='utf-8')
    return {'dashboard': str(d / 'grafana-dashboard.json'),
            'alerts': str(d / 'alerts.yaml'),
            'panels': len(dash['panels']),
            'rules': sum(len(g['rules']) for g in alerts['groups'])}



# ---------------------------------------------- GitHub Actions matrix
GH = chr(36)   # '$' - kept out of source literals so generators are safe
CI_MATRIX_YAML = '''# papercrane.unified CI - multi-OS / multi-Python matrix (generated)
name: papercrane-unified-matrix
on:
  push:
    branches: [main, 'realanchor/**']
  pull_request:
  workflow_dispatch:
jobs:
  matrix-pipeline:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest, macos-latest]
        python: ['3.10', '3.11', '3.12']
    runs-on: @GH@{{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: @GH@{{ matrix.python }}
      - name: deps
        run: |
          python -m pip install --upgrade pip
          pip install numpy cryptography fakeredis redis pytest numba numexpr
          pip install torch --index-url https://download.pytorch.org/whl/cpu || true
      - name: compile
        run: python -X utf8 -m compileall -q papercrane/unified
      - name: pytest
        run: python -X utf8 -m pytest -q papercrane/unified/tests
      - name: selftest
        run: python -X utf8 -m papercrane.unified.selftest
      - name: evidence
        run: python -X utf8 papercrane/unified/run_evidence.py
      - name: perf gate
        run: python -X utf8 -m papercrane.unified.cli devops perf-gate
      - name: upload evidence
        uses: actions/upload-artifact@v4
        with:
          name: evidence-@GH@{{ matrix.os }}-@GH@{{ matrix.python }}
          path: |
            papercrane/unified/UNIFIED_EVIDENCE.json
            .papercrane/reports/ci/LATEST.json
'''


def export_ci_matrix(path=None):
    """Generated multi-OS / multi-Python GitHub Actions workflow."""
    p = Path(path) if path else (Path(__file__).resolve().parents[2]
                                 / '.github' / 'workflows'
                                 / 'papercrane-matrix.yml')
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(str(p), 'w', encoding='utf-8', newline='') as f:
        f.write(CI_MATRIX_YAML.replace('@GH@', GH))
    return p


# ------------------------------------------- stdlib coverage gate
def coverage_stdlib(paths, run_fn, min_pct=55.0):
    """Line coverage of paths while running run_fn() using the stdlib
    trace module (pytest-cov is not installed in this environment)."""
    import ast
    import sys
    import trace
    if isinstance(paths, (str, Path)):
        paths = [paths]
    target = [str(Path(p).resolve()) for p in paths]
    tracer = trace.Trace(count=1, trace=0, ignoredirs=[sys.prefix])
    try:
        tracer.runfunc(run_fn)
        res = tracer.results()
    except Exception as e:
        return {'ok': False, 'reason': str(e)[:120], 'pct': None}
    executed = {}
    for (fn, _ln), n in (res.counts or {}).items():
        p = str(Path(fn).resolve())
        if any(p.startswith(t) for t in target) and n:
            executed.setdefault(p, set()).add(_ln)
    total_lines = hit_lines = 0
    for t in target:
        p = Path(t)
        files = [p] if p.is_file() else sorted(p.rglob('*.py'))
        for f in files:
            try:
                tree = ast.parse(f.read_text(encoding='utf-8'))
            except Exception:
                continue
            lines = {n.lineno for n in ast.walk(tree)
                     if isinstance(n, ast.stmt) and n.lineno > 1}
            total_lines += len(lines)
            hit_lines += len(lines & executed.get(str(f.resolve()), set()))
    pct = round(100.0 * hit_lines / total_lines, 2) if total_lines else 0.0
    return {'ok': pct >= float(min_pct), 'pct': pct, 'min_pct': float(min_pct),
            'files': len(target), 'lines': total_lines, 'hit': hit_lines,
            'engine': 'stdlib-trace'}


# ------------------------------------------------------- tracing spans
class Tracer:
    """Minimal span tracer: spans to JSONL (and the ledger when attached)."""

    def __init__(self, path=None, manager=None):
        self.path = Path(path or 'traces.jsonl')
        self.mgr = manager
        self.spans = []

    def span(self, name, **attrs):
        tracer = self
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            t0 = time.time()
            rec = {'span': str(name), 'ts': t0, 'attrs': dict(attrs)}
            try:
                yield rec
            except Exception as e:
                rec['error'] = '%s: %s' % (type(e).__name__, str(e)[:120])
                raise
            finally:
                rec['ms'] = round((time.time() - t0) * 1000, 3)
                tracer.spans.append(rec)
                try:
                    tracer.path.parent.mkdir(parents=True, exist_ok=True)
                    with open(str(tracer.path), 'a', encoding='utf-8',
                              newline='') as f:
                        f.write(json.dumps(rec, ensure_ascii=False)
                                + chr(10))
                except Exception:
                    pass
                if tracer.mgr is not None:
                    try:
                        tracer.mgr.ledger().append(
                            'trace', str(name), 'span', status='OK',
                            changed=False,
                            extra={'ms': rec['ms'], **dict(attrs)})
                    except Exception:
                        pass
        return _ctx()

    def slowest(self, n=5):
        return sorted(self.spans, key=lambda r: -r.get('ms', 0))[:n]


# ------------------------------------------------ extended metrics
def collect_metrics(manager=None, root=None):
    """Merge pipeline + redis + vector + guard metrics into one dict."""
    out = {}
    try:
        from .pipeline import metrics as pmetrics
        m = pmetrics(root, fmt='json')
        out.update(m.get('values') or {})
        out['pc_queue_depth_total'] = float(
            sum((m.get('queues') or {}).values()))
    except Exception:
        pass
    if manager is not None:
        try:
            g = manager.redis().globals()
            out['pc_redis_keys'] = float(g.get('keys') or 0)
            out['pc_redis_queues'] = float(len(g.get('queues') or []))
        except Exception:
            pass
        try:
            vs = manager.vectors().stats()
            out['pc_vector_collections'] = float(vs.get('collections') or 0)
            out['pc_vector_vectors'] = float(vs.get('vectors') or 0)
        except Exception:
            pass
        try:
            bindings = manager.guard().status() or {}
            out['pc_guard_bindings'] = float(len(bindings))
            out['pc_guard_alerts'] = float(sum(
                (b.get('counters') or {}).get('alerts', 0)
                for b in bindings.values()))
        except Exception:
            pass
        try:
            out['pc_ledger_rows_sampled'] = float(
                len(manager.ledger().read(200)))
        except Exception:
            pass
    return out


def metrics_prometheus(values):
    lines = ['# papercrane.unified extended metrics (v1.3.0)']
    for k, v in sorted(values.items()):
        lines.append('# TYPE %s gauge' % k)
        lines.append('%s %s' % (k, v))
    return chr(10).join(lines) + chr(10)


# --------------------------------------------------- evidence chain
def append_evidence(root, record, chain='evidence-chain.jsonl'):
    """Hash-chain every evidence record (release provenance)."""
    from .govern import chain_hash
    p = Path(root) / chain
    prev = 'GENESIS'
    if p.is_file():
        try:
            lines = [x for x in p.read_text(encoding='utf-8').splitlines()
                     if x.strip()]
            if lines:
                prev = json.loads(lines[-1]).get('hash') or 'GENESIS'
        except Exception:
            prev = 'GENESIS'
    link = {'record': record, 'prev': prev,
            'hash': chain_hash(prev, record), 'ts': time.time()}
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(str(p), 'a', encoding='utf-8', newline='') as f:
        f.write(json.dumps(link, ensure_ascii=False) + chr(10))
    return link


def verify_evidence_chain(root, chain='evidence-chain.jsonl'):
    from .govern import verify_chain
    return verify_chain(Path(root) / chain)


def dynamic_coverage(run_fn, include=('papercrane',), exclude=('test_',),
                     min_pct=55.0, report_path=None, top_n=10):
    """DYNAMIC coverage gate: the executed file set is DISCOVERED from the
    trace at runtime (no pre-listed module list), each discovered file is
    parsed for statement lines, and per-file coverage plus the least
    covered / hottest modules are reported. Unlike the static variant this
    measures what the run actually touched, so a module nothing exercises
    is simply absent from the numerator while still counting in the
    denominator of the files it did touch."""
    import ast
    import sys
    import trace
    t0 = time.time()
    tracer = trace.Trace(count=1, trace=0, ignoredirs=[sys.prefix])
    try:
        tracer.runfunc(run_fn)
    except Exception as e:
        return {'ok': False, 'reason': str(e)[:150], 'pct': None,
                'engine': 'stdlib-trace-dynamic'}
    seconds = round(time.time() - t0, 2)
    counts = tracer.results().counts or {}
    discovered = {}
    for (fn, ln), n in counts.items():
        p = str(Path(fn).resolve())
        # normalise separators: patterns are written with '/' but Windows
        # paths come back with backslashes
        norm = p.replace(chr(92), '/')
        pats = tuple(str(k).replace(chr(92), '/') for k in include or ())
        excls = tuple(str(k).replace(chr(92), '/') for k in exclude or ())
        if pats and not any(k in norm for k in pats):
            continue
        if excls and any(k in norm for k in excls):
            continue
        if n:
            discovered.setdefault(p, {})[ln] = n
    rows = []
    tot = hit = 0
    for p, execs in discovered.items():
        try:
            tree = ast.parse(Path(p).read_text(encoding='utf-8'))
        except Exception:
            continue
        stmt = {n.lineno for n in ast.walk(tree)
                if isinstance(n, ast.stmt) and n.lineno > 1}
        covered = len(stmt & set(execs))
        tot += len(stmt)
        hit += covered
        rows.append({'file': p, 'covered': covered,
                     'statements': len(stmt),
                     'pct': round(100.0 * covered / max(1, len(stmt)), 1),
                     'exec_lines': sum(execs.values())})
    pct = round(100.0 * hit / max(1, tot), 2)
    rows.sort(key=lambda r: r['pct'])
    rep = {'engine': 'stdlib-trace-dynamic', 'pct': pct,
           'min_pct': float(min_pct), 'ok': pct >= float(min_pct),
           'files_discovered': len(rows), 'statements': tot, 'covered': hit,
           'seconds': seconds, 'least_covered': rows[:int(top_n)],
           'most_executed': sorted(rows, key=lambda r: -r['exec_lines']
                                   )[:int(top_n)]}
    if report_path:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        with open(str(rp), 'w', encoding='utf-8', newline='') as f:
            f.write(json.dumps(rep, ensure_ascii=False, indent=1))
        rep['report'] = str(rp)
    return rep


def _missing_module_imports(root=None, names=None):
    """Static guard: report '<module>.<attr>' usages whose module is never
    imported in that file (the class of bug that silently disabled ACL
    persistence: json was used but never imported, and the failure was
    swallowed by a bare except)."""
    import ast
    from pathlib import Path as _P
    base = _P(root) if root else _P(__file__).resolve().parent
    suspect = names or (
        'json', 'time', 'os', 're', 'math', 'hmac', 'hashlib', 'base64',
        'secrets', 'threading', 'socketserver', 'fnmatch', 'shutil',
        'random', 'subprocess', 'inspect', 'trace', 'ast', 'uuid',
        'urllib', 'zoneinfo', 'datetime', 'xml', 'socket', 'np', 'numpy',
        'Path', 'deque', 'ET')
    out = []
    for f in sorted(base.glob('*.py')):
        try:
            tree = ast.parse(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        bound = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    bound.add((a.asname or a.name).split('.')[0])
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    bound.add(a.asname or a.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value,
                                                              ast.Name):
                nm = node.value.id
                if nm in suspect and nm not in bound:
                    out.append({'file': f.name, 'module': nm,
                                'line': getattr(node, 'lineno', 0)})
    return out


def dynamic_import_scan(root=None):
    """Static scan for DYNAMIC import/exec constructs, which the
    module-attribute guard cannot see: __import__, importlib.import_module,
    eval/exec, and getattr with a computed attribute name."""
    import ast
    from pathlib import Path as _P
    base = _P(root) if root else _P(__file__).resolve().parent
    hits = []
    for f in sorted(base.glob('*.py')):
        try:
            tree = ast.parse(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = getattr(fn, 'id', None) or getattr(fn, 'attr', None)
                if name in ('eval', 'exec', '__import__'):
                    hits.append({'file': f.name, 'line': node.lineno,
                                 'kind': name})
                elif name == 'import_module':
                    hits.append({'file': f.name, 'line': node.lineno,
                                 'kind': 'importlib.import_module'})
                elif name == 'getattr' and len(node.args) > 1 and not isinstance(
                        node.args[1], ast.Constant):
                    hits.append({'file': f.name, 'line': node.lineno,
                                 'kind': 'getattr-computed'})
    return hits


def dynamic_import_guard(run_fn, allowed=(), extra=()):
    """Runtime guard: records every import performed during run_fn and
    reports modules outside the stdlib/allow-list, so a dynamic import
    cannot quietly pull in something unexpected."""
    import builtins
    import sys
    seen = []
    orig = builtins.__import__

    def spy(name, *a, **k):
        seen.append(str(name))
        return orig(name, *a, **k)

    builtins.__import__ = spy
    try:
        run_fn()
    finally:
        builtins.__import__ = orig
    stdlib = set(getattr(sys, 'stdlib_module_names', ()))
    allow = {str(x) for x in list(allowed) + list(extra)}
    roots = {n.split('.')[0] for n in seen}
    unexpected = sorted(r for r in roots
                        if r not in stdlib and r not in allow and
                        not r.startswith('_'))
    return {'imports': len(seen), 'modules': len(roots),
            'unexpected': unexpected, 'ok': not unexpected}
