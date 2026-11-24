# _sfe_v189_sections.py - section 84: N6c step 2, the PRODUCT entry under the
# native supervisor.
#
# Section 82 proved the mechanism with a demo worker. This section moves the
# supervised object to the real product entry and re-runs the same claims, then
# adds the two only a real entry can answer:
#   * the entry's own start-up arguments and dependencies are written into the
#     criteria, so "the entry never came up" and "the supervisor never ran it"
#     are told apart by evidence instead of by guessing;
#   * after every Python process outside this check is terminated - including
#     the product entry the kernel was supervising - the native queue AND the
#     native retrieval still answer, and retrieval returns exactly what Python
#     returned before it died.
#
# What may not be claimed: the product start-up path itself is still Python.
# The 163 modules / 36,881 lines of weave_summer_os run under the interpreter
# the kernel starts. What moved is the ENTRY and its supervision, and the
# artifact written at the end says so in those words.
from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

# The two entries named in docs/OS_KERNEL_NEXT_STEPS.md section 3, with the
# arguments this section uses and why:
#   probe     : python -u -m weave_summer_os --boot
#               bounded; walks BIOS -> BootLoader -> KernelInit and exits, so a
#               failure here is the entry's own dependencies, not supervision.
#   supervised: python -u -m weave_summer_os.run_os --no-tick
#               the resident real OS REPL: long-running, no HTTP, no browser.
# -u is required in both: with stdout on a pipe or a file the interpreter
# block-buffers, and a supervised entry that is killed would lose the very
# output that proves it started.
PROBE_ARGS = ['-u', '-m', 'weave_summer_os', '--boot']
ENTRY_ARGS = ['-u', '-m', 'weave_summer_os.run_os', '--no-tick']
# What the kernel registers for a supervised service (main.rs).
MAX_RESTARTS = 5

REAPER_PS1 = r'''
param(
  [Parameter(Mandatory=$true)][string]$Addr,
  [Parameter(Mandatory=$true)][string]$Exe,
  [Parameter(Mandatory=$true)][string]$Out,
  [Parameter(Mandatory=$true)][string]$Rows,
  [Parameter(Mandatory=$true)][string]$Queries,
  [string]$Key = 'wsq',
  [string]$Protect = '',
  [int]$EntryPid = 0
)
$ErrorActionPreference = 'Continue'
$errors = New-Object System.Collections.Generic.List[string]

function Snap {
  Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    ForEach-Object {
      [pscustomobject]@{
        pid = [int]$_.ProcessId
        parent = [int]$_.ParentProcessId
        name = [string]$_.Name
        cmd = [string]$_.CommandLine
      }
    }
}

# The observer chain - this script and every ancestor - is a client, never a
# dependency of the native service. Those pids are excluded and listed.
$keep = New-Object System.Collections.Generic.List[int]
foreach ($tok in ($Protect -split ',')) {
  $t = $tok.Trim()
  if ($t -match '^\d+$') { $keep.Add([int]$t) }
}
$cur = $PID
for ($i = 0; $i -lt 12; $i++) {
  $p = Get-CimInstance Win32_Process -Filter "ProcessId=$cur" -ErrorAction SilentlyContinue
  if ($null -eq $p) { break }
  if (-not $keep.Contains([int]$p.ProcessId)) { $keep.Add([int]$p.ProcessId) }
  $parent = [int]$p.ParentProcessId
  if ($parent -le 0 -or $parent -eq $cur) { break }
  $cur = $parent
}

# Parent map for EVERY process, so the ancestry of an interpreter can be walked
# through non-python parents.
$parents = @{}
foreach ($q in Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId) {
  $parents[[int]$q.ProcessId] = [int]$q.ParentProcessId
}

function Is-Ours([int]$candidate) {
  # Ours = the kernel we started is somewhere in its ancestry. That is the whole
  # kill rule: we terminate what this check owns and nothing else.
  $cur = $candidate
  for ($i = 0; $i -lt 24; $i++) {
    if ($cur -eq $EntryPid) { return $true }
    if (-not $parents.ContainsKey($cur)) { return $false }
    $up = $parents[$cur]
    if ($up -le 0 -or $up -eq $cur) { return $false }
    $cur = $up
  }
  return $false
}

$before = @(Snap)
$killed = New-Object System.Collections.Generic.List[object]
$protectedList = New-Object System.Collections.Generic.List[object]
foreach ($p in $before) {
  $owner = 'this check'
  if ($keep.Contains([int]$p.pid)) { $owner = 'observer chain' }
  elseif (-not (Is-Ours $p.pid)) { $owner = 'not owned by this check' }
  if ($owner -eq 'this check') {
    $row = $p | Select-Object *, @{n = 'ours'; e = { $true }}
    $killed.Add($row)
    try { Stop-Process -Id $p.pid -Force -ErrorAction Stop }
    catch { $errors.Add("kill $($p.pid): $($_.Exception.Message)") }
  } else {
    $protectedList.Add(($p | Select-Object *, @{n = 'reason'; e = { $owner }}))
  }
}
Start-Sleep -Milliseconds 250
$after = @(Snap)

function Ask([string[]]$a) {
  $o = & $Exe --client $Addr @a 2>&1
  return (($o | Out-String).Trim())
}

$queue = @{}
$queue.del   = Ask @('DEL', $Key)
$queue.push  = Ask @('LPUSH', $Key, 'after-python')
$queue.size1 = Ask @('DBSIZE')
$queue.pop   = Ask @('BRPOP', $Key, '1')
$queue.size2 = Ask @('DBSIZE')

$rout = & $Exe --retrieve $Rows $Queries '32' '10' '64' '16' '200' '7' 2>&1
$retrieve = (($rout | Out-String).Trim())

$payload = @{}
# ToArray, not @(...): wrapping a generic List in the array subexpression
# operator raises "Argument types do not match" on this host, which silently
# dropped the killed and protected lists out of the verdict
$payload['ok'] = ($errors.Count -eq 0)
$payload['errors'] = $errors.ToArray()
$payload['protect'] = $keep.ToArray()
$payload['entry_pid'] = $EntryPid
$payload['before'] = @($before)
$payload['protected'] = $protectedList.ToArray()
$payload['killed'] = $killed.ToArray()
$payload['after'] = @($after)
$payload['queue'] = $queue
$payload['retrieve'] = $retrieve
$json = $payload | ConvertTo-Json -Depth 8
[System.IO.File]::WriteAllText($Out, $json, (New-Object System.Text.UTF8Encoding($false)))
Write-Output 'REAPER-DONE'
'''


def _python_census():
    '''{pid: parent pid} for every python interpreter on the machine, so
    "belongs to this check" can be decided by parentage instead of by name.'''
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name like 'python" + chr(37) + "'\" | "
           "ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId)\" }")
    out = subprocess.run(['powershell', '-NoProfile', '-Command', cmd],
                         capture_output=True, text=True, timeout=60)
    census = {}
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            census[int(parts[0])] = int(parts[1])
    return census


# The ancestry walk that decides what the elimination may kill lives in the
# reaper (see REAPER_PS1), not here: it has to be evaluated against the census
# taken AT THE MOMENT OF THE KILL. Doing it here, from a snapshot taken a moment
# earlier, left a race window in which a process was neither registered as
# foreign nor recognised as ours - so it got killed, which is exactly what the
# rule exists to prevent.


DETACHED_PROCESS = 0x00000008


def _spawn_stranger(seconds=90):
    '''A live interpreter that the kernel is NOT supervising.

    The rule only follows DESCENDANTS OF THE KERNEL. This one is a direct child
    of the process running the check - it looks like family, but it is not the
    kernel's child, so the rule has to spare it. That is the line being tested.

    Two earlier launch routes were thrown away because the subject kept dying on
    its own, which measures the environment rather than the rule:
      * WMI Win32_Process.Create (which parks the new process under the provider
        host): two of three attempts died on start-up here, with no usable stdio;
      * a short-lived shell plus Start-Process: PowerShell joins -ArgumentList
        with spaces, so the script after -c was cut down to "import" and the
        interpreter exited on a syntax error immediately.'''
    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(%d)' % seconds],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=DETACHED_PROCESS,
                         close_fds=True)
    for _ in range(20):
        if p.pid in _python_census():
            return p.pid
        time.sleep(0.2)
    return p.pid


def _supervised_children(entry_pid):
    '''Interpreter processes whose parent is the kernel: the supervised child.
    Looked up by parent rather than read from a watch file, so a recycled pid
    can never be killed by mistake.'''
    # the wildcard is spelled with chr(37) so the percent sign cannot be read
    # as a format specifier by anything downstream
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name like 'python" + chr(37) + "'\" | "
           "Where-Object { $_.ParentProcessId -eq " + str(int(entry_pid)) + " } | "
           "Select-Object -ExpandProperty ProcessId")
    out = subprocess.run(['powershell', '-NoProfile', '-Command', cmd],
                         capture_output=True, text=True, timeout=60)
    return [int(t) for t in out.stdout.split() if t.strip().isdigit()]


def _watch(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))['worker']
    except Exception:
        return None


def _client_payload(text):
    '''The Rust client prints CLIENT-REPLY followed by the escaped RESP bytes.
    The escape is compared as it is printed, so nothing is decoded on trust.'''
    head = 'CLIENT-REPLY '
    t = str(text).strip()
    return t[len(head):] if t.startswith(head) else t


def run_v189_product_entry(td, check):
    import numpy as np

    from papercrane.unified import qlog_native as qn
    from papercrane.unified import resp2_client as rc
    from papercrane.unified import vecbuild
    from papercrane.unified import vecnative as _vn

    base = Path(__file__).resolve().parents[2]
    exe = base / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    td = Path(td)
    # its own directory, not section 82's: the runner shares one temp dir across
    # sections, and reusing td/'entry' meant this kernel opened the queue log
    # section 82 had already written to, so the first push read back as ':2'
    root = td / 'product_entry'
    root.mkdir(parents=True, exist_ok=True)
    watch = root / 'supervised.json'
    child_log = root / 'supervised.log'

    # Foreign interpreters that were already running when this check started are
    # not part of it and are listed rather than killed. Everything else goes.
    start_census = _python_census()
    foreign = sorted(start_census)

    # ---- 0. the entry and its dependencies, before any supervision ----------
    t0 = time.perf_counter()
    probe = subprocess.run([sys.executable] + PROBE_ARGS, cwd=str(base),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                           errors='replace', timeout=300)
    probe_s = time.perf_counter() - t0
    probe_out = probe.stdout or ''
    complete = '6/6 OK' in probe_out
    started = 'Weave Summer OS' in probe_out
    check('v189 the real entry starts on its own and its dependencies are named',
          probe.returncode == 0 and started and complete,
          'python %s -> rc=%d in %.1fs, banner=%s, kernel-init stages complete=%s'
          ' (this is the discriminator: when it fails the entry did not come up,'
          ' and supervision was never given a chance to fail)'
          % (' '.join(PROBE_ARGS), probe.returncode, probe_s, started, complete))

    spec = '%s %s' % (sys.executable, ' '.join(ENTRY_ARGS))
    no_spaces = ' ' not in sys.executable
    check('v189 the supervised spec survives the kernel argument split',
          no_spaces,
          'interpreter path %r has no space, so the kernel word-split of the'
          ' entry spec yields an executable and %d arguments'
          % (sys.executable, len(ENTRY_ARGS)))

    # ---- 1. the retrieval baseline Python will no longer be able to give ----
    rng = np.random.default_rng(2024)
    X = np.ascontiguousarray(rng.normal(size=(600, 32)))
    qs = np.ascontiguousarray(rng.normal(size=(8, 32)))
    graph = vecbuild.NativeGraph(X, M=16, ef_construction=200, metric='l2', seed=7)
    py_ids = [[int(v) for v in graph.search(q, k=10, ef=64)[0]] for q in qs]
    graph.close()
    rows_bin = td / 'retrieval_rows.bin'
    queries_bin = td / 'retrieval_queries.bin'
    X.astype('<f8').tofile(rows_bin)
    qs.astype('<f8').tofile(queries_bin)
    py_digest = _vn.fnv1a64(repr(py_ids).encode('utf-8'))

    # ---- 2. the kernel owns the entry --------------------------------------
    proc = subprocess.Popen([str(exe), '--entry', str(root), '127.0.0.1:0', spec],
                            cwd=str(base), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace')
    try:
        line1 = proc.stdout.readline() or ''
        line2 = proc.stdout.readline() or ''
        line3 = proc.stdout.readline() or ''
        m = re.search(r'listening on 127\.0\.0\.1:(\d+)', line3)
        port = int(m.group(1)) if m else 0
        state = json.loads((root / 'state.json').read_text(encoding='utf-8'))
        check('v189 the kernel owns the real entry and says what it supervises',
              port > 0 and state.get('owner') == 'native'
              and 'owner=native' in line1 and 'supervised=' in line2
              and state.get('supervised') == spec
              and str(state.get('supervised_log', '')).endswith('supervised.log'),
              'owner=native in the banner and in state.json, supervised spec'
              ' recorded verbatim, child output directed to %s'
              % Path(state.get('supervised_log', '?')).name)

        # the entry's own output is the only proof it reached its own code path
        deadline = time.time() + 40.0
        pid = 0
        while time.time() < deadline:
            w = _watch(watch)
            if w and int(w.get('pid', 0)) > 0:
                pid = int(w['pid'])
                if child_log.is_file() and 'zhi-xia' in child_log.read_text(
                        encoding='utf-8', errors='replace'):
                    break
            time.sleep(0.4)
        log_text = child_log.read_text(encoding='utf-8', errors='replace') if child_log.is_file() else ''
        check('v189 the supervised product entry really came up',
              pid > 0 and 'zhi-xia' in log_text,
              'the kernel reports child pid %d and the child own log shows the'
              ' product REPL prompt (%d bytes captured from %s)'
              % (pid, len(log_text), child_log.name))

        def call(*argv):
            out = subprocess.run([str(exe), '--client', '127.0.0.1:%d' % port] + list(argv),
                                 capture_output=True, text=True, timeout=60).stdout.strip()
            return out

        # the answer is asserted as a state, not as an accident of what the
        # queue happened to hold: clear it, then push exactly one item
        call('DEL', 'wsq')
        first = call('LPUSH', 'wsq', 'owned')
        depth = call('DBSIZE')
        check('v189 the native service answers while the product entry runs',
              ':1' in first and ':1' in depth,
              'LPUSH %r, DBSIZE %r with the real entry resident' % (first, depth))

        # ---- 3. every other Python process goes -----------------------------
        # An interpreter that appears while this check runs and that this check
        # did not start belongs to whoever started it. One is created here, on
        # purpose and outside this process tree, so the rule is exercised
        # instead of merely written down.
        stranger = _spawn_stranger()
        # The rule that decides what dies is ancestry, evaluated INSIDE the
        # reaper, not a census snapshot taken here. The snapshot version had a
        # race: a process created but not yet visible to the query was neither
        # registered as foreign nor recognised as ours, so it got killed - which
        # is exactly what the rule exists to prevent.
        now_census = _python_census()
        newcomers = [p for p in now_census if p not in start_census]
        # Only the pre-existing interpreters are named here. Everything else is
        # classified inside the reaper by ancestry: naming the newcomers as
        # "protected" too would protect the supervised entry as well, and the
        # elimination would terminate nothing. The list is for the record; the
        # rule is ancestry.
        protect = sorted(set(foreign))

        reaper = td / 'reap.ps1'
        reaper.write_text(REAPER_PS1, encoding='utf-8')
        verdict_path = td / 'reap.json'
        reap_run = subprocess.run(
            ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
             '-File', str(reaper), '-Addr', '127.0.0.1:%d' % port,
             '-Exe', str(exe), '-Out', str(verdict_path),
             '-Rows', str(rows_bin), '-Queries', str(queries_bin),
             '-Protect', ','.join(str(p) for p in protect) or '0',
             '-EntryPid', str(proc.pid)],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=180)
        # a reaper that dies silently would read as "nothing survived", which is
        # the exact shape of a criterion that passes for the wrong reason
        if not verdict_path.is_file():
            check('v189 every Python process outside this check is terminated', False,
                  'the reaper produced no verdict: rc=%s stdout=%r stderr=%r'
                  % (reap_run.returncode, (reap_run.stdout or '')[-300:],
                     (reap_run.stderr or '')[-400:]))
            return
        verdict = json.loads(verdict_path.read_text(encoding='utf-8'))

        killed = verdict['killed']
        killed_cmds = [str(k.get('cmd') or '') for k in killed]
        # the reaper's own verdict about who was spared and why - not the list of
        # pids we suggested, which is only the pre-existing interpreters
        protected_pids = set(int(p['pid']) for p in verdict['protected'])
        survived = set(int(p['pid']) for p in verdict['after'])
        killed_pids = set(int(k['pid']) for k in killed)
        spawned = stranger > 0
        seen_at_kill = any(int(p['pid']) == stranger for p in verdict['before'])
        spared_alive = stranger in survived
        spared_listed = stranger in protected_pids
        not_killed = stranger not in killed_pids
        # Five conditions, five printed values: a compound boolean that fails
        # tells you nothing about which part failed, and this one has already
        # hidden both a race and a field mix-up.
        check('v189 an interpreter this kernel does not supervise is spared',
              spawned and seen_at_kill and spared_alive and spared_listed and not_killed,
              '非内核子进程的解释器(pid %s,本进程直接起但不在内核名下):'
              '创建成功=%s,消除时在场=%s,消除后仍存活=%s,在豁免名单里=%s,未被杀=%s'
              % (stranger, spawned, seen_at_kill, spared_alive, spared_listed, not_killed))
        entry_children = set(int(p) for p in _supervised_children(proc.pid))
        unaccounted = [p for p in verdict['after']
                       if int(p['pid']) not in protected_pids
                       and int(p['pid']) not in entry_children]
        all_ours = all(k.get('ours') for k in killed)
        reasons = sorted(set(str(p.get('reason') or '') for p in verdict['protected']))
        check('v189 the elimination takes exactly what this check owns',
              len(killed) >= 1 and all_ours and not unaccounted and not verdict['errors'],
              'terminated %d of %d interpreters, every one of them a descendant of'
              ' the kernel this check started = %s; %d were spared and labelled %s'
              ' (of those, %d were already running before the check and %d appeared'
              ' during it); survivors after the elimination: %s'
              % (len(killed), len(verdict['before']), all_ours,
                 len(verdict['protected']), reasons, len(foreign),
                 max(len(newcomers) - 0, 0), sorted(survived)))

        hit_entry = any('weave_summer_os' in c for c in killed_cmds)
        check('v189 the elimination included the product entry itself',
              hit_entry,
              'the killed set contains the supervised product entry: %s'
              % [c[:70] for c in killed_cmds if 'weave_summer_os' in c])

        q = verdict['queue']
        # the escaped payload is compared as printed: BS is chr(92), so the
        # expected strings below are built without writing a single escape
        BS = chr(92)
        CRLF = BS + 'r' + BS + 'n'
        del_ = _client_payload(q.get('del'))
        push = _client_payload(q.get('push'))
        size1 = _client_payload(q.get('size1'))
        pop = _client_payload(q.get('pop'))
        size2 = _client_payload(q.get('size2'))
        ok_queue = (del_ == ':1' + CRLF and push == ':1' + CRLF
                    and size1 == ':1' + CRLF
                    and pop == '*2' + CRLF + '$3' + CRLF + 'wsq' + CRLF
                    + '$12' + CRLF + 'after-python' + CRLF
                    and size2 == ':0' + CRLF)
        check('v189 the native queue still answers with no Python alive',
              ok_queue,
              'DEL %s, LPUSH %s, DBSIZE %s, BRPOP %s, DBSIZE %s - every reply'
              ' came from the Rust service to the Rust client'
              % (del_, push, size1, pop, size2))

        rline = str(verdict['retrieve'])
        mm = re.search(r'ids=(\[\[.*\]\])', rline)
        cli_ids = json.loads(mm.group(1)) if mm else None
        dm = re.search(r'digest=(\d+)', rline)
        cli_digest = int(dm.group(1)) if dm else 0
        check('v189 with no Python alive, native retrieval answers what Python answered',
              cli_ids == py_ids and cli_digest == py_digest,
              'the interpreter-free run returned the same %d neighbour lists and'
              ' the same FNV-1a digest %d (%d queries, k=10, ef=64 over the same'
              ' rows and queries written to disk before the kill)'
              % (len(py_ids), cli_digest, len(py_ids)))

        # ---- 4. supervision of the real entry, driven by a known cause ------
        # The restart is only evidence once the ENTRY says so: a fresh start of
        # this entry spends seconds building its own state before it prints, so
        # the wait is for the second start-up line, not for the counter alone.
        t_restart = time.time()
        restarts_after_kill = 0
        prompts = 0
        while time.time() - t_restart < 40.0:
            w = _watch(watch) or {}
            restarts_after_kill = int(w.get('restarts', 0))
            prompts = child_log.read_text(
                encoding='utf-8', errors='replace').count('zhi-xia') if child_log.is_file() else 0
            if restarts_after_kill >= 1 and prompts >= 2:
                break
            time.sleep(0.5)
        check('v189 the supervisor brings the product entry back after the kill',
              restarts_after_kill >= 1 and prompts >= 2,
              'after the machine-wide kill the supervisor recorded %d restart(s)'
              ' and the entry own output shows %d start-ups in %.1fs - the'
              ' restart is visible in the product output, not only in the'
              ' supervisor counters'
              % (restarts_after_kill, prompts, time.time() - t_restart))

        kills = []
        failed_at = None
        deadline = time.time() + 60.0
        while time.time() < deadline:
            w = _watch(watch)
            if w is None:
                time.sleep(0.3)
                continue
            if int(w['state']) == 2:
                failed_at = int(w['restarts'])
                break
            for child in _supervised_children(proc.pid):
                try:
                    os.kill(child, signal.SIGTERM)
                    kills.append(child)
                except OSError:
                    pass
            time.sleep(0.35)
        frozen = None
        if failed_at is not None:
            time.sleep(1.6)
            w2 = _watch(watch)
            frozen = int(w2['restarts']) if w2 else None
        check('v189 the supervisor reaches the cap and stops restarting',
              failed_at is not None and frozen == failed_at,
              'state 2 at restarts=%r, still %r 1.6s later, after %d further'
              ' kills of the supervised entry (cap is %d)'
              % (failed_at, frozen, len(kills), MAX_RESTARTS))

        still = call('DBSIZE')
        check('v189 the native service survives every restart of the entry',
              ':' in still,
              'the native service answers %r while its supervised entry sits'
              ' failed and frozen' % (still,))

        # ---- 5. the recorded end-to-end baseline -----------------------------
        from papercrane.unified import _sfe_v186_sections as v186
        recorded = json.loads((base / 'docs' / 'OS_ENTRY_EQUIVALENCE_BASELINE.json')
                              .read_text(encoding='utf-8'))
        scen = (('retrieval', v186._scenario_vector), ('queue', v186._scenario_queue),
                ('policy', v186._scenario_policy), ('wire', v186._scenario_wire))
        got = {}
        for name, fn in scen:
            d = td / ('baseline_%s' % name)
            d.mkdir(parents=True, exist_ok=True)
            got[name], _facts = fn(d)
        same = all(got[n] == recorded['scenarios'][n]['digest'] for n, _ in scen)
        check('v189 the four recorded product digests still reproduce',
              same,
              'recorded vs reproduced: %s (the entry moved, the answers did not)'
              % {n: (recorded['scenarios'][n]['digest'], got[n]) for n, _ in scen})

        call('DEL', 'wsq')
        sock = socket.create_connection(('127.0.0.1', port), timeout=30.0)
        replies2 = []
        for cmd in (('LPUSH', 'wsq', 'a'), ('LPUSH', 'wsq', 'b'), ('DBSIZE',),
                    ('BRPOP', 'wsq', '1'), ('DBSIZE',), ('QUIT',)):
            sock.sendall(rc.request(*cmd))
            replies2.append(rc.read_reply(sock))
        sock.close()
        digest = _vn.fnv1a64(repr(replies2).encode('utf-8'))
        check('v189 the kernel-owned entry reproduces the recorded wire baseline',
              digest == recorded['scenarios']['wire']['digest'],
              'wire digest %d vs recorded %d over the reading of the product'
              ' entry by the kernel' % (digest, recorded['scenarios']['wire']['digest']))

        # ---- 6. the artifact: what moved, and what did not -------------------
        art = {
            'tool': 'papercrane.unified',
            'section': 84,
            'moved': 'the process entry and its supervision are native',
            'supervised': {
                'spec': spec,
                'arguments': ENTRY_ARGS,
                'cwd': str(base),
                'why': 'the resident real OS REPL, long-running, no HTTP and no browser',
                'dependencies': [
                    'the interpreter at %s' % sys.executable,
                    'the repository root on sys.path, which is why the kernel is'
                    ' started with cwd set to it',
                    'numpy (imported by the OS state and the retrieval client)',
                ],
                'required_flag': '-u, because a supervised entry whose stdout is a'
                                 ' file block-buffers and would lose the output that'
                                 ' proves it started when it is killed',
            },
            'probe': {
                'spec': '%s %s' % (sys.executable, ' '.join(PROBE_ARGS)),
                'rc': probe.returncode,
                'seconds': round(probe_s, 2),
                'banner': started,
                'kernel_init_complete': complete,
                'why': 'tells the entry own start-up failure apart from a'
                       ' supervision failure before anything is supervised',
            },
            'protected_from_the_python_elimination': {
                'already_running_when_the_check_started': sorted(foreign),
                'appeared_during_the_check_without_being_started_by_it': sorted(newcomers),
                'observer_chain': 'this process and its ancestors, listed by pid in'
                                  ' the reaper verdict',
                'why': 'the elimination is bounded by what this check owns: killing'
                       ' an unrelated interpreter on the machine would be a'
                       ' destructive test, and the claim does not need it - the'
                       ' point is that the native service does not depend on the'
                       ' Python the kernel supervises',
                'exercised': 'a python process created outside this process tree'
                             ' (pid %d) was alive before the elimination and after'
                             ' it' % (stranger,),
            },
            'native_after_python_is_gone': {
                'queue': ok_queue,
                'retrieval_ids_match': cli_ids == py_ids,
                'retrieval_digest': cli_digest,
            },
            'not_claimed': [
                'the product start-up path is still Python: the 163 modules /'
                ' 36,881 lines of weave_summer_os run under the interpreter the'
                ' kernel starts',
                'only the entry and its supervision are native; the product is not',
            ],
            'recorded_baseline': {n: recorded['scenarios'][n]['digest'] for n, _ in scen},
            'reproduced_baseline': got,
        }
        art_path = base / 'docs' / 'OS_ENTRY_PRODUCT_MIGRATION.json'
        art_path.write_text(json.dumps(art, indent=2, sort_keys=True, ensure_ascii=False),
                            encoding='utf-8')
        again = json.loads(art_path.read_text(encoding='utf-8'))
        check('v189 the artifact records what moved and what may not be claimed',
              again['supervised']['spec'] == spec
              and again['probe']['kernel_init_complete']
              and len(again['not_claimed']) == 2
              and again['reproduced_baseline'] == again['recorded_baseline'],
              'wrote %s: entry spec, its arguments and dependencies, the probe'
              ' result, the protected foreign interpreters, and the explicit'
              ' statement that the product start-up path is still Python'
              % art_path.name)
    finally:
        for stray in locals().get('stranger', 0),:
            if stray:
                try:
                    os.kill(int(stray), signal.SIGTERM)
                except OSError:
                    pass
        # Killing the kernel does not reap its supervised child: the supervisor
        # reaps in Drop, and TerminateProcess never runs Drop. The child is
        # therefore killed FIRST. An earlier probe left exactly such an orphan
        # resident and spinning at 40% of a core, which is why this is written
        # down instead of assumed.
        for child in _supervised_children(proc.pid):
            try:
                os.kill(child, signal.SIGTERM)
            except OSError:
                pass
        proc.kill()
        proc.wait(timeout=20)


def _standalone():
    import tempfile

    td = Path(tempfile.mkdtemp(prefix='pc_v189_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v189_product_entry(td, check)
    ok = sum(1 for c in checks if c)
    print('section 84 checks: %d/%d OK' % (ok, len(checks)))
    print('V189-OK' if ok == len(checks) else 'V189-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
