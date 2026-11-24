# conflicts: interactive per-path resolution on top of Mirror.merge_pull
# (git-like conflict surface: list/show/resolve each file, finish with a
#  resolution commit whose parents are the ORIGINAL two heads).
from __future__ import annotations

from ._util import (read_json, write_json, snapshot_files, now_iso,
                    safe_join)
from .repo import Repo
from .merge3 import merge_blob

_VIEW_LIMIT = 4000
_MARKERS = (b'<<<<<<< ours', b'=======', b'>>>>>>> theirs')


def _ancestors(repo: Repo, cid, limit=200):
    """All ancestors of cid (incl cid) in the exact DFS order Mirror uses."""
    seen = set()
    stack = [cid] if cid else []
    while stack and len(seen) < limit:
        cur = stack.pop()
        if not cur or cur in seen:
            continue
        seen.add(cur)
        stack.extend(repo.parents_of(cur))
    return seen


def _common_base(repo: Repo, a, b):
    """First ancestor of a (in Mirror's order) that is also an ancestor of b."""
    a_anc = _ancestors(repo, a)
    b_anc = set(_ancestors(repo, b))
    for cid in a_anc:
        if cid in b_anc:
            return cid
    return None


def _conflict_kind(base, ours, theirs):
    """Classify a triple of blob bytes.

    Recomputes exactly what merge_blob decides (so the returned path set
    matches Mirror.merge_pull). Returns (kind, n_markers) for a conflict or
    None when merge_blob resolves cleanly."""
    _, cf = merge_blob(base, ours, theirs)
    if not cf:
        return None
    if ours is None or theirs is None:
        kind = 'delete-modify'
    elif base is None:
        kind = 'both-added'
    elif b'\x00' in base or b'\x00' in ours or b'\x00' in theirs:
        kind = 'binary'
    else:
        kind = 'text'
    return kind, cf


def _view(data):
    """bytes -> utf-8 (errors=replace) text, truncated to _VIEW_LIMIT."""
    if data is None:
        return None, False
    text = data.decode('utf-8', 'replace')
    if len(text) > _VIEW_LIMIT:
        return text[:_VIEW_LIMIT], True
    return text, False


class ConflictSession:
    """Resolve one merge commit path by path.

    Wraps the merge commit created by Mirror.merge_pull: first parent is the
    local ('ours') head, second parent the pulled ('theirs') head, base is
    their common ancestor. The work tree already holds the merged tree (text
    conflicts carry <<<<<<< / ======= / >>>>>>> markers). resolve() rewrites a
    path in the work tree and records the choice in a session journal at
    <repo>/.pc/resolve_<merge_cid>.json; finish() snapshots the work tree
    into a fresh commit with parents [ours, theirs] and checks it out,
    superseding the merge commit."""

    def __init__(self, repo: Repo, merge_cid=None):
        self.repo = repo
        self.merge_cid = merge_cid or repo.head_id()
        if not self.merge_cid:
            raise ValueError('repo has no commit to resolve')
        parents = repo.parents_of(self.merge_cid)
        if len(parents) < 2:
            raise ValueError('not a merge commit: %s' % self.merge_cid)
        self.p1 = parents[0]  # ours (local head at merge time)
        self.p2 = parents[1]  # theirs (pulled head)
        self.base_id = _common_base(repo, self.p1, self.p2)
        self._tb = self._t1 = self._t2 = None
        self._journal = repo.pc / ('resolve_%s.json' % self.merge_cid)
        self._entries = dict(read_json(self._journal, {}).get('entries', {}))

    @classmethod
    def open(cls, repo: Repo, merge_cid=None):
        """Resume a session; a leftover journal is loaded so paths already
        resolved stay resolved (fresh object, same durable state)."""
        return cls(repo, merge_cid)

    # ------------------------------------------------------------- trees --
    def _trees(self):
        if self._t1 is None:
            self._t1 = self.repo.tree(self.p1)      # ours
            self._t2 = self.repo.tree(self.p2)      # theirs
            self._tb = self.repo.tree(self.base_id) if self.base_id else {}
        return self._tb, self._t1, self._t2

    def _conflicts(self):
        base, ours, theirs = self._trees()
        out = []
        for p in sorted(set(base) | set(ours) | set(theirs)):
            c = _conflict_kind(base.get(p), ours.get(p), theirs.get(p))
            if c is not None:
                out.append({'path': p, 'kind': c[0], 'n_markers': c[1]})
        return out

    # ------------------------------------------------------------ surface --
    def list_conflicts(self):
        """Conflicted paths (same set merge_pull reported) with kind and the
        number of marker blocks (1 for delete-modify/binary/both-added)."""
        return self._conflicts()

    def show(self, path):
        """All sides of one conflict: base/ours/theirs blobs plus the current
        work tree text, each truncated to _VIEW_LIMIT chars (see 'truncated')."""
        base, ours, theirs = self._trees()
        entry = next((c for c in self._conflicts() if c['path'] == path), None)
        if entry is None:
            raise ValueError('not a conflicting path: %s' % path)
        out = {'path': path, 'kind': entry['kind'], 'truncated': []}
        for key, raw in (('base', base.get(path)), ('ours', ours.get(path)),
                         ('theirs', theirs.get(path))):
            txt, cut = _view(raw)
            out[key] = txt
            if cut:
                out['truncated'].append(key)
        p = safe_join(self.repo.work, path)
        wt = p.read_bytes() if p.is_file() else b''
        txt, cut = _view(wt)
        out['worktree'] = txt if txt is not None else ''
        if cut:
            out['truncated'].append('worktree')
        return out

    def resolve(self, path, choice, text=None):
        """Write the winner for path into the work tree.

        choice ours|theirs|base pick the corresponding side of the merge
        (None -> file deleted); manual writes text verbatim. Records the
        choice in the journal and returns {'path', 'resolved_to'}."""
        if choice not in ('ours', 'theirs', 'base', 'manual'):
            raise ValueError("choice must be one of ours|theirs|base|manual")
        base, ours, theirs = self._trees()
        if choice == 'manual':
            if text is None:
                raise ValueError('manual resolution requires text=')
            data = text.encode('utf-8') if isinstance(text, str) else bytes(text)
        else:
            src = {'ours': ours, 'theirs': theirs, 'base': base}[choice]
            data = src.get(path)  # None -> that side is absent -> delete
        self._write_work(path, data)
        self._entries[path] = {'choice': choice, 'ts': now_iso()}
        self._save()
        return {'path': path, 'resolved_to': choice}

    def unresolved(self):
        """Paths still needing resolution: journal entries unioned with a work
        tree marker check (a journaled path whose file again carries markers
        is not considered resolved)."""
        out = []
        for c in self.list_conflicts():
            rec = self._entries.get(c['path'])
            if rec is not None and not self._has_markers(c['path']):
                continue
            out.append(c['path'])
        return out

    def finish(self, message='resolve merge conflicts', author='papercrane'):
        """Commit the whole work tree with the ORIGINAL two parents (the merge
        commit is superseded), check the new commit out and drop the journal.
        Returns the resolution cid."""
        files = snapshot_files(self.repo.work, skip=('.pc',))
        cid = self.repo.commit_tree(files, message, parents=[self.p1, self.p2],
                                    author=author)
        self.repo.checkout(cid)
        self._remove_journal()
        return cid

    # ------------------------------------------------------------ helpers --
    def _write_work(self, path, data):
        p = safe_join(self.repo.work, path)
        if data is None:
            if p.is_file():
                p.unlink()
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def _has_markers(self, path):
        p = safe_join(self.repo.work, path)
        if not p.is_file():
            return False
        lines = p.read_bytes().split(b'\n')
        return any(line in _MARKERS for line in lines)

    def _save(self):
        write_json(self._journal,
                   {'merge_cid': self.merge_cid,
                    'parents': [self.p1, self.p2],
                    'entries': self._entries})

    def _remove_journal(self):
        if self._journal.exists():
            self._journal.unlink()
