# three-way merge: content-addressed commit stores (no git binary needed)
from __future__ import annotations
import difflib

_MAX_RENAMES = 2000          # cap on detected rename pairs
_FUZZY_RATIO = 0.6           # minimum text-similarity ratio for fuzzy renames
_FUZZY_LEN = (0.5, 2.0)      # acceptable (new_len / old_len) byte ratio range
_FUZZY_MIN_BYTES = 4         # fuzzy pass only for source files >= this size

MERGE_STRATEGY = {'binary': 'ours', 'ws': 'auto', 'rename': True}
"""Module-level merge strategy defaults; every merge_* call copies them and
applies its per-call strategy override dict on top (keys are merged; the
module dict itself is never mutated).

binary  'ours'     keep the ours side of a binary double-edit, conflicts 1
        'theirs'   take theirs cleanly: conflicts 0, no marker
        'conflict' keep ours + flag 1 conflict (explicit spelling of 'ours')
ws      'auto'     auto-resolve overlapping edits that differ only in
                   whitespace/line endings (no markers)
        'off'      always emit conflict markers for overlapping edits
rename  True/False run rename detection in merge_trees
"""

_BINARY_CHOICES = ('ours', 'theirs', 'conflict')
_WS_CHOICES = ('auto', 'off')


def _strategy(strategy):
    """MERGE_STRATEGY with a per-call override merged in (validated)."""
    st = dict(MERGE_STRATEGY)
    if strategy:
        unknown = set(strategy) - set(MERGE_STRATEGY)
        if unknown:
            raise ValueError('unknown merge strategy key(s): %s'
                             % ', '.join(sorted(unknown)))
        st.update(strategy)
    if st['binary'] not in _BINARY_CHOICES:
        raise ValueError('strategy binary must be one of %s'
                         % ', '.join(_BINARY_CHOICES))
    if st['ws'] not in _WS_CHOICES:
        raise ValueError('strategy ws must be one of %s'
                         % ', '.join(_WS_CHOICES))
    st['rename'] = bool(st['rename'])
    return st


def _hunks(base, side):
    """Non-equal opcodes of base->side as (i1, i2, lines)."""
    sm = difflib.SequenceMatcher(None, base, side, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        out.append((i1, i2, side[j1:j2]))
    return out


def _norm_lines(lines):
    """Whitespace/line-ending normalised view of a line list: each line keeps
    leading whitespace; trailing whitespace and any CR are cut."""
    return tuple(ln.rstrip() for ln in lines)


def _ws_winner(base, gmin, gmax, ours_l, theirs_l):
    """Decide a would-be marker block when the disagreement is only whitespace.

    Called per conflict block (about to be emitted) on the involved base
    region and both replacement line sets. Rules:
      base_norm == ours_norm     -> ours is whitespace-only, take theirs
      base_norm == theirs_norm   -> theirs is whitespace-only, take ours
      ours_norm == theirs_norm   -> both whitespace-only vs base, take ours
    Returns the winning side's raw replacement lines, or None to emit a real
    conflict block. merge_blob -> merge_text is the only path that runs this,
    so ConflictSession (which recomputes via merge_blob) sees the same clean
    outcome."""
    nb = _norm_lines(base[gmin:gmax])
    ours_flat = [ln for ls in ours_l for ln in ls]
    theirs_flat = [ln for ls in theirs_l for ln in ls]
    no = _norm_lines(ours_flat)
    nt = _norm_lines(theirs_flat)
    if nb == no:
        return theirs_flat
    if nb == nt:
        return ours_flat
    if no == nt:
        return ours_flat
    return None


def merge_text(base, ours, theirs, ws_auto=True):
    """Line-based diff3. Returns (merged_text, conflicts).

    - identical sides -> theirs; one side unchanged from base -> other side
    - non-overlapping edits on both sides -> clean union
    - overlapping edits -> conflict block with <<<<<<< / ======= / >>>>>>>>
    - overlapping edits that differ only in whitespace/line endings are
      auto-resolved without markers when ws_auto (see _ws_winner); pass
      ws_auto=False to keep the conflict markers.
    """
    if ours == theirs:
        return theirs, 0
    if base == ours:
        return theirs, 0
    if base == theirs:
        return ours, 0
    if base is None:
        # both sides added different content at the same new path
        return ('<<<<<<< ours\n' + '\n'.join(ours) + '\n=======\n'
                + '\n'.join(theirs) + '\n>>>>>>> theirs'), 1
    ao = _hunks(base, ours)
    at = _hunks(base, theirs)
    if not ao:
        return theirs, 0
    if not at:
        return ours, 0
    events = sorted([(s, e, 'o', ls) for (s, e, ls) in ao]
                    + [(s, e, 't', ls) for (s, e, ls) in at])
    out = []
    conflicts = 0
    c = 0
    i = 0
    n = len(base)
    while i < len(events) or c < n:
        if i >= len(events):
            out.append(('base', c, n))
            c = n
            break
        s, e, _side, _ls = events[i]
        if c < s:
            out.append(('base', c, s))
            c = s
        # group events whose base ranges strictly intersect (transitively);
        # two insertions at the same point also conflict (order ambiguous)
        group = [events[i]]
        gmin, gmax = s, e
        j = i + 1
        while j < len(events) and (events[j][0] < gmax and events[j][1] > gmin
                                   or events[j][0] == gmin):
            group.append(events[j])
            gmin = min(gmin, events[j][0])
            gmax = max(gmax, events[j][1])
            j += 1
        ours_l = [ls for (_s, _e, sd, ls) in group if sd == 'o']
        theirs_l = [ls for (_s, _e, sd, ls) in group if sd == 't']
        only_ours = bool(ours_l) and not theirs_l
        only_theirs = bool(theirs_l) and not ours_l
        if only_ours:
            for ls in ours_l:
                out.append(('txt', ls))
        elif only_theirs:
            for ls in theirs_l:
                out.append(('txt', ls))
        else:
            win = (_ws_winner(base, gmin, gmax, ours_l, theirs_l)
                   if ws_auto else None)
            if win is not None:
                out.append(('txt', win))
            else:
                conflicts += 1
                out.append(('conf', ours_l, theirs_l))
        c = max(gmax, s)
        i = j
    lines = []
    for item in out:
        if item[0] == 'base':
            lines.extend(base[item[1]:item[2]])
        elif item[0] == 'txt':
            lines.extend(item[1])
        else:
            lines.append('<<<<<<< ours')
            for ls in item[1]:
                lines.extend(ls)
            lines.append('=======')
            for ls in item[2]:
                lines.extend(ls)
            lines.append('>>>>>>> theirs')
    return '\n'.join(lines), conflicts


def _as_lines(data):
    if data is None:
        return None
    if isinstance(data, bytes):
        data = data.decode('utf-8', 'replace')
    return data.split('\n')


def merge_blob(base, ours, theirs, strategy=None):
    """Merge one file. Returns (bytes_result_or_None_when_deleted, conflicts).

    Deletion semantics are git-like: ours-deleted vs theirs-unchanged ->
    deleted; ours-deleted vs theirs-modified -> conflict (theirs kept).

    strategy (a per-call override dict on top of MERGE_STRATEGY, see
    _strategy) selects the binary double-edit winner and the ws mode:
    binary 'theirs' returns theirs with conflicts 0 (no marker), while
    'ours'/'conflict' keep ours and flag n=1; ws 'off' disables the
    whitespace auto-resolution path so overlapping whitespace-only edits
    emit real conflict markers. Defaults reproduce prior behaviour.
    """
    if ours == theirs:
        return (ours if ours is not None else None), 0
    if base == ours:
        return (theirs if theirs is not None else None), 0
    if base == theirs:
        return (ours if ours is not None else None), 0
    if ours is None:  # deleted by ours
        if theirs == base:
            return None, 0  # both sides agree on deletion
        return (theirs if theirs is not None else None), 1  # del vs mod
    if theirs is None:  # deleted by theirs
        if ours == base:
            return None, 0
        return ours, 1
    if base is None:  # added by both
        bl, _ = merge_text(None, _as_lines(ours), _as_lines(theirs))
        return bl.encode('utf-8'), 1
    # both modified
    st = _strategy(strategy)
    if b'\x00' in base or b'\x00' in ours or b'\x00' in theirs:
        if st['binary'] == 'theirs':
            return theirs, 0  # binary double-edit: take theirs cleanly
        return ours, 1  # 'ours'/'conflict': keep ours, flag conflict
    text, cf = merge_text(_as_lines(base), _as_lines(ours),
                          _as_lines(theirs), ws_auto=(st['ws'] == 'auto'))
    return text.encode('utf-8'), cf


def detect_renames(base, side):
    """Detect renames base -> side as {old_rel: new_rel}.

    - exact pass: base file x deleted on side whose bytes equal a new side
      file y (capped at _MAX_RENAMES pairs, y not in base).
    - fuzzy pass (x >= _FUZZY_MIN_BYTES, still unmapped): best unused new side
      file y with SequenceMatcher text ratio >= 0.6 over decoded lines and a
      byte-length ratio within [0.5, 2.0].
    One-to-one: a target y maps at most one source x and vice versa."""
    base = base or {}
    side = side or {}
    deleted = sorted(x for x in base if x not in side)
    added = sorted(y for y in side if y not in base)
    mapping = {}
    used = set()
    # ---- exact pass: byte-identical moved files ----
    by_content = {}
    for y in added:
        by_content.setdefault(side[y], []).append(y)
    for x in deleted:
        if len(mapping) >= _MAX_RENAMES:
            break
        for y in by_content.get(base[x], ()):
            if y not in used:
                mapping[x] = y
                used.add(y)
                break
    # ---- fuzzy pass: renamed with light edits ----
    if len(mapping) < _MAX_RENAMES:
        rem = [(y, side[y], side[y].decode('utf-8', 'replace'))
               for y in added if y not in used]
        for x in deleted:
            if x in mapping or len(base[x]) < _FUZZY_MIN_BYTES:
                continue
            if len(mapping) >= _MAX_RENAMES:
                break
            bx = base[x]
            blen = len(bx)
            bx_text = bx.decode('utf-8', 'replace').splitlines()
            best_y, best_ratio = None, 0.0
            for y, sy, sy_text in rem:
                if not (_FUZZY_LEN[0] <= (len(sy) / blen if blen else 0.0)
                        <= _FUZZY_LEN[1]):
                    continue
                sm = difflib.SequenceMatcher(None, bx_text,
                                             sy_text.splitlines(),
                                             autojunk=False)
                if sm.real_quick_ratio() < _FUZZY_RATIO:
                    continue
                if sm.quick_ratio() < _FUZZY_RATIO:
                    continue
                ratio = sm.ratio()
                if ratio >= _FUZZY_RATIO and ratio > best_ratio:
                    best_ratio, best_y = ratio, y
            if best_y is not None:
                mapping[x] = best_y
                rem = [(y, sy, sy_text) for (y, sy, sy_text) in rem
                       if y != best_y]
    return mapping


# module-level alias so the merge_trees keyword 'detect_renames' (a bool)
# does not shadow the function of the same name inside merge_trees
_detect_renames = detect_renames


def merge_trees(base_files, ours_files, theirs_files, detect_renames=True,
                rename_info=None, strategy=None):
    """Merge three {rel: bytes} trees. Returns (merged, conflicts).
    conflicts: list of {path, n}; n>0 marker/delete-modify/both-added cases,
    plus {path, kind: 'rename-rename', n: 1} entries when both sides renamed
    the same file to different targets and at least one side changed the
    moved file's content vs base (both moved copies are kept in merged).

    strategy is a per-call override dict on top of MERGE_STRATEGY (see
    _strategy) controlling binary, ws and rename. strategy rename=False
    disables rename detection (plain per-path delete+add semantics) even
    when the detect_renames flag is True.

    Rename detection (base -> ours and base -> theirs) is applied only when
    the other side did not modify the original file (absent or byte-equal to
    base) or renamed it to the same target; the moved source x is then dropped
    from both sides (deletion by agreement) and y merges by normal per-path
    rules. When the other side MODIFIED x the rename is skipped and the
    original delete/modify semantics stay (conflict at x, y is a plain
    addition), keeping ConflictSession's recomputation consistent.

    rename_info, when a dict is passed, is filled in place with
    {'renames': [(old, new), ...] (accepted, sorted by old path),
     'skipped': [old, ...] (detected but rejected because the other side
                           modified x or moved it to a different target)}.
    """
    base_files = base_files or {}
    ours_files = ours_files or {}
    theirs_files = theirs_files or {}
    st = _strategy(strategy)
    do_renames = detect_renames and st['rename']
    ro = _detect_renames(base_files, ours_files) if do_renames else {}
    rt = _detect_renames(base_files, theirs_files) if do_renames else {}
    renames = []
    skipped = []
    rename_rename = []
    for x in sorted(set(ro) | set(rt)):
        same_both = x in ro and x in rt
        if same_both and ro[x] == rt[x]:
            renames.append((x, ro[x]))
        elif same_both:
            # ours moved x -> y, theirs x -> z with y != z: rename/rename.
            # With at least one side changing the moved content vs base,
            # report one conflict and keep both moved copies in merged; a
            # pure double move keeps both copies silently (each side's new
            # file merges uncontested and the twice-deleted source drops).
            y, z = ro[x], rt[x]
            bx = base_files.get(x)
            ours_edit = (ours_files.get(y) is not None
                         and ours_files.get(y) != bx)
            theirs_edit = (theirs_files.get(z) is not None
                           and theirs_files.get(z) != bx)
            skipped.append(x)
            if ours_edit or theirs_edit:
                rename_rename.append((x, y, z))
        elif x in ro:
            tx = theirs_files.get(x)
            if tx is None or tx == base_files.get(x):
                renames.append((x, ro[x]))
            else:
                skipped.append(x)  # other side modified x -> keep conflict
        else:
            ox = ours_files.get(x)
            if ox is None or ox == base_files.get(x):
                renames.append((x, rt[x]))
            else:
                skipped.append(x)
    renames.sort()
    skipped.sort()
    # effective trees: an accepted rename's source was deleted by the mover
    # and is untouched (or equally removed) on the other side -> drop by
    # agreement, then let the normal per-path merge combine the target.
    ours_eff = dict(ours_files)
    theirs_eff = dict(theirs_files)
    for x, _y in renames:
        ours_eff.pop(x, None)
        theirs_eff.pop(x, None)
    paths = set(base_files) | set(ours_eff) | set(theirs_eff)
    merged = {}
    conflicts = []
    for p in sorted(paths):
        b = base_files.get(p)
        o = ours_eff.get(p)
        t = theirs_eff.get(p)
        data, cf = merge_blob(b, o, t, strategy=st)
        if data is None:
            continue  # deleted
        merged[p] = data
        if cf:
            conflicts.append({'path': p, 'n': cf})
    for x, _y, _z in sorted(rename_rename):
        conflicts.append({'path': x, 'kind': 'rename-rename', 'n': 1})
    if rename_info is not None:
        rename_info['renames'] = renames
        rename_info['skipped'] = skipped
    return merged, conflicts