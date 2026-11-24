# Linux-like filesystem view over a directory tree
from __future__ import annotations
import fnmatch
import shutil
from pathlib import Path
from ._util import safe_join


class FS:
    """Minimal linux-style file management on a rooted tree (mkdir/touch/
    write/read/ls/cat/tree/rm/mv/cp/find/stat).

    When sec (a SecKernel) and subject (an AccessToken) are bound, every
    operation is checked by the security reference monitor (NT file-object
    analogue); ownerless first-touch objects get the caller as owner."""

    class Error(Exception):
        pass

    def __init__(self, root, sec=None, subject=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._sec = sec
        self._subject = subject

    def _g(self, right, rel):
        if self._sec is not None and self._subject is not None:
            try:
                self._sec.guard(self._subject, 'file', str(rel), right,
                                action='fs.' + right.lower())
            except Exception as e:
                raise FS.Error('access denied: %s (%s)' % (rel, e))

    def _p(self, rel):
        try:
            return safe_join(self.root, rel)
        except ValueError as e:
            raise FS.Error(str(e))

    def exists(self, rel):
        return self._p(rel).exists()

    def is_dir(self, rel):
        return self._p(rel).is_dir()

    def mkdir(self, rel, parents=True):
        self._g('WRITE', rel)
        p = self._p(rel)
        p.mkdir(parents=parents, exist_ok=True)
        return rel

    def touch(self, rel):
        self._g('WRITE', rel)
        p = self._p(rel)
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        return rel

    def write(self, rel, text):
        self._g('WRITE', rel)
        p = self._p(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return len(text)

    def read(self, rel):
        self._g('READ', rel)
        p = self._p(rel)
        if not p.is_file():
            raise FS.Error("not a file: " + str(rel))
        return p.read_text(encoding="utf-8")

    def ls(self, rel="."):
        self._g('READ', rel)
        p = self._p(rel)
        if not p.is_dir():
            raise FS.Error("not a dir: " + str(rel))
        return sorted([e.name + ("/" if e.is_dir() else "") for e in p.iterdir()])

    def tree(self, rel=".", limit=200):
        rows = []
        p = self._p(rel)
        for f in sorted(p.rglob("*")):
            rows.append(f.relative_to(p).as_posix() +
                        ("/" if f.is_dir() else ""))
            if len(rows) >= limit:
                rows.append("...")
                break
        return rows

    def find(self, pattern, rel="."):
        p = self._p(rel)
        out = []
        for f in sorted(p.rglob("*")):
            if f.is_file() and fnmatch.fnmatch(f.name, pattern):
                out.append(f.relative_to(self.root).as_posix())
        return out

    def rm(self, rel, recursive=False):
        self._g('DELETE', rel)
        p = self._p(rel)
        if p.is_dir() and not recursive:
            raise FS.Error("is a dir (use recursive=True): " + str(rel))
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
        else:
            raise FS.Error("no such path: " + str(rel))
        return rel

    def mv(self, src, dst):
        self._g('READ', src)
        self._g('WRITE', dst)
        s, d = self._p(src), self._p(dst)
        if not s.exists():
            raise FS.Error("no such path: " + str(src))
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(s), str(d))
        return dst

    def cp(self, src, dst):
        self._g('READ', src)
        self._g('WRITE', dst)
        s, d = self._p(src), self._p(dst)
        if not s.exists():
            raise FS.Error("no such path: " + str(src))
        d.parent.mkdir(parents=True, exist_ok=True)
        if s.is_dir():
            shutil.copytree(s, d, dirs_exist_ok=True)
        else:
            shutil.copy2(s, d)
        return dst

    def stat(self, rel):
        self._g('READ', rel)
        p = self._p(rel)
        if not p.exists():
            raise FS.Error("no such path: " + str(rel))
        return {"path": rel, "is_dir": p.is_dir(),
                "size": p.stat().st_size if p.is_file() else None}
