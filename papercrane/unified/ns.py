# ns.py - linux-style namespace over the papercrane.unified manager
# Mounts: /etc/papercrane /var/log /srv/repos /srv/images /run
#         /dev/queues /dev/channels /proc /home  (ops: ls/tree/cat/tail/stat)
from __future__ import annotations
import json


class NamespaceError(Exception):
    pass


class _Node:
    """One resolved namespace entry."""

    def __init__(self, kind, path, text=None, stat=None, child_names=None):
        self.kind = kind  # 'dir' | 'file' | 'proc' | 'dev'
        self.path = path
        self._text = text
        self._stat = stat or {}
        self._children = child_names or []

    def text(self):
        if callable(self._text):
            self._text = self._text()
        if self._text is None:
            raise NamespaceError('not readable: ' + self.path)
        return self._text if isinstance(self._text, str) else str(self._text)

    def children(self):
        return list(self._children)

    def to_stat(self):
        return {'type': self.kind, 'path': self.path, **self._stat}

    def __repr__(self):
        return '<' + self.kind + ' ' + self.path + '>'


class Namespace:
    """Linux-style virtual namespace over a papercrane Manager."""

    def __init__(self, manager):
        self.mgr = manager
        self.mounts = {
            '/etc/papercrane': 'kernel configuration (policy/accounts/keys)',
            '/var/log': 'audit and queue trails',
            '/srv/repos': 'managed repositories',
            '/srv/images': 'image registry',
            '/run': 'scheduler + daemon runtime state',
            '/dev': 'queues and quantum channels',
            '/proc': 'dynamic kernel information',
            '/home': 'per-user habit profiles',
        }

    # ------------------------------------------------------------ resolution
    def resolve(self, path):
        """Resolve a linux path to a _Node (or raise)."""
        if not isinstance(path, str) or not path.startswith('/'):
            raise NamespaceError('paths must start with / : %r' % path)
        if path == '/':
            return _Node('dir', '/', child_names=sorted(self.mounts))
        matched = [m for m in self.mounts
                   if path == m or path.startswith(m + '/')]
        if not matched:
            raise NamespaceError('no such mount for: ' + path)
        head = max(matched, key=len)
        rest = [p for p in path[len(head):].split('/') if p]
        fn = getattr(self, '_' + head.strip('/').replace('/', '_'))
        return fn(rest)

    # ------------------------------------------------------------------ etc
    def _etc_papercrane(self, rest):
        sec = self.mgr.sec
        if not rest:
            names = ['policy.json', 'accounts.json', 'keys']
            return _Node('dir', '/etc/papercrane', child_names=names)
        name = rest[0]
        if len(rest) == 1 and name == 'policy.json':
            return _Node('file', '/etc/papercrane/policy.json',
                         text=lambda: json.dumps(sec.policy(),
                                                  ensure_ascii=False, indent=1))
        if len(rest) == 1 and name == 'accounts.json':
            return _Node('file', '/etc/papercrane/accounts.json',
                         text=lambda: json.dumps(
                             self._read_json(sec.root / 'accounts.json'),
                             ensure_ascii=False, indent=1))
        if len(rest) == 1 and name == 'keys':
            kd = self.mgr.queues_root / 'keys'
            names = sorted(p.name for p in kd.glob('*')) if kd.exists() else []
            return _Node('dir', '/etc/papercrane/keys', child_names=names)
        if len(rest) == 2 and rest[0] == 'keys':
            kf = self.mgr.queues_root / 'keys' / rest[1]
            if kf.exists() and kf.is_file():
                return _Node('file', '/etc/papercrane/keys/' + rest[1],
                             text='[binary key %d bytes]' % kf.stat().st_size,
                             stat={'size': kf.stat().st_size})
        raise NamespaceError('no such path under /etc/papercrane')

    # ------------------------------------------------------------------ var
    def _var_log(self, rest):
        if not rest:
            names = []
            sec = self.mgr.sec
            if (sec.root / 'audit.jsonl').exists():
                names.append('audit.jsonl')
            for f in sorted(self.mgr.queues_root.glob('*.jsonl')):
                names.append(f.name)
            return _Node('dir', '/var/log', child_names=names)
        f = self._var_log_file(rest[0])
        if f is None:
            raise NamespaceError('no such log: ' + rest[0])
        return _Node('file', '/var/log/' + rest[0],
                     text=self._tail_of(f, 5000))

    def _var_log_file(self, name):
        if name == 'audit.jsonl':
            f = self.mgr.sec.root / 'audit.jsonl'
            return f if f.exists() else None
        f = self.mgr.queues_root / name
        return f if f.exists() else None

    def _tail_of(self, f, max_chars):
        def _rd():
            try:
                txt = f.read_text(encoding='utf-8', errors='replace')
                return txt[-max_chars:]
            except Exception as e:
                return '[unreadable: %s]' % e
        return _rd

    # ------------------------------------------------------------------ srv
    def _srv_repos(self, rest):
        base = self.mgr.repos_root
        if not rest:
            names = sorted(p.name for p in base.iterdir()
                           if p.is_dir()) if base.exists() else []
            return _Node('dir', '/srv/repos', child_names=names)
        name = rest[0]
        rp = base / name
        if not rp.exists():
            raise NamespaceError('no such repo: ' + name)
        if len(rest) == 1:
            return _Node('file', '/srv/repos/' + name,
                         text=lambda: self._repo_status(name))
        rel = '/'.join(rest[1:])
        real = (rp / 'work' / rel).resolve()
        if not str(real).startswith(str((rp / 'work').resolve())):
            raise NamespaceError('escape denied: ' + rel)
        if real.is_dir():
            return _Node('dir', '/srv/repos/' + name + '/' + rel,
                         child_names=sorted(p.name for p in real.iterdir()))
        if real.is_file():
            return _Node('file', '/srv/repos/' + name + '/' + rel,
                         text=lambda: real.read_text(
                             encoding='utf-8', errors='replace'))
        raise NamespaceError('no such path in repo ' + name)

    def _srv_images(self, rest):
        reg_root = self.mgr.images_root / 'images'
        if not rest:
            names = sorted(p.stem for p in reg_root.glob('*.json'))
            return _Node('dir', '/srv/images', child_names=names)
        f = reg_root / (rest[0] + '.json')
        if not f.exists():
            raise NamespaceError('no such image: ' + rest[0])
        if len(rest) == 1:
            return _Node('file', '/srv/images/' + rest[0],
                         text=lambda: self._read_json_text(f))
        if len(rest) == 2 and rest[1] == 'runs':
            sub = rest[0].split('@')[0]
            rd = self.mgr.images_root / 'runs' / sub
            if rd.exists():
                return _Node('dir', '/srv/images/' + rest[0] + '/runs',
                             child_names=sorted(p.name for p in rd.iterdir()))
        if len(rest) == 3 and rest[1] == 'runs':
            sub = rest[0].split('@')[0]
            lf2 = self.mgr.images_root / 'runs' / sub / (rest[2] + '.log')
            if lf2.exists():
                return _Node('file', '/srv/images/' + rest[0] + '/runs/'
                             + rest[2], text=self._tail_of(lf2, 4000))
        raise NamespaceError('no such path under /srv/images')

    def _repo_status(self, name):
        try:
            r = self.mgr.repo(name, create=False)
            return json.dumps(r.status(), ensure_ascii=False, indent=1)
        except Exception as e:
            return '[repo status error: %s]' % e

    # ------------------------------------------------------------------ dev
    def _dev(self, rest):
        if not rest:
            return _Node('dir', '/dev', child_names=['queues', 'channels'])
        if rest[0] == 'queues':
            if len(rest) == 1:
                return _Node('dir', '/dev/queues',
                             child_names=self._queue_names())
            return _Node('dev', '/dev/queues/' + rest[1],
                         text=lambda: json.dumps(
                             self.mgr.queue(rest[1]).stats(),
                             ensure_ascii=False))
        if rest[0] == 'channels':
            if len(rest) == 1:
                return _Node('dir', '/dev/channels',
                             child_names=self._channel_names())
            return _Node('dev', '/dev/channels/' + rest[1],
                         text=lambda: json.dumps(
                             self.mgr.channel(rest[1]).stats(),
                             ensure_ascii=False))
        raise NamespaceError('no such path under /dev')

    def _queue_names(self):
        out = set()
        qd = self.mgr.queues_root / 'fq'
        if qd.exists():
            out.update(p.name for p in qd.iterdir() if p.is_dir())
        for f in self.mgr.queues_root.glob('*.jsonl'):
            out.add(f.stem)
        return sorted(out)

    def _channel_names(self):
        kd = self.mgr.queues_root / 'keys'
        return sorted(p.stem for p in kd.glob('*.key')) if kd.exists() else []

    # ------------------------------------------------------------------ run
    def _run(self, rest):
        if not rest:
            return _Node('dir', '/run',
                         child_names=['sched.json', 'daemons.json',
                                      'jobs.jsonl'])
        if rest[0] == 'sched.json':
            return _Node('proc', '/run/sched.json',
                         text=lambda: json.dumps(self.mgr.sched().snapshot(),
                                                  ensure_ascii=False, indent=1))
        if rest[0] == 'daemons.json':
            return _Node('proc', '/run/daemons.json',
                         text=lambda: self._daemons_json())
        if rest[0] == 'jobs.jsonl':
            f = self.mgr.root / 'sched' / 'jobs.jsonl'
            if f.exists():
                return _Node('file', '/run/jobs.jsonl',
                             text=self._tail_of(f, 8000))
            return _Node('file', '/run/jobs.jsonl', text='[no jobs yet]')
        raise NamespaceError('no such path under /run')

    def _daemons_json(self):
        f = self.mgr.root / 'sched' / 'daemons.json'
        if not f.exists():
            return '[]'
        return f.read_text(encoding='utf-8', errors='replace')

    # ----------------------------------------------------------------- proc
    def _proc(self, rest):
        if not rest:
            return _Node('dir', '/proc',
                         child_names=['version', 'sec', 'sched', 'daemons',
                                      'audit', 'habits', 'guard', 'neuro'])
        if rest[0] == 'version':
            from . import VERSION
            return _Node('file', '/proc/version',
                         text='papercrane.unified %s (linux-style ns)' % VERSION)
        if rest[0] == 'sec':
            return _Node('proc', '/proc/sec',
                         text=lambda: json.dumps(self.mgr.sec.stats(),
                                                  ensure_ascii=False, indent=1))
        if rest[0] == 'sched':
            return _Node('proc', '/proc/sched',
                         text=lambda: json.dumps(self.mgr.sched().snapshot(),
                                                  ensure_ascii=False, indent=1))
        if rest[0] == 'daemons':
            return _Node('proc', '/proc/daemons',
                         text=lambda: self._daemons_json())
        if rest[0] == 'guard':
            if len(rest) == 1:
                try:
                    ids = self.mgr.guard().list_bindings()
                    return _Node('dir', '/proc/guard', child_names=ids)
                except Exception as e:
                    return _Node('proc', '/proc/guard',
                                 text='[guard unavailable: %s]' % e)
            bid = rest[1]
            try:
                b = self.mgr.guard().status(bid)
                if b is None:
                    raise NamespaceError('no binding: ' + bid)
                return _Node('proc', '/proc/guard/' + bid,
                             text=lambda: json.dumps(b, ensure_ascii=False,
                                                      indent=1))
            except Exception as e:
                raise NamespaceError(str(e))
        if rest[0] == 'quantum':
            try:
                return _Node('proc', '/proc/quantum',
                             text=lambda: json.dumps(
                                 self.mgr.ledger().stats(),
                                 ensure_ascii=False, indent=1))
            except Exception as e:
                return _Node('proc', '/proc/quantum',
                             text='[quantum ledger unavailable: %s]' % e)
        if rest[0] == 'neuro':
            try:
                from .neuro import inventory
                return _Node('proc', '/proc/neuro',
                             text=lambda: json.dumps(inventory(),
                                                      ensure_ascii=False,
                                                      indent=1))
            except Exception as e:
                return _Node('proc', '/proc/neuro',
                             text='[neuro unavailable: %s]' % e)
        if rest[0] == 'audit':
            f = self.mgr.sec.root / 'audit.jsonl'
            if f.exists():
                return _Node('file', '/proc/audit',
                             text=self._tail_of(f, 12000))
            return _Node('file', '/proc/audit', text='[empty audit]')
        if rest[0] == 'habits':
            hd = self.mgr.root / 'habits'
            if len(rest) == 1:
                names = sorted(p.stem for p in hd.glob('*.json'))
                return _Node('dir', '/proc/habits', child_names=names)
            f = hd / (rest[1] + '.json')
            if f.exists():
                return _Node('file', '/proc/habits/' + rest[1],
                             text=lambda: f.read_text(encoding='utf-8',
                                                       errors='replace'))
            raise NamespaceError('no habit profile: ' + rest[1])
        raise NamespaceError('no such path under /proc')

    # ----------------------------------------------------------------- home
    def _home(self, rest):
        hd = self.mgr.root / 'habits'
        if not rest:
            names = sorted(p.stem for p in hd.glob('*.json')) if hd.exists() else []
            return _Node('dir', '/home', child_names=names)
        f = hd / (rest[0] + '.json')
        if f.exists() and len(rest) in (1, 2):
            return _Node('file', '/home/' + rest[0]
                         + ('/habits' if len(rest) == 2 else ''),
                         text=lambda: f.read_text(encoding='utf-8',
                                                   errors='replace'))
        raise NamespaceError('no habit profile under /home/' + rest[0])

    # ------------------------------------------------------------- linux ops
    def ls(self, path='/'):
        n = self.resolve(path)
        return sorted(n.children()) if n.kind == 'dir' else [n.path]

    def tree(self, path='/', limit=200):
        rows = []

        def walk(p):
            if len(rows) >= limit:
                rows.append('...')
                return
            n = self.resolve(p)
            if n.kind == 'dir':
                rows.append(p if p != '/' else '/')
                for c in sorted(n.children()):
                    walk(c if p == '/' else p.rstrip('/') + '/' + c)
            else:
                rows.append(p)
        walk(path)
        return rows

    def cat(self, path):
        return self.resolve(path).text()

    def tail(self, path, n=30):
        txt = self.cat(path)
        lines = txt.splitlines()
        return chr(10).join(lines[-n:])

    def stat(self, path):
        return self.resolve(path).to_stat()


    def set(self, path, text):
        """D4: allowlisted write channel (/etc/papercrane/policy.json,
        /etc/papercrane/guard-rules.json). Returns applied summary."""
        p = path.rstrip('/')
        if p == '/etc/papercrane/policy.json':
            import json as _j
            pol = _j.loads(text)
            if not isinstance(pol, dict):
                raise NamespaceError('policy must be a json object')
            self.mgr.sec.set_policy(**pol)
            return {'path': p, 'applied': 'policy', 'keys': sorted(pol)}
        if p == '/etc/papercrane/guard-rules.json':
            import json as _j2
            rules = _j2.loads(text)
            if not isinstance(rules, list):
                raise NamespaceError('rules must be a json list')
            gd = self.mgr.guard()
            for r_ in gd.rules():
                gd.rule_rm(r_.get('id'))
            n = 0
            for r_ in rules:
                if isinstance(r_, dict) and 'when' in r_ and 'then' in r_:
                    gd.rule_add(r_)
                    n += 1
            return {'path': p, 'applied': 'guard-rules', 'rules': n}
        raise NamespaceError('write not allowed: ' + path)

    def _read_json(self, f, default=None):
        try:
            return json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            return default

    def _read_json_text(self, f):
        d = self._read_json(f)
        if d is None:
            return '[unreadable json: %s]' % f.name
        return json.dumps(d, ensure_ascii=False, indent=1)