# _sfe_v193_sections.py - section 88: a state file must not be able to stop the
# suite.
#
# A deploy run died at check 133 of 590 because one state file was read while it
# was empty. The writer truncated the file and then wrote it, so a reader landing
# between those two steps sees zero bytes, and read_json turned that into a
# JSONDecodeError that escaped the extra-section runner and ended the run.
#
# The fix has two halves and both are tested here, because fixing only one of
# them is worse than fixing neither:
#   * writes go through a temporary file and a rename, so a reader sees the old
#     document or the new one, never a hole (the same defect was already fixed
#     once in this project, in the tier ledger);
#   * an EMPTY file is read as "nothing written yet" - json.dumps always emits at
#     least {}, so emptiness is the signature of a cut-short write, and a cache
#     file does not get to take the suite down. Malformed non-empty content still
#     raises: the repair must not turn a loud failure into a quiet one.
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

PAYLOAD_ROWS = 1500
WRITES = 400


def run_v193_atomic_state(td, check):
    from papercrane.unified import _util

    td = Path(td)
    target = td / 'state.json'
    payload = {'k%04d' % i: 'v' * 24 for i in range(PAYLOAD_ROWS)}
    missing = object()

    stop = threading.Event()
    empty_reads = []
    partial_reads = []
    reads = [0]

    def reader():
        while not stop.is_set():
            try:
                data = _util.read_json(target, missing)
            except Exception as exc:  # a partial or vanished document would land here
                partial_reads.append('%s: %s' % (type(exc).__name__, str(exc)[:40]))
                continue
            reads[0] += 1
            if data is missing:
                # "not there" is a legitimate observation while a file is being
                # replaced; it is reported, not asserted against, because the
                # width of that window is a property of the host, not of us
                empty_reads.append(reads[0])
            elif data not in ({}, payload):
                partial_reads.append('unexpected document')

    _util.write_json(target, {})
    worker = threading.Thread(target=reader, daemon=True)
    worker.start()
    try:
        for i in range(WRITES):
            _util.write_json(target, payload if i % 2 else {})
    finally:
        stop.set()
        worker.join(timeout=10.0)

    check('v193 a reader never sees a half-written document',
          reads[0] > 100 and not partial_reads,
          '%d 次写、%d 次并发读:半截或抛异常 %d 次(%s);'
          '读到"暂时不在" %d 次(报告项:改名替换在 Windows 上有这个窗口,'
          '宽度取决于宿主,不是我们能断言的量)'
          % (WRITES, reads[0], len(partial_reads), partial_reads[:3] or '无',
             len(empty_reads)))

    # ---- the mechanism, not just the symptom -------------------------------
    src = (Path(__file__).resolve().parents[2] / 'papercrane' / 'unified'
           / '_util.py').read_text(encoding='utf-8')
    body = src[src.index('def write_json'):src.index('def read_json')]
    check('v193 the writer replaces the file instead of truncating it',
          '.tmp' in body and 'os.replace' in body and "open(str(path), 'w'" not in body,
          'write_json 走临时文件 + os.replace = %s;不再有 open(path, w) 的截断写 = %s'
          % ('.tmp' in body and 'os.replace' in body,
             "open(str(path), 'w'" not in body))

    # ---- an empty file is "not written yet", a corrupt one is still loud ----
    empty_file = td / 'empty.json'
    empty_file.write_text('', encoding='utf-8')
    got = _util.read_json(empty_file, 'DEFAULT')
    check('v193 an empty state file reads as not-yet-written instead of raising',
          got == 'DEFAULT',
          '空文件返回默认值 %r(旧行为是 json.loads("") 抛 JSONDecodeError,'
          '而它会把整场自检带停)' % (got,))

    bad_file = td / 'bad.json'
    bad_file.write_text('{ "a": 1,, }', encoding='utf-8')
    raised = None
    try:
        _util.read_json(bad_file, 'DEFAULT')
    except Exception as exc:
        raised = type(exc).__name__
    check('v193 a corrupt non-empty file still raises loudly',
          raised == 'JSONDecodeError',
          '损坏的非空文件仍然抛出 %s——修复没有把响亮失败变成静默降级' % (raised,))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v193_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v193_atomic_state(td, check)
    ok = sum(1 for c in checks if c)
    print('section 88 checks: %d/%d OK' % (ok, len(checks)))
    print('V193-OK' if ok == len(checks) else 'V193-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
