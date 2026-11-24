# tui.py - papercrane.unified terminal dashboard (v1.3.0).
from __future__ import annotations

import json
import sys
from pathlib import Path


def _bar(pct, width=22):
    pct = max(0.0, min(100.0, float(pct or 0.0)))
    fill = int(round(width * pct / 100.0))
    return '[' + '#' * fill + '.' * (width - fill) + '] %5.1f%%' % pct


def render(manager=None, root=None, width=78):
    """Plain-text health dashboard (no curses, pipe friendly)."""
    from . import pipeline as P
    from . import ci as C
    root = Path(root) if root else (
        Path(manager.root) if manager is not None else Path('.papercrane'))
    lines = ['=' * width,
             ' papercrane.unified dashboard'.ljust(width - 1) + ' ',
             '=' * width]
    h = P.health(root)
    lines.append('health      : %-10s failed=%s' % (
        h.get('status'), ','.join(h.get('failed') or []) or 'none'))
    ev = {}
    try:
        ev = json.loads((Path(__file__).resolve().parents[2]
                         / 'papercrane' / 'unified'
                         / 'UNIFIED_EVIDENCE.json').read_text(
                             encoding='utf-8'))
    except Exception:
        pass
    if ev:
        lines.append('evidence    : v%s  %s/%s  %s' % (
            ev.get('version'), ev.get('checks_passed'),
            ev.get('checks_total'), ev.get('marker')))
        ck = ev.get('checks_total') or 1
        lines.append('checks      : ' + _bar(
            100.0 * (ev.get('checks_passed') or 0) / ck))
    last = P.Pipeline(root).last()
    if last:
        lines.append('last CI     : %s passed=%s failed=%s (%.1fs)' % (
            'OK' if last.get('ok') else 'FAIL', last.get('passed'),
            last.get('failed'), last.get('seconds') or 0.0))
    try:
        from .submodule import status as sstat
        st = sstat(root)
        if st.get('last'):
            lines.append('submodules  : %s/%s caps=%s score=%.1f' % (
                st['last'].get('passed'), st['modules'],
                st['last'].get('capabilities'), st['last'].get('score')))
    except Exception:
        pass
    if manager is not None:
        vals = C.collect_metrics(manager, root)
        for k in ('pc_redis_keys', 'pc_vector_vectors', 'pc_guard_bindings',
                  'pc_queue_depth_total'):
            if k in vals:
                lines.append('%-12s: %s' % (k[3:], int(vals[k])))
        try:
            pool = manager.pool().stats()
            a = pool['activation']
            lines.append('pool        : units=%d active=%d sleeping=%d '
                         'saved=%.2fW hotspots=%d' % (
                             pool['units'], a['active'], a['sleeping'],
                             a['static_saved_w'], pool['hotspots']))
        except Exception:
            pass
        try:
            g = manager.redis().globals()
            lines.append('redis       : kind=%s keys=%s queues=%s ns=%s' % (
                g.get('kind'), g.get('keys'), len(g.get('queues') or []),
                g.get('namespace')))
        except Exception:
            pass
        try:
            from .ha import Election
            el = Election(manager.redis(), 'dashboard')
            lines.append('ha          : leader=%s fence=%s' % (
                el.leader(), el.lease.current_token()))
        except Exception:
            pass
    lines.append('=' * width)
    return chr(10).join(lines)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    store = '.papercrane'
    if '--store' in argv:
        i = argv.index('--store')
        store = argv[i + 1]
    mgr = None
    try:
        from . import Manager
        mgr = Manager(store, with_sec=True)
    except Exception:
        mgr = None
    print(render(mgr, store))
    return 0


if __name__ == '__main__':
    sys.exit(main())
