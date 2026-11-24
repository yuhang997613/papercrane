# git-like repository + file management (self-contained)
from __future__ import annotations
import json
from pathlib import Path
from ._util import (safe_join, sha256s, sha256_bytes, snapshot_files,
                    file_hashes, write_json, read_json, now_iso)
from .fs import FS


class Repo:
    """A git-flavoured repo: working tree at <root>/work, meta under .pc.
    Commands: init/status/add/commit/log/branch/checkout-branch/checkout.
    File management is provided by .fs (linux-style ops on the tree)."""

    class Error(Exception):
        pass

    def __init__(self, root, create=True, sec=None, subject=None):
        self.root = Path(root)
        self.work = self.root / 'work'
        self.pc = self.root / '.pc'
        self._sec = sec
        self._subject = subject
        if create and not (self.pc / 'HEAD').exists():
            self._init_meta()

    def _g(self, right):
        if self._sec is not None and self._subject is not None:
            self._sec.guard(self._subject, 'repo', str(self.root.name),
                            right, action='repo.' + right.lower())

    # -- meta --
    def _init_meta(self):
        for d in (self.work, self.pc / 'objects', self.pc / 'refs' / 'heads'):
            d.mkdir(parents=True, exist_ok=True)
        write_json(self.pc / 'HEAD', {'branch': 'master'})
        write_json(self.pc / 'refs' / 'heads' / 'master', {'id': None})
        write_json(self.pc / 'index.json', {'staged': [], 'unstaged': {}})
        write_json(self.pc / 'log.json', [])

    @property
    def fs(self):
        return FS(self.work, sec=self._sec, subject=self._subject)

    def _head_branch(self):
        return read_json(self.pc / 'HEAD', {}).get('branch', 'master')

    def _branch_ref(self, branch=None):
        return self.pc / 'refs' / 'heads' / (branch or self._head_branch())

    def head_id(self):
        ref = self._branch_ref()
        return read_json(ref, {}).get('id')

    def _commit_dir(self, cid):
        return self.pc / 'objects' / cid

    # -- git-like ops --
    def status(self):
        self._g('READ')
        staged = read_json(self.pc / 'index.json', {}).get('staged', [])
        head = self.head_id()
        base = {}
        if head:
            base = read_json(self._commit_dir(head) / 'manifest.json', {})
        cur = file_hashes(self.work)
        changed = []
        for rel, h in sorted(cur.items()):
            if base.get(rel) != h:
                changed.append(rel)
        for rel in sorted(set(base) - set(cur)):
            changed.append(rel + ' (deleted)')
        return {'branch': self._head_branch(), 'head': head,
                'staged': staged, 'changed': changed}

    def add(self, *paths):
        if not paths:
            paths = ('.',)
        idx = read_json(self.pc / 'index.json', {})
        staged = set(idx.get('staged', []))
        all_files = file_hashes(self.work)
        for pat in paths:
            if pat == '.':
                staged |= set(all_files.keys())
            else:
                p = safe_join(self.work, pat)
                if p.is_file():
                    staged.add(p.relative_to(self.work).as_posix())
                else:
                    raise Repo.Error('not a file: ' + str(pat))
        idx['staged'] = sorted(staged)
        write_json(self.pc / 'index.json', idx)
        return len(idx['staged'])

    def commit(self, message, author='papercrane'):
        self._g('WRITE')
        idx = read_json(self.pc / 'index.json', {})
        staged = set(idx.get('staged', []))
        if not staged:
            staged = set(file_hashes(self.work).keys())
        files = {}
        for rel in sorted(staged):
            f = safe_join(self.work, rel)
            if f.is_file():
                files[rel] = f.read_bytes()
        parent = self.head_id()
        import time as _t
        cid = sha256s(json.dumps({'msg': message, 'parent': parent},
                                 sort_keys=True) + str(_t.time_ns()))
        cdir = self._commit_dir(cid)
        cdir.mkdir(parents=True, exist_ok=True)
        manifest = {}
        for rel, data in files.items():
            manifest[rel] = sha256s(data.decode('utf-8', 'replace'))
            f = cdir / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        write_json(cdir / 'manifest.json', manifest)
        write_json(cdir / 'commit.json',
                   {'id': cid, 'message': message, 'author': author,
                    'ts': now_iso(), 'parent': parent,
                    'files': sorted(files.keys())})
        write_json(self._branch_ref(), {'id': cid})
        idx['staged'] = []
        write_json(self.pc / 'index.json', idx)
        log = read_json(self.pc / 'log.json', [])
        log.append({'id': cid, 'message': message, 'author': author,
                    'ts': now_iso(), 'branch': self._head_branch()})
        write_json(self.pc / 'log.json', log)
        return cid

    def log(self, limit=20):
        return read_json(self.pc / 'log.json', [])[-limit:][::-1]

    def parents_of(self, cid):
        """Direct parents of a commit (single or merge)."""
        meta = read_json(self._commit_dir(cid) / 'commit.json', {})
        p = meta.get('parent')
        if p is None:
            return []
        return p if isinstance(p, list) else [p]

    def tree(self, cid):
        """rel -> bytes snapshot stored in commit cid."""
        cdir = self._commit_dir(cid)
        if not cdir.exists():
            raise Repo.Error('no commit: ' + cid)
        files = {}
        for f in sorted(cdir.rglob('*')):
            if f.is_file() and f.name not in ('manifest.json', 'commit.json'):
                files[f.relative_to(cdir).as_posix()] = f.read_bytes()
        return files

    def commit_tree(self, files, message, parents, author='papercrane'):
        """Create an explicit commit from a full tree (used by three-way merge)."""
        self._g('WRITE')
        import time as _t
        cid = sha256s(json.dumps({'msg': message, 'parents': parents},
                                 sort_keys=True) + str(_t.time_ns()))
        cdir = self._commit_dir(cid)
        cdir.mkdir(parents=True, exist_ok=True)
        manifest = {}
        for rel, data in sorted(files.items()):
            manifest[rel] = sha256_bytes(data)
            f = cdir / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        write_json(cdir / 'manifest.json', manifest)
        write_json(cdir / 'commit.json',
                   {'id': cid, 'message': message, 'author': author,
                    'ts': now_iso(), 'parent': list(parents),
                    'files': sorted(files.keys())})
        write_json(self._branch_ref(), {'id': cid})
        idx = read_json(self.pc / 'index.json', {})
        idx['staged'] = []
        write_json(self.pc / 'index.json', idx)
        log = read_json(self.pc / 'log.json', [])
        log.append({'id': cid, 'message': message, 'author': author,
                    'ts': now_iso(), 'branch': self._head_branch()})
        write_json(self.pc / 'log.json', log)
        return cid

    def branch(self, name=None):
        self._g('READ')
        heads = sorted(p.stem for p in (self.pc / 'refs' / 'heads').glob('*'))
        if name is None:
            return heads
        if name not in heads:
            write_json(self._branch_ref(name), {'id': self.head_id()})
            heads.append(name)
        return sorted(heads)

    def checkout_branch(self, name, sync_worktree=False, force=False):
        """Switch HEAD to `name`.

        Default (sync_worktree=False) is the historical behaviour: only the
        ref moves, the worktree is left alone. That is a trap for callers who
        expect `git checkout <branch>` semantics - switching back to a branch
        does NOT undo the work done on another branch.

        sync_worktree=True restores the worktree from that branch's tip
        (via checkout()), so switching branches really does change the files.
        Because checkout() clears the worktree, this refuses to run when there
        are uncommitted changes unless force=True (which discards them).

        Returns the branch name, or (name, restored_commit_id) when synced.
        """
        self._g('WRITE')
        if name not in self.branch():
            raise Repo.Error('no branch: ' + name)
        if not sync_worktree:
            write_json(self.pc / 'HEAD', {'branch': name})
            return name
        tip = read_json(self._branch_ref(name), {}).get('id')
        write_json(self.pc / 'HEAD', {'branch': name})
        if tip is None:
            return (name, None)
        changed = self.status().get('changed') or []
        if changed and not force:
            raise Repo.Error('refusing to sync worktree: %d uncommitted '
                             'change(s); commit them or pass force=True'
                             % len(changed))
        cid = self.checkout(tip)
        return (name, cid)

    def checkout(self, cid):
        self._g('WRITE')
        cdir = self._commit_dir(cid)
        if not cdir.exists():
            raise Repo.Error('no commit: ' + cid)
        import shutil
        for f in list(self.work.glob('*')):
            if f.is_dir():
                shutil.rmtree(f)
            else:
                f.unlink()
        man = read_json(cdir / 'manifest.json', {})
        for rel in sorted(man.keys()):
            f = safe_join(self.work, rel)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes((cdir / rel).read_bytes())
        write_json(self._branch_ref(), {'id': cid})
        log = read_json(self.pc / 'log.json', [])
        if not any(e.get('id') == cid for e in log):
            log.append({'id': cid, 'message': 'checkout',
                        'author': 'papercrane', 'ts': now_iso(),
                        'branch': self._head_branch()})
            write_json(self.pc / 'log.json', log)
        return cid

    def snapshot(self):
        return {'head': self.head_id(),
                'files': {r: b for r, b in snapshot_files(self.work).items()}}
