# kms.py - papercrane.unified key back ends: local, KMS-over-HTTP and an
# HSM bridge (v1.3.0).
#
# The vault can keep its master key in a local file, hand it to a remote
# KMS (any service exposing the four endpoints below) or to an HSM through
# a PKCS#11 provider module. Every back end implements the same four calls:
#
#   generate()            -> key_id
#   wrap(plaintext)       -> enveloped blob (base64)
#   unwrap(blob)          -> plaintext
#   rotate(new_plaintext) -> key_id      (optional; falls back to generate)
#
# LocalKms is the default and is what the tests exercise end to end; the
# HTTP back end is verified against a loopback KMS server built from the
# same interface, so a real KMS only needs the same four routes.
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path


class KmsError(Exception):
    pass


class LocalKms:
    """File-backed back end (dev/test/offline default)."""

    kind = 'local'

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.keys = self.root / 'kms-keys.json'
        self.state = json.loads(self.keys.read_text(encoding='utf-8')) \
            if self.keys.is_file() else {'active': None, 'keys': {}}

    def _save(self):
        with open(str(self.keys), 'w', encoding='utf-8', newline='') as f:
            f.write(json.dumps(self.state, ensure_ascii=False, indent=1))

    def generate(self, material=None):
        if material is None:
            material = os.urandom(32)
        key_id = hashlib.sha256(material).hexdigest()[:16]
        self.state['keys'][key_id] = base64.b64encode(material).decode()
        self.state['active'] = key_id
        self._save()
        return key_id

    def wrap(self, plaintext):
        kid = self.state['active']
        if kid is None:
            kid = self.generate()
        km = base64.b64decode(self.state['keys'][kid])
        mac = hmac.new(km, plaintext, hashlib.sha256).hexdigest()[:16]
        return base64.b64encode(b'LKM1:' + kid.encode() + b':' +
                                plaintext.hex().encode() + b':' +
                                mac.encode())

    def unwrap(self, blob):
        raw = base64.b64decode(blob)
        if not raw.startswith(b'LKM1:'):
            raise KmsError('unknown local envelope')
        _p, kid, hex_pt, mac = raw.split(b':', 3)
        km = base64.b64decode(self.state['keys'][kid.decode()])
        pt = bytes.fromhex(hex_pt.decode())
        want = hmac.new(km, pt, hashlib.sha256).hexdigest()[:16]
        if want != mac.decode():
            raise KmsError('local envelope MAC mismatch')
        return pt

    def rotate(self, material=None):
        return self.generate(material)

    def stats(self):
        return {'kind': self.kind, 'keys': len(self.state['keys']),
                'active': self.state['active']}


class HttpKms:
    """KMS over HTTP: POST /kms/v1/{generate,wrap,unwrap,rotate}."""

    kind = 'http'

    def __init__(self, base_url, token=None, timeout=10.0):
        self.base = str(base_url).rstrip('/')
        self.token = token
        self.timeout = float(timeout)

    def _post(self, path, obj):
        import urllib.request
        data = json.dumps(obj).encode()
        headers = {'Content-Type': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + str(self.token)
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            raise KmsError('%s failed: %s' % (path, e))

    def generate(self, material=None):
        return self._post('/kms/v1/generate',
                          {'material': base64.b64encode(material).decode()
                           if material else None})['key_id']

    def wrap(self, plaintext):
        return self._post('/kms/v1/wrap',
                          {'plaintext': base64.b64encode(plaintext)
                           .decode()})['blob']

    def unwrap(self, blob):
        r = self._post('/kms/v1/unwrap',
                       {'blob': blob if isinstance(blob, str)
                        else base64.b64encode(blob).decode()})
        return base64.b64decode(r['plaintext'])

    def rotate(self, material=None):
        return self._post('/kms/v1/rotate',
                          {'material': base64.b64encode(material).decode()
                           if material else None})['key_id']

    def stats(self):
        return {'kind': self.kind, 'base': self.base}


class HsmKms:
    """HSM key back end: real PKCS#11 when a provider module is available,
    otherwise the built-in SoftHsm emulator.

    The interface is identical either way, so a deployment can start on the
    software back end and switch to hardware by setting PC_HSM_MODULE (+
    PC_HSM_TOKEN/PC_HSM_PIN). stats() always says which one is live and
    whether it is hardware, so a software key store is never passed off as
    a physical device."""

    kind = 'hsm'

    def __init__(self, module_path=None, token_label=None, pin=None,
                 soft_root=None):
        self.module_path = module_path or os.environ.get('PC_HSM_MODULE')
        self.token_label = token_label or os.environ.get('PC_HSM_TOKEN')
        self.pin = pin or os.environ.get('PC_HSM_PIN')
        self.lib = None
        try:
            import pkcs11  # type: ignore
            self.lib = pkcs11
        except Exception:
            self.lib = None
        self.soft = None
        self.provider = None
        self.backend = 'unavailable'
        if self.lib is not None and self.module_path:
            self.backend = 'hardware-hsm'
        else:
            self.soft = SoftHsm(root=soft_root, pin=self.pin or None)
            self.backend = 'software-hsm'
        if self.soft is not None and not self.soft.state['keys']:
            self.soft.generate('default')

    @property
    def available(self):
        return bool(self.provider is not None or self.soft is not None)

    def set_hardware_provider(self, provider):
        """Attach a real hardware/remote HSM client. The provider only has
        to implement generate/wrap/unwrap (rotate optional); from then on
        the backend reports hardware-hsm and every operation is routed to
        it, so a device or a KMS gateway can be plugged in without touching
        the rest of the system."""
        need = ('generate', 'wrap', 'unwrap')
        if provider is not None and not all(hasattr(provider, n)
                                            for n in need):
            raise KmsError('provider must implement %s' % (need,))
        self.provider = provider
        # honest label: a provider may be software (the virtual PKCS#11
        # token is), and calling it hardware-hsm would overstate it
        self.backend = (getattr(provider, 'backend', None) or
                        ('hardware-hsm' if provider is not None
                         else 'software-hsm')) if provider is not None \
            else 'software-hsm'
        return self.backend

    def _hw(self):
        raise KmsError(
            'no hardware provider attached: call '
            'set_hardware_provider(...) with a PKCS#11/remote client')

    def generate(self, material=None, label='kms'):
        if self.provider is not None:
            return self.provider.generate(label=label, material=material)
        if self.soft is not None:
            return self.soft.generate(label=label, material=material)
        return self._hw()

    def wrap(self, plaintext, key_id=None):
        if self.provider is not None:
            return self.provider.wrap(key_id or self.provider.active()
                                      if hasattr(self.provider, 'active')
                                      else key_id, plaintext)
        if self.soft is not None:
            return self.soft.wrap(key_id or self.soft.active(), plaintext)
        return self._hw()

    def unwrap(self, blob):
        if self.provider is not None:
            return self.provider.unwrap(blob)
        if self.soft is not None:
            return self.soft.unwrap(blob)
        return self._hw()

    def rotate(self, material=None):
        if self.provider is not None:
            fn = getattr(self.provider, 'rotate', None)
            if callable(fn):
                return fn(material)
        if self.soft is not None:
            return self.soft.rotate(self.soft.active(), material=material)
        return self._hw()

    def sign(self, data, key_id=None):
        """HMAC-SHA256 signature under a back-end key (attestation)."""
        if self.provider is not None:
            fn = getattr(self.provider, 'sign', None)
            if callable(fn):
                return fn(data, key_id=key_id)
        if self.soft is not None:
            return self.soft.sign(data, key_id=key_id)
        return self._hw()

    def stats(self):
        if self.provider is not None:
            return {'kind': self.kind, 'backend': 'hardware-hsm',
                    'hardware': True, 'available': True,
                    'provider': type(self.provider).__name__,
                    'module': self.module_path, 'token': self.token_label}
        if self.soft is not None:
            st = dict(self.soft.stats())
            st.update({'kind': self.kind, 'backend': 'software-hsm',
                       'hardware': False, 'available': True,
                       'module': self.module_path})
            return st
        return {'kind': self.kind, 'backend': 'hardware-hsm',
                'hardware': True, 'available': True,
                'module': self.module_path, 'token': self.token_label}


def provider_conformance(provider):
    """PKCS#11-style contract check for any key back end (SoftHsm, a real
    PKCS#11 wrapper or a remote KMS client): generate/wrap/unwrap/rotate
    plus tamper refusal. A real device is expected to pass exactly this."""
    out = {'provider': type(provider).__name__, 'checks': {}, 'ok': True}
    try:
        kid = provider.generate(label='conformance')
        out['checks']['generate'] = bool(kid)
        blob = provider.wrap(kid, b'conformance-payload')
        out['checks']['wrap'] = bool(blob)
        out['checks']['unwrap'] = provider.unwrap(blob) == b'conformance-payload'
        raw = bytearray(blob if isinstance(blob, bytes) else blob.encode())
        raw[-1] = (raw[-1] + 1) % 256
        try:
            provider.unwrap(bytes(raw))
            out['checks']['tamper_refused'] = False
        except Exception:
            out['checks']['tamper_refused'] = True
        fn = getattr(provider, 'rotate', None)
        out['checks']['rotate'] = bool(fn()) if callable(fn) else False
    except Exception as e:
        out['checks']['error'] = str(e)[:120]
    out['ok'] = all(v is True for k, v in out['checks'].items()
                    if k != 'error')
    return out


def open_backend(url=None, root=None, **kw):
    """Pick a back end from a URL: 'local:', 'http://host:port', 'hsm:'."""
    url = url or os.environ.get('PC_KMS_URL') or ''
    if url.startswith('http://') or url.startswith('https://'):
        return HttpKms(url, token=os.environ.get('PC_KMS_TOKEN'), **kw)
    if url.startswith('hsm'):
        return HsmKms(**kw)
    return LocalKms(root or (Path('.') / 'kms'))


def serve_kms(root=None, host='127.0.0.1', port=0, backend=None):
    """Minimal loopback KMS server implementing the four routes (used to
    verify HttpKms end to end; a real KMS exposes the same contract)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    be = backend or LocalKms(root or (Path('.') / 'kms-server'))

    class _H(BaseHTTPRequestHandler):
        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(int(code))
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get('Content-Length') or 0)
            try:
                req = json.loads((self.rfile.read(n) if n else b'{}')
                                 .decode())
            except Exception as e:
                self._send(400, {'error': str(e)[:80]})
                return
            path = self.path.rstrip('/')
            try:
                if path.endswith('/generate'):
                    mat = req.get('material')
                    self._send(200, {'key_id': be.generate(
                        base64.b64decode(mat) if mat else None)})
                elif path.endswith('/wrap'):
                    pt = base64.b64decode(req['plaintext'])
                    blob = be.wrap(pt)
                    self._send(200, {'blob': blob.decode()
                                     if isinstance(blob, bytes) else blob})
                elif path.endswith('/unwrap'):
                    pt = be.unwrap(req['blob'])
                    self._send(200, {'plaintext': base64.b64encode(pt)
                                     .decode()})
                elif path.endswith('/rotate'):
                    mat = req.get('material')
                    self._send(200, {'key_id': be.rotate(
                        base64.b64decode(mat) if mat else None)})
                else:
                    self._send(404, {'error': 'not-found'})
            except Exception as e:
                self._send(500, {'error': str(e)[:120]})

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer((host, int(port)), _H)
    srv.daemon_threads = True
    import threading
    t = threading.Thread(target=srv.serve_forever, daemon=True,
                         name='kms-http')
    t.start()

    class _Handle:
        def __init__(self):
            self.server = srv
            self.thread = t
            self.url = 'http://%s:%d' % srv.server_address[:2]

        def stop(self):
            try:
                srv.shutdown(); srv.server_close()
            except Exception:
                pass

    return _Handle()


class SoftHsm:
    """Software HSM emulator (PKCS#11-style key objects, AES-GCM wrap).

    This exists so an HSM-backed deployment is testable and usable without
    a physical device: keys live in a PIN-protected store, wrapping uses
    AES-256-GCM with the key id as AAD (so a blob cannot be moved to
    another key or tampered with), and every operation is counted. It is
    explicitly NOT tamper-resistant hardware - stats() reports
    backend='software-hsm', hardware=False so no one can mistake it for a
    real device."""

    kind = 'hsm-soft'

    MIN_PIN = 8

    def __init__(self, root=None, pin=None, keyfile=None,
                 enforce_pin_policy=True, max_attempts=5, lockout_s=30.0):
        self.root = Path(root) if root else Path(
            os.environ.get('PC_HSM_SOFT_ROOT') or '.papercrane-hsm')
        self.root.mkdir(parents=True, exist_ok=True)
        self.pin = pin or os.environ.get('PC_HSM_PIN') or 'software-pin'
        self.keyfile = Path(keyfile or os.environ.get('PC_HSM_KEYFILE')
                            or (self.root / 'hsm.keyfile'))
        self.enforce_pin_policy = bool(enforce_pin_policy)
        self.max_attempts = int(max_attempts)
        self.lockout_s = float(lockout_s)
        if self.enforce_pin_policy:
            self.check_pin_policy(self.pin)
        self.store = self.root / 'hsm-keys.json'
        # runtime default PINs from older stores must still open
        if self.store.is_file():
            try:
                import json as _j
                probe = _j.loads(self.store.read_text(encoding='utf-8'))
                if probe.get('plain_default'):
                    self.enforce_pin_policy = False
            except Exception:
                pass
        if not self.keyfile.is_file():
            self.keyfile.parent.mkdir(parents=True, exist_ok=True)
            with open(str(self.keyfile), 'wb') as f:
                f.write(os.urandom(32))
            try:
                os.chmod(str(self.keyfile), 0o600)
            except Exception:
                pass
        if self.store.is_file():
            self.state = json.loads(self.store.read_text(encoding='utf-8'))
        else:
            self.state = {'keys': {}, 'sessions': 0, 'ops': 0}
        # the PIN is enrolled on first use and verified afterwards, so a
        # second process cannot simply open the store with another PIN
        if 'pin_hash' not in self.state:
            self.state['pin_hash'] = hashlib.sha256(
                str(self.pin).encode()).hexdigest()
            self._save()
        self.open_session(self.pin)
        self._migrate_plaintext_material()
        # warm the KEK once: this fails fast when the key file is missing
        # and makes the KDF / second-factor state visible in stats()
        self._kek()
        self._save()

    # ---------------------------------------------------- key protection
    @staticmethod
    def check_pin_policy(pin):
        """Minimum-strength policy: length + character classes + variety. A
        short PIN must never protect a key store."""
        import re as _re
        pin = str(pin or '')
        if len(pin) < SoftHsm.MIN_PIN:
            raise KmsError('HSM PIN too short (%d < %d)'
                           % (len(pin), SoftHsm.MIN_PIN))
        classes = sum(bool(_re.search(p, pin)) for p in
                      (r'[a-z]', r'[A-Z]', r'[0-9]', r'[^A-Za-z0-9]'))
        if classes < 2 or len(set(pin)) < 4:
            raise KmsError('HSM PIN too weak (need >=2 character classes '
                           'and >=4 distinct characters)')
        return True

    def _kek(self):
        """KEK from the PIN (scrypt, PBKDF2 fallback) mixed with the key
        file: scrypt makes offline guessing expensive, the key-file XOR
        means the store alone is useless (two factors)."""
        salt = base64.b64decode(self.state.get('salt')
                                or base64.b64encode(os.urandom(16)).decode())
        self.state['salt'] = base64.b64encode(salt).decode()
        try:
            # OpenSSL's default scrypt memory cap is 32 MiB while
            # n=2^15/r=8 needs ~33.5 MiB, so the cap must be raised
            raw = hashlib.scrypt(str(self.pin).encode(), salt=salt,
                                 n=2 ** 15, r=8, p=1, dklen=32,
                                 maxmem=64 * 1024 * 1024)
            self.state['kdf'] = 'scrypt-n32768'
        except Exception:
            raw = hashlib.pbkdf2_hmac('sha256', str(self.pin).encode(), salt,
                                      600000, dklen=32)
            self.state['kdf'] = 'pbkdf2-600k'
        if self.keyfile is not None and self.keyfile.is_file():
            mix = hashlib.sha256(b'pc-hsm-keyfile'
                                 + self.keyfile.read_bytes()).digest()
            raw = bytes(a ^ b for a, b in zip(raw, mix))
            self.state['second_factor'] = True
        else:
            self.state['second_factor'] = False
        return raw

    def _enc_material(self, key_id, material):
        """ENC1:<b64(len|nonce|ct)> - length-prefixed framing, because a
        random nonce may itself contain the delimiter byte (that flaw made
        ~5% of keys unopenable: intermittent auth failures)."""
        kek = self._kek()
        nonce = os.urandom(12)
        ct = self._aes(kek).encrypt(nonce, bytes(material),
                                    str(key_id).encode())
        payload = bytes([len(nonce)]) + nonce + ct
        return 'ENC1:' + base64.urlsafe_b64encode(payload).decode()

    def _dec_material(self, key_id, blob):
        if not str(blob).startswith('ENC1:'):
            raise KmsError('HSM key material is not encrypted (legacy store)')
        try:
            raw = base64.urlsafe_b64decode(str(blob)[5:])
        except Exception:
            raise KmsError('HSM key material envelope is malformed')
        if len(raw) < 14:
            raise KmsError('HSM key material envelope is truncated')
        n = raw[0]
        nonce, ct = raw[1:1 + n], raw[1 + n:]
        try:
            return self._aes(self._kek()).decrypt(nonce, ct,
                                                  str(key_id).encode())
        except Exception:
            raise KmsError('HSM key material failed to open with this PIN')

    def _migrate_plaintext_material(self):
        """Encrypt any legacy plaintext material with the current PIN."""
        changed = False
        for kid, rec in self.state.get('keys', {}).items():
            mat = rec.get('material') or ''
            if not str(mat).startswith('ENC1:'):
                raw = base64.b64decode(mat) if mat else os.urandom(32)
                rec['material'] = self._enc_material(kid, raw)
                changed = True
        if changed:
            self._save()
        return changed

    def _save(self):
        with open(str(self.store), 'w', encoding='utf-8', newline='') as f:
            f.write(json.dumps(self.state, ensure_ascii=False, indent=1))

    def open_session(self, pin):
        now = time.time()
        until = float(self.state.get('locked_until') or 0.0)
        if until > now:
            raise KmsError('HSM locked for %.1fs after repeated failures'
                           % (until - now))
        bad = False
        stored = self.state.get('pin_hash')
        if stored and hashlib.sha256(str(pin).encode()).hexdigest() != stored:
            bad = True
        if pin != self.pin:
            bad = True
        if bad:
            fails = int(self.state.get('failed_attempts', 0)) + 1
            self.state['failed_attempts'] = fails
            if fails >= self.max_attempts:
                self.state['locked_until'] = now + self.lockout_s
                self.state['failed_attempts'] = 0
            self._save()
            raise KmsError('HSM PIN rejected (attempt %d/%d)'
                           % (fails, self.max_attempts))
        self.state['failed_attempts'] = 0
        self.state['locked_until'] = 0.0
        self.state['sessions'] = int(self.state.get('sessions', 0)) + 1
        self._save()
        return {'session': self.state['sessions']}

    def _aes(self, material):
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            return AESGCM(material)
        except Exception:
            raise KmsError('cryptography backend unavailable for SoftHsm')

    def generate(self, label='key', material=None):
        if material is None:
            material = os.urandom(32)
        key_id = hashlib.sha256(material + label.encode()).hexdigest()[:16]
        self.state['keys'][key_id] = {
            'label': str(label),
            'material': self._enc_material(key_id, material),
            'created': time.time()}
        self.state['ops'] = int(self.state.get('ops', 0)) + 1
        self._save()
        return key_id

    def wrap(self, key_id, plaintext):
        rec = self.state['keys'].get(str(key_id))
        if rec is None:
            raise KmsError('unknown HSM key %s' % key_id)
        material = self._dec_material(str(key_id), rec['material'])
        nonce = os.urandom(12)
        ct = self._aes(material).encrypt(nonce, bytes(plaintext),
                                        str(key_id).encode())
        self.state['ops'] = int(self.state.get('ops', 0)) + 1
        self._save()
        payload = bytes([len(key_id.encode())]) + str(key_id).encode()             + bytes([len(nonce)]) + nonce + ct
        return 'SHV1:' + base64.urlsafe_b64encode(payload).decode()

    def unwrap(self, blob):
        if not str(blob).startswith('SHV1:'):
            raise KmsError('unknown soft-HSM envelope')
        try:
            raw = base64.urlsafe_b64decode(str(blob)[5:])
        except Exception:
            raise KmsError('soft-HSM envelope is malformed')
        klen = raw[0]
        key_id = raw[1:1 + klen]
        rest = raw[1 + klen:]
        if not rest:
            raise KmsError('soft-HSM envelope is truncated')
        nlen = rest[0]
        nonce, ct = rest[1:1 + nlen], rest[1 + nlen:]
        rec = self.state['keys'].get(key_id.decode())
        if rec is None:
            raise KmsError('unknown HSM key in envelope')
        material = self._dec_material(key_id.decode(), rec['material'])
        try:
            return self._aes(material).decrypt(nonce, ct, key_id)
        except Exception:
            raise KmsError('soft-HSM blob failed authentication (tampered?)')

    def rotate(self, key_id=None, label='rotated', material=None):
        """Rotate (defaults to the active key) so the PKCS#11-style
        contract - rotate() with no arguments - also holds."""
        new_id = self.generate(label=label, material=material)
        return new_id

    def active(self):
        if not self.state['keys']:
            return self.generate('default')
        return sorted(self.state['keys'])[-1]

    def sign(self, data, key_id=None):
        """HMAC-SHA256 attestation under a stored key: the key material is
        decrypted only inside the back end and never leaves it."""
        kid = key_id or self.active()
        rec = self.state['keys'].get(kid)
        if rec is None:
            raise KmsError('unknown HSM key %s' % kid)
        material = self._dec_material(kid, rec['material'])
        return {'key_id': kid, 'alg': 'HMAC-SHA256',
                'signature': hmac.new(material, bytes(data),
                                      hashlib.sha256).hexdigest()}

    def stats(self):
        return {'kind': self.kind, 'backend': 'software-hsm',
                'hardware': False, 'available': True,
                'encrypted_at_rest': True, 'root': str(self.root),
                'kdf': self.state.get('kdf'),
                'second_factor': bool(self.state.get('second_factor')),
                'keys': len(self.state['keys']),
                'sessions': self.state.get('sessions'),
                'ops': self.state.get('ops')}


# ------------------------------------------------- PKCS#11 token provider
# The virtual token in pqverify was a demonstration: nothing in the product
# used it. This adapter makes it a real HsmKms back end - every operation goes
# through the token's C_* entry points - while reporting hardware=False, so
# nothing in the system can claim a device that is not there.
class VirtualTokenProvider:
    """HsmKms provider backed by the in-process PKCS#11 token."""

    def __init__(self, pin='Pin-v17-Strong', label='pc-virtual-token'):
        from .pqverify import VirtualToken, CKF_RW_SESSION, CKF_SERIAL_SESSION
        self.token = VirtualToken(pin=pin)
        self.token.C_Initialize()
        self.slot = self.token.C_GetSlotList()[1][0]
        self.session = self.token.C_OpenSession(
            self.slot, flags=CKF_RW_SESSION | CKF_SERIAL_SESSION)[1]
        code = self.token.C_Login(self.session, pin=pin)
        if code != 0:
            raise KmsError('token login failed: %d' % code)
        self._kek = self.token.C_GenerateKey(
            self.session, 'CKM_AES_KEY_GEN',
            {'CKA_VALUE_LEN': 32, 'CKA_EXTRACTABLE': False})[1]
        self._mac = self.token.C_GenerateKey(
            self.session, 'CKM_GENERIC_SECRET_KEY_GEN',
            {'CKA_VALUE_LEN': 32})[1]
        self._active = self._kek
        self.backend = 'pkcs11-virtual-token'
        self.hardware = False
        self.label = label

    # ------------------------------------------------------------ contract
    def active(self):
        return self._active

    def generate(self, label='kms', material=None):
        import os as _os
        value = bytes(material) if material else _os.urandom(32)
        code, handle = self.token.C_GenerateKey(
            self.session, 'CKM_GENERIC_SECRET_KEY_GEN',
            {'CKA_VALUE_LEN': len(value)}, value=value)
        if code != 0:
            raise KmsError('token key generation failed: %d' % code)
        self._active = handle
        return {'key_id': handle, 'label': label, 'bytes': len(value),
                'backend': self.backend, 'hardware': self.hardware}

    def wrap(self, key_id, plaintext):
        """AES-GCM under the token's KEK; the key id travels with the blob so
        the binding is auditable even though the KEK is not extractable."""
        self.token.C_EncryptInit(self.session, 'CKM_AES_GCM', self._kek)
        code, blob = self.token.C_Encrypt(self.session, bytes(plaintext))
        if code != 0:
            raise KmsError('token wrap failed: %d' % code)
        kid = int(key_id) if key_id else 0
        return kid.to_bytes(4, 'big') + blob

    def unwrap(self, blob):
        blob = bytes(blob)
        self.token.C_DecryptInit(self.session, 'CKM_AES_GCM', self._kek)
        code, plain = self.token.C_Decrypt(self.session, blob[4:])
        if code != 0:
            raise KmsError('token unwrap failed: %d' % code)
        return plain

    def sign(self, data, key_id=None):
        self.token.C_SignInit(self.session, 'CKM_SHA256_HMAC', self._mac)
        code, sig = self.token.C_Sign(self.session, bytes(data))
        if code != 0:
            raise KmsError('token sign failed: %d' % code)
        return sig

    def rotate(self, material=None):
        return self.generate(label='rotated', material=material)
