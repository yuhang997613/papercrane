# mirror: repo/registry sync between papercrane stores (git-remote-like)
from __future__ import annotations
import shutil
from pathlib import Path
from ._util import read_json, write_json
from .repo import Repo


class Mirror:
    """Push/pull repos and sync image registries between directories.

    pull_repo  fast-forwards when possible; merge_pull performs a real
    three-way merge (diff3) when histories have diverged."""

    def __init__(self, root=None):
        self.root = Path(root) if root else Path.cwd() / '.pc-mirror'
        self.root.mkdir(parents=True, exist_ok=True)

    def push_repo(self, src: Repo, remote_dir):
        """Mirror the whole commit store of src into remote_dir."""
        dst = Repo(remote_dir, create=True)
        self._sync_objects(src, dst)
        hid = dst.head_id()
        if hid:
            dst.checkout(hid)
        return hid

    def pull_repo(self, remote_dir, dst: Repo):
        """Fetch remote commit store into dst and fast-forward HEAD."""
        src = Repo(remote_dir, create=True)
        self._sync_objects(src, dst)
        hid = dst.head_id()
        if hid:
            dst.checkout(hid)
        return hid

    def _sync_objects(self, src: Repo, dst: Repo):
        """Copy commit objects + log union + refs/HEAD (no worktree touch)."""
        for cdir in sorted((src.pc / 'objects').glob('*')):
            if cdir.is_dir():
                target = dst.pc / 'objects' / cdir.name
                if not target.exists():
                    shutil.copytree(cdir, target)
        src_log = read_json(src.pc / 'log.json', [])
        dst_log = read_json(dst.pc / 'log.json', [])
        ids = {e.get('id') for e in dst_log}
        for e in src_log:
            if e.get('id') and e['id'] not in ids:
                dst_log.append(e)
                ids.add(e['id'])
        write_json(dst.pc / 'log.json', dst_log)
        for ref in sorted((src.pc / 'refs' / 'heads').glob('*')):
            shutil.copy2(ref, dst.pc / 'refs' / 'heads' / ref.name)
        write_json(dst.pc / 'HEAD', read_json(src.pc / 'HEAD', {}))

    @staticmethod
    def _ancestors(repo: Repo, cid, limit=200):
        """All ancestors of cid (including cid) walking parents."""
        seen = set()
        stack = [cid] if cid else []
        while stack and len(seen) < limit:
            cur = stack.pop()
            if not cur or cur in seen:
                continue
            seen.add(cur)
            stack.extend(repo.parents_of(cur))
        return seen

    def merge_base(self, repo_a: Repo, repo_b: Repo):
        ha, hb = repo_a.head_id(), repo_b.head_id()
        if not ha or not hb:
            return None
        a_anc = self._ancestors(repo_a, ha)
        for cid in self._ancestors(repo_b, hb):
            if cid in a_anc:
                return cid
        return None

    def merge_pull(self, remote_dir, dst: Repo, message='merge remote',
                   author='papercrane', strategy=None):
        """Sync commit store from remote_dir into dst; when both sides
        diverged, merge trees diff3-style and record a merge commit.

        Returns {'action', 'cid', 'base', 'conflicts', 'renames', 'strategy'}
        where action is 'up-to-date' | 'fast-forward' | 'merged', renames lists
        accepted [old, new] pairs detected during the merge ([] otherwise), and
        strategy echoes the strategy passed in (None when not given).

        strategy is forwarded to merge_trees and may override MERGE_STRATEGY
        (binary/ws/rename); it only affects the real three-way merge."""
        src = Repo(remote_dir, create=True)
        dh0 = dst.head_id()  # true local head BEFORE object sync touches refs
        self._sync_objects(src, dst)
        rh = src.head_id()
        ref = dst._branch_ref()
        if not rh:
            return {'action': 'up-to-date', 'cid': None, 'base': None,
                    'conflicts': [], 'renames': [], 'strategy': strategy}
        if dh0 is None or dh0 == rh:
            # empty local repo or already in sync
            hid = dst.head_id()
            if hid:
                dst.checkout(hid)
            return {'action': 'up-to-date', 'cid': hid, 'base': None,
                    'conflicts': [], 'renames': [], 'strategy': strategy}
        dh = dh0
        dh_anc = self._ancestors(dst, dh)
        if rh in dh_anc:
            # remote already inside ours: keep our head (ref was overwritten
            # by object sync, restore it and the worktree)
            write_json(ref, {'id': dh})
            dst.checkout(dh)
            return {'action': 'up-to-date', 'cid': dh, 'base': rh,
                    'conflicts': [], 'renames': [], 'strategy': strategy}
        rh_anc = self._ancestors(src, rh)
        if dh in rh_anc:
            dst.checkout(rh)  # fast-forward
            return {'action': 'fast-forward', 'cid': rh, 'base': dh,
                    'conflicts': [], 'renames': [], 'strategy': strategy}
        # real divergence -> three-way merge
        base_id = None
        for cid in self._ancestors(dst, dh):
            if cid in rh_anc:
                base_id = cid
                break
        if base_id is None:
            # unrelated histories: merge against empty base
            base_files = {}
        else:
            base_files = dst.tree(base_id)
        ours_files = dst.tree(dh)
        theirs_files = src.tree(rh)
        from .merge3 import merge_trees
        rename_info = {}
        merged, conflicts = merge_trees(base_files, ours_files, theirs_files,
                                        rename_info=rename_info,
                                        strategy=strategy)
        mc = dst.commit_tree(merged, message, parents=[dh, rh], author=author)
        dst.checkout(mc)  # materialise the merged tree
        return {'action': 'merged', 'cid': mc, 'base': base_id,
                'conflicts': conflicts,
                'renames': [list(r) for r in rename_info.get('renames') or []],
                'strategy': strategy}

    def conflict_session(self, dst: Repo, merge_cid=None):
        """Open an interactive ConflictSession over a completed merge.

        merge_cid defaults to dst's HEAD (normally the merge commit created
        by merge_pull). The session lists conflicting paths, shows base/ours/
        theirs, resolves each path (ours|theirs|base|manual) and finish()es
        with a resolution commit whose parents are the original two heads."""
        from .conflicts import ConflictSession
        return ConflictSession(dst, merge_cid)

    def sync_images(self, src_registry, dst_registry):
        """Copy every image record + run logs into dst registry."""
        from .images import ImageRegistry
        if not isinstance(dst_registry, ImageRegistry):
            dst_registry = ImageRegistry(dst_registry)
        dst = dst_registry
        n = 0
        for f in sorted((src_registry.root / 'images').glob('*.json')):
            shutil.copy2(f, dst.root / 'images' / f.name)
            n += 1
        src_runs = src_registry.root / 'runs'
        if src_runs.exists():
            shutil.copytree(src_runs, dst.root / 'runs', dirs_exist_ok=True)
        return n