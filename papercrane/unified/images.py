# docker-like images: software-level reuse + deployment (papercrane.unified)
from __future__ import annotations
import json
import subprocess
import threading
import time
from pathlib import Path
from ._util import sha256s, write_json, read_json, now_iso

IMAGE_FIELDS = ('name', 'tag', 'kind', 'cmd', 'cwd', 'timeout_s', 'expect',
                'note', 'base', 'env')


def norm_spec(spec: dict) -> dict:
    out = {k: spec.get(k) for k in IMAGE_FIELDS}
    out['name'] = str(spec.get('name', 'app'))
    out['tag'] = str(spec.get('tag', 'latest'))
    out['kind'] = str(spec.get('kind', 'cli'))
    out['cwd'] = spec.get('cwd') or '.'
    out['timeout_s'] = int(spec.get('timeout_s', 120))
    out['expect'] = list(spec.get('expect', []))
    cmd = spec.get('cmd', '')
    out['cmd'] = cmd if isinstance(cmd, list) else str(cmd)
    return out


class IMAGE:
    """A built image record (hash-addressed, docker-image-like)."""

    def __init__(self, record: dict):
        self.record = record

    @property
    def image_id(self):
        return self.record.get('image_id')

    @property
    def name(self):
        return self.record.get('name')

    @property
    def tag(self):
        return self.record.get('tag')

    @property
    def spec(self):
        return self.record.get('spec', {})

    def ref(self):
        return '%s:%s' % (self.name, self.tag)

    def to_dict(self):
        return self.record


class ImageRegistry:
    """Layout: <root>/images/<name>@<tag>.json ; <root>/runs/..."""

    def __init__(self, root, sec=None, subject=None):
        self.root = Path(root)
        self._sec = sec
        self._subject = subject
        (self.root / 'images').mkdir(parents=True, exist_ok=True)
        (self.root / 'runs').mkdir(parents=True, exist_ok=True)

    def _g(self, right, name, tag='latest'):
        if self._sec is not None and self._subject is not None:
            self._sec.guard(self._subject, 'image',
                            '%s@%s' % (name, tag), right,
                            action='image.' + right.lower())

    def _path(self, name, tag):
        return self.root / 'images' / ('%s@%s.json' % (name, tag))

    def build(self, name, spec, tag=None, base=None):
        self._g('WRITE', name, tag or spec.get('tag', 'latest'))
        spec = dict(spec)
        if tag:
            spec['tag'] = str(tag)
        if base:
            spec['base'] = str(base)
        s = norm_spec(spec)
        s['name'] = str(name)
        merged = dict(s)
        if s.get('base'):
            base_rec = self.get(s['base'], s.get('tag', 'latest'))
            if base_rec:
                bs = dict(base_rec.spec)
                for k, v in s.items():
                    if v not in (None, '', []):
                        bs[k] = v
                merged = bs
                merged['base'] = s['base']
        image_id = sha256s(json.dumps(merged, sort_keys=True))
        rec = {'image_id': image_id, 'name': str(name),
               'tag': merged['tag'], 'spec': merged,
               'created': now_iso()}
        write_json(self._path(name, merged['tag']), rec)
        return IMAGE(rec)

    def get(self, name, tag='latest'):
        rec = read_json(self._path(name, tag))
        return IMAGE(rec) if rec else None

    def list_images(self):
        out = []
        for f in sorted((self.root / 'images').glob('*.json')):
            rec = read_json(f)
            if rec:
                out.append(rec)
        return out

    def remove(self, name, tag='latest'):
        self._g('MANAGE', name, tag)
        f = self._path(name, tag)
        if f.exists():
            f.unlink()
            return True
        return False

    def inspect(self, name, tag='latest'):
        self._g('READ', name, tag)
        img = self.get(name, tag)
        if not img:
            raise KeyError('no image %s:%s' % (name, tag))
        return img.to_dict()

    def register_from_os_manifest(self, manifest_path):
        """Mirror os_app_deploy/deploy registry apps into images."""
        mp = Path(manifest_path)
        data = json.loads(mp.read_text(encoding='utf-8'))
        n = 0
        for app in data.get('apps', []):
            spec = {'name': app.get('id'), 'tag': 'os',
                    'kind': app.get('kind', 'cli'),
                    'cmd': app.get('cmd'),
                    'cwd': app.get('cwd', '.'),
                    'timeout_s': app.get('timeout_s', 120),
                    'expect': app.get('expect', []),
                    'note': app.get('note', '')}
            if app.get('heavy'):
                spec['note'] = (spec['note'] + ' [heavy]').strip()
            if app.get('optional'):
                spec['note'] = (spec['note'] + ' [optional]').strip()
            self.build(app.get('id'), spec, tag='os')
            n += 1
        return n

    def run(self, name, tag='latest', background=False, workspace=None):
        self._g('EXECUTE', name, tag)
        img = self.get(name, tag)
        if not img:
            raise KeyError('no image %s:%s' % (name, tag))
        spec = img.spec
        ws = Path(workspace) if workspace else Path.cwd()
        cmd = spec.get('cmd', '')
        shell = not isinstance(cmd, list)
        argv = cmd if not shell else str(cmd)
        cwd = Path(spec.get('cwd') or '.')
        if not cwd.is_absolute():
            cwd = (ws / cwd).resolve()
        ts = now_iso().replace(':', '-')
        rid = ts + '-' + img.image_id[:8]
        rdir = self.root / 'runs' / str(name)
        rdir.mkdir(parents=True, exist_ok=True)
        logf = rdir / (rid + '.log')
        rec = {'run_id': rid, 'image': img.ref(),
               'image_id': img.image_id, 'base': spec.get('base'),
               'started': now_iso(), 'status': 'PENDING',
               'cwd': str(cwd), 'cmd': cmd}
        write_json(rdir / (rid + '.json'), rec)
        lf = open(str(logf), 'w', encoding='utf-8')
        proc = subprocess.Popen(argv, shell=shell, stdout=lf,
                                stderr=subprocess.STDOUT, cwd=str(cwd))
        rec['pid'] = proc.pid
        write_json(rdir / (rid + '.json'), rec)

        def waiter():
            try:
                proc.wait(timeout=int(spec.get('timeout_s', 120)))
                code = proc.returncode
            except subprocess.TimeoutExpired:
                proc.kill()
                code = 'TIMEOUT'
            out = ''
            try:
                out = logf.read_text(encoding='utf-8', errors='replace')
            except Exception:
                pass
            marks = [m for m in spec.get('expect', []) if m in out]
            ok = (code == 0) and (len(marks) == len(spec.get('expect', [])))
            rec.update({'finished': now_iso(), 'exit': code,
                        'status': 'DEPLOYED' if ok else 'FAILED',
                        'markers': marks})
            write_json(rdir / (rid + '.json'), rec)

        if background:
            threading.Thread(target=waiter, daemon=True).start()
            return rec
        waiter()
        return rec

    def ps(self):
        rows = []
        for f in sorted((self.root / 'runs').rglob('*.json')):
            rec = read_json(f)
            if rec:
                rows.append({k: rec.get(k) for k in
                             ('run_id', 'image', 'status', 'started',
                              'finished', 'exit', 'pid', 'base')})
        return rows[-50:][::-1]

    def logs(self, name, tail=80):
        rdir = self.root / 'runs' / str(name)
        if not rdir.exists():
            return []
        logs = sorted(rdir.glob('*.log'))
        if not logs:
            return []
        return (logs[-1].read_text(encoding='utf-8', errors='replace')
                .splitlines()[-tail:])
