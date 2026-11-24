# _sfe_v191_sections.py - section 86: the global flow diagram, held to its own
# sources.
#
# A diagram is the easiest artifact in a project to let rot: it keeps saying
# 546/546 long after the suite says something else, and nobody notices because
# nobody re-reads a picture. So the figure is generated from artifacts only, and
# this section asserts the two properties that make that worth anything:
#
#   1. it does not drift - the published snapshot still agrees with the files it
#      was taken from, and a mismatch fails HERE rather than misleading a reader;
#   2. it says nothing it could not collect - every figure on it has a source,
#      and a failed collection is drawn as UNKNOWN instead of a plausible value.
#
# The layout is checked too: text that escapes its box or boxes that overlap are
# invisible in a terminal and obvious to a reader, which is the wrong way round.
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _load_module(base):
    path = Path(base) / 'os_global_flow.py'
    spec = importlib.util.spec_from_file_location('os_global_flow_under_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_v191_global_flow(td, check):
    import tempfile

    base = Path(__file__).resolve().parents[2]
    ogf = _load_module(base)
    published = ogf.OUT_FACTS

    # ---- 1. the published figure still agrees with the files it came from ----
    drift = []
    if published.is_file():
        snap = json.loads(published.read_text(encoding='utf-8'))
        ev = json.loads((base / 'papercrane' / 'unified' / 'UNIFIED_EVIDENCE.json')
                        .read_text(encoding='utf-8'))
        if (snap.get('suite') or {}).get('marker') != ev.get('marker') or \
                (snap.get('suite') or {}).get('passed') != ev.get('checks_passed'):
            drift.append('suite %r/%r vs evidence %r/%r'
                         % ((snap.get('suite') or {}).get('passed'),
                            (snap.get('suite') or {}).get('marker'),
                            ev.get('checks_passed'), ev.get('marker')))
        base_file = json.loads((base / 'docs' / 'OS_ENTRY_EQUIVALENCE_BASELINE.json')
                               .read_text(encoding='utf-8'))
        now_digests = {k: v['digest'] for k, v in base_file['scenarios'].items()}
        if (snap.get('baseline') or {}).get('digests') != now_digests:
            drift.append('baseline digests %r vs %r'
                         % ((snap.get('baseline') or {}).get('digests'), now_digests))
        entry_file = json.loads((base / 'docs' / 'OS_ENTRY_PRODUCT_MIGRATION.json')
                                .read_text(encoding='utf-8'))
        if (snap.get('entry') or {}).get('spec') != entry_file['supervised']['spec']:
            drift.append('entry spec %r vs %r' % ((snap.get('entry') or {}).get('spec'),
                                                  entry_file['supervised']['spec']))
        mods_now = len(ogf._kernel_source()[0])
        if (snap.get('kernel') or {}).get('mods') and \
                len(snap['kernel']['mods']) != mods_now:
            drift.append('kernel modules %d vs %d'
                         % (len(snap['kernel']['mods']), mods_now))
    elif not published.is_file():
        # A clean checkout has no figure yet, and a missing figure is not a
        # stale one. It is generated here, once, so this criterion fails for
        # disagreement and never for absence.
        ogf.main([])
        if not published.is_file():
            drift.append('生成 outputs/os_global_flow_facts.json 失败')
    check('v191 the published figure still agrees with the artifacts it came from',
          not drift,
          'snapshot vs sources: %s' % (drift or 'suite、基线四摘要、入口规格、内核模块数全部一致;'
                                               '图不是靠手改数字维持的'))

    # ---- 2. every number on it was collected, or it says UNKNOWN ------------
    facts = ogf.collect(with_regression=False)
    required = ('kernel', 'tier', 'suite', 'deploy', 'baseline', 'entry', 'product')
    missing = [k for k in required if not facts.get(k)]
    check('v191 every figure on the diagram came from a source',
          not missing and facts['kernel'].get('selftest') and facts['product']['os'][0] > 0,
          'collected: kernel %d 源文件/%d 模块/selftest %s, tier %d 项实测, suite %s,'
          ' deploy %s, baseline %d 摘要, entry 探针 rc=%s, product %d 模块'
          % (facts['kernel']['files'], len(facts['kernel']['mods']),
             facts['kernel'].get('selftest'), len(facts['tier'] or {}),
             (facts.get('suite') or {}).get('marker'), (facts.get('deploy') or {}).get('marker'),
             len((facts.get('baseline') or {}).get('digests', {})),
             (facts.get('entry') or {}).get('probe_rc'), facts['product']['os'][0]))

    # ---- 3. the layout holds: no text escapes its box, no boxes overlap -----
    with tempfile.TemporaryDirectory(prefix='osflow_sec_') as d:
        png = Path(d) / 'flow.png'
        _, violations = ogf.render(facts, png)
        size = png.stat().st_size if png.is_file() else 0
    check('v191 no label escapes its box and no two boxes overlap',
          not violations and size > 100_000,
          '%d 个文本块, %d 处越界/重叠;渲染 %d 字节 '
          '(布局是自查出来的,不是靠人眼看出来的)'
          % (len(ogf._LAYOUT), len(violations), size))

    # ---- 4. the deliverable is one self-contained page ----------------------
    png_ok = ogf.OUT_PNG.is_file() and ogf.OUT_PNG.stat().st_size > 300_000
    html = ogf.OUT_HTML.read_text(encoding='utf-8') if ogf.OUT_HTML.is_file() else ''
    check('v191 the deliverable is one self-contained page',
          png_ok and 'data:image/png;base64,' in html and '<table>' in html
          and len(html) > 400_000,
          'png %s(%d 字节);html %s(%d 字节,内嵌图 + 来源表,无外部依赖)'
          % (png_ok, ogf.OUT_PNG.stat().st_size if ogf.OUT_PNG.is_file() else 0,
             ogf.OUT_HTML.is_file(), len(html)))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v191_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v191_global_flow(td, check)
    ok = sum(1 for c in checks if c)
    print('section 86 checks: %d/%d OK' % (ok, len(checks)))
    print('V191-OK' if ok == len(checks) else 'V191-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
