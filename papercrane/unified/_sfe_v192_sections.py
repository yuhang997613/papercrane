# _sfe_v192_sections.py - section 87: the app inventory and the file manager,
# held to their sources.
#
# The inventory exists because "有哪些 app" and "文件管理做到哪一步" are questions
# that get answered by hand once and then rot. So it is parsed from the registry,
# the command apps are actually run, and the file API is actually called - and
# this section asserts the three ways it could stop being true:
#
#   1. the registry grows an app the inventory does not know about (or loses one);
#   2. the desktop calls a backend path that does not exist - a button that does
#      nothing, which no amount of reading the backend would reveal;
#   3. the file endpoints stop working, or the sandbox stops refusing escapes.
#
# The fourth check is the one that made the inventory worth writing: the backend
# serves seven file endpoints and the desktop only calls two of them. Existence
# and being wired up are different facts, and only the caller list tells them
# apart.
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _load_module(base):
    path = Path(base) / 'ws_os_inventory.py'
    spec = importlib.util.spec_from_file_location('ws_os_inventory_under_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_v192_app_inventory(td, check):
    base = Path(__file__).resolve().parents[2]
    wi = _load_module(base)

    apps_now = wi.parse_apps()
    # A clean checkout has no cached smoke results, and an untested app is not a
    # passing one: run them once rather than reporting a number nobody produced.
    facts = wi.collect(with_smoke=not wi.SMOKE_HELPER.is_file())

    # ---- 1. the inventory knows every app the registry declares -------------
    if not wi.OUT_JSON.is_file():
        # A clean checkout has no inventory yet, and a missing inventory is not a
        # stale one: generate it once here, so this criterion fails for
        # disagreement and never for absence.
        wi.main([])
    published = json.loads(wi.OUT_JSON.read_text(encoding='utf-8'))
    keys_now = [a['key'] for a in apps_now]
    keys_pub = [a['key'] for a in (published or {}).get('apps', [])]
    counts = facts['app_counts']
    check('v192 the inventory covers exactly the apps the registry declares',
          bool(published) and keys_pub == keys_now
          and counts['total'] == len(apps_now)
          and counts['panel'] + counts['command'] == counts['total'],
          '注册表 %d 个(%d 面板 + %d 命令);清单 %d 个,集合一致 = %s'
          % (len(apps_now), counts['panel'], counts['command'], len(keys_pub),
             keys_pub == keys_now))

    # ---- 2. every command-backed app was actually run ----------------------
    cmds = [a for a in facts['apps'] if a['kind'] == 'command']
    missing = [a['key'] for a in cmds if not a.get('smoke')]
    bad_rc = [a['key'] for a in cmds
              if (a.get('smoke') or {}).get('rc') not in (0, '0')]
    no_marker = [a['key'] for a in cmds if not (a.get('smoke') or {}).get('marker_found')]
    check('v192 every command-backed app was run and reached its own marker',
          not missing and not bad_rc and not no_marker,
          '%d 条命令型入口:未测 %s,退出码非零 %s,marker 未命中 %s;实测耗时 %s'
          % (len(cmds), missing or '无', bad_rc or '无', no_marker or '无',
             ' '.join('%s=%ss' % (a['key'], (a.get('smoke') or {}).get('seconds'))
                      for a in cmds)))

    # ---- 3. the desktop never calls a backend path that does not exist -----
    con = facts['consistency']
    check('v192 the desktop calls no backend path that does not exist',
          bool(con['all_called']) and not con['all_missing'],
          '前端调用 %d 条路径,后端声明 %d 条;缺口 = %s(一个缺口就是一个点了没反应的按钮)'
          % (len(con['all_called']), facts['backend']['routes_total'],
             con['all_missing'] or '无'))

    # ---- 4. the file API works end to end, and the sandbox holds -----------
    fs = facts['filesystem']
    steps = fs.get('steps', {})
    exercised = [s for s in ('list_root', 'mkdir', 'write', 'read', 'rename',
                             'list_scratch', 'delete_file', 'delete_dir')
                 if steps.get(s, {}).get('status') == 200]
    check('v192 the seven file endpoints work end to end',
          fs.get('ok') and len(exercised) == 8 and fs.get('read_roundtrip')
          and steps.get('sandbox_root', {}).get('status') == 200,
          '沙箱根 %s;往返 建目录→写→读→改名→删 共 %d 步全 200,读回内容与写入一致 = %s'
          % (steps.get('sandbox_root', {}).get('root', '?'), len(exercised),
             fs.get('read_roundtrip')))

    escaped = [p for p, code in (fs.get('escapes') or {}).items() if code not in (403, 404)]
    check('v192 the sandbox refuses every path that leaves it',
          fs.get('escape_refused') and not escaped
          and fs.get('escape_read_status') in (403, 404),
          '沙箱外尝试 %d 条全部被拒 = %s,逃逸成功的 %s;读仓库外文件返回 %s'
          % (len(fs.get('escapes') or {}), fs.get('escape_refused'), escaped or '无',
             fs.get('escape_read_status')))

    # ---- 5. "implemented" and "wired up" are reported as different facts ---
    cons_fs = facts['fs_consumers']
    pub_cons = (published or {}).get('fs_consumers') or {}
    same = pub_cons.get('unwired') == cons_fs['unwired'] and \
        pub_cons.get('wired') == cons_fs['wired']
    check('v192 endpoints that exist but are not wired up are reported as such',
          same and len(cons_fs['unwired']) >= 1 and bool(cons_fs['wired']),
          '后端 %d 个端点,前端接上 %d 个(%s),未接 %d 个(%s);清单与现场重算一致 = %s'
          % (len(facts['backend']['fs_endpoints']), len(cons_fs['wired']),
             ' '.join(cons_fs['wired']), len(cons_fs['unwired']),
             ' '.join(cons_fs['unwired']), same))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v192_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v192_app_inventory(td, check)
    ok = sum(1 for c in checks if c)
    print('section 87 checks: %d/%d OK' % (ok, len(checks)))
    print('V192-OK' if ok == len(checks) else 'V192-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
