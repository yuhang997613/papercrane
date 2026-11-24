# pqverify.py - papercrane.unified internal MULTI-LEVEL verification (v1.7.0)
#
# Three verification harnesses that were missing:
#
#   verify_qkd()      - the QKD component verified at five levels: the
#                       protocol run itself, the error statistics, the
#                       privacy-amplification budget, key-material hygiene
#                       and the integration with the hybrid KEM.
#   VirtualToken +    - a PKCS#11-shaped token implemented in this process
#   pkcs11_conformance  (C_* entry points, real CKR_* return codes, object and
#                       session state machines) plus a conformance suite that
#                       runs against it, so the PKCS#11 path is verified
#                       against the standard's contract instead of a stub.
#   lms_production()  - the production LMS profile (h=10, 1024 one-time
#                       signatures) with its cost measured.
#
# Honest scope: the token is SOFTWARE. It is not a hardware token and the
# environment has no PKCS#11 device, no SoftHSM2 and no pkcs11-tool, so the
# conformance suite reports hardware=False and never claims device
# validation. Likewise the QKD levels validate the protocol simulation and
# the key-handling discipline - on real fibre the error statistics would
# come from hardware, not from quantum_base.
from __future__ import annotations

import hashlib
import hmac
import math
import os
import time

# ======================================================= 1. QKD multi-level
QBER_THRESHOLD = 0.11


def _binary_entropy(p):
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -p * math.log2(p) - (1 - p) * math.log2(1 - p)


def _bb84(length=256, eavesdrop=False, seed=None):
    import numpy as np
    from quantum_base.qkd import BB84
    rng = np.random.default_rng(seed) if seed is not None else \
        np.random.default_rng()
    alice, bob, basis_match, error_rate = BB84(
        length=int(length), rng=rng).run(eavesdrop=bool(eavesdrop))
    return {'alice': list(alice or []), 'bob': list(bob or []),
            'basis_match': float(basis_match), 'qber': float(error_rate),
            'length': len(alice or [])}


def verify_qkd(runs=12, length=256, probe_eavesdrop=True):
    """Five levels, each with its own numbers and pass/fail."""
    levels = {}

    # level 1 - protocol: bases agree about half the time, both sides end up
    # with the same number of bits, and the REPORTED qber must match the bits
    run = _bb84(length=length, eavesdrop=False, seed=1)
    disagree = sum(1 for a, b in zip(run['alice'], run['bob']) if a != b)
    n = max(1, len(run['alice']))
    actual = disagree / n
    l1 = {'basis_match': round(run['basis_match'], 4),
          'bits': run['length'],
          'reported_qber': round(run['qber'], 4),
          'measured_disagreement': round(actual, 4)}
    l1['ok'] = bool(0.35 <= run['basis_match'] <= 0.65 and run['length'] > 0
                    and abs(actual - run['qber']) <= 0.05)
    levels['protocol'] = l1

    # level 2 - error statistics: clean channel stays quiet over many runs,
    # an eavesdropper is loud, and the two separate by a wide margin
    cleans, probes = [], []
    for i in range(int(runs)):
        cleans.append(_bb84(length=length, eavesdrop=False, seed=100 + i)['qber'])
    if probe_eavesdrop:
        for i in range(int(runs)):
            probes.append(_bb84(length=length, eavesdrop=True, seed=500 + i)['qber'])
    l2 = {'runs': len(cleans), 'clean_max': round(max(cleans), 4),
          'clean_mean': round(sum(cleans) / len(cleans), 4),
          'eavesdrop_mean': round(sum(probes) / len(probes), 4) if probes else None,
          'eavesdrop_min': round(min(probes), 4) if probes else None,
          'threshold': QBER_THRESHOLD}
    l2['clean_quiet'] = bool(l2['clean_max'] <= 0.02)
    l2['eavesdrop_detected'] = bool(probes and min(probes) > QBER_THRESHOLD)
    l2['abort_decisions'] = sum(1 for q in probes if q > QBER_THRESHOLD) if probes else 0
    l2['ok'] = bool(l2['clean_quiet'] and l2['eavesdrop_detected'])

    # level 3 - privacy amplification budget: the Shor-Preskill style bound
    # r = 1 - 2h(QBER); a channel over the threshold has NO positive budget
    clean_q = l2['clean_mean']
    eve_q = l2['eavesdrop_mean'] if l2['eavesdrop_mean'] is not None else 0.0
    l3 = {'h_clean': round(_binary_entropy(clean_q), 4),
          'rate_clean': round(1 - 2 * _binary_entropy(clean_q), 4),
          'rate_eavesdrop': round(1 - 2 * _binary_entropy(eve_q), 4),
          'amplification_implemented': False,
          'note': 'bound and enforcement only; no PA circuit here'}
    l3['ok'] = bool(l3['rate_clean'] > 0.8 and l3['rate_eavesdrop'] <= 0.0)
    levels['error_statistics'] = l2
    levels['error_budget'] = l3

    # level 4 - key-material hygiene: independent runs never repeat a key
    prints = set()
    for i in range(24):
        r = _bb84(length=length, eavesdrop=False, seed=9000 + i)
        prints.add(hashlib.sha256(bytes(int(b) for b in r['bob'])).hexdigest())
    l4 = {'runs': 24, 'distinct_keys': len(prints),
          'key_reuse': bool(len(prints) != 24)}
    l4['ok'] = bool(len(prints) == 24)
    levels['key_hygiene'] = l4

    # level 5 - integration: a loud channel must be DROPPED by the hybrid
    # KEM, and the session must still agree between both sides
    l5 = {}
    try:
        from . import pqlink as P
        kem = P.HybridKem(qkd_bits=length)
        kp = kem.keypair()
        clean = kem.encapsulate(kp)
        kem.force_eavesdrop = True
        loud = kem.encapsulate(kp)
        kem.force_eavesdrop = False
        loud_dec = kem.decapsulate(kp, loud)
        l5 = {'clean_used': bool(clean['quantum'].get('used_in_session')),
              'loud_used': bool(loud['quantum'].get('used_in_session')),
              'loud_qber': round(float(loud['quantum'].get('qber') or 0), 4),
              'loud_aborted': bool(loud['quantum'].get('aborted')),
              'session_matches': bool(loud_dec['matches']),
              'pq_used': bool(loud['pq_used'])}
        l5['ok'] = bool(l5['clean_used'] and not l5['loud_used'] and
                        l5['loud_aborted'] and l5['session_matches'])
    except Exception as e:
        l5 = {'ok': False, 'error': str(e)[:120]}
    levels['kem_integration'] = l5

    ok = all(v.get('ok') for v in levels.values())
    return {'levels': levels, 'level_names': list(levels),
            'levels_ok': sum(1 for v in levels.values() if v.get('ok')),
            'levels_total': len(levels), 'ok': ok,
            'hardware': False,
            'source': 'quantum_base protocol simulation (no fibre, no optics)'}

# =============================================== 2. PKCS#11 virtual token
CKR = {
    'CKR_OK': 0x00, 'CKR_CANCEL': 0x01, 'CKR_HOST_MEMORY': 0x02,
    'CKR_SLOT_ID_INVALID': 0x03, 'CKR_GENERAL_ERROR': 0x05,
    'CKR_FUNCTION_FAILED': 0x06, 'CKR_ARGUMENTS_BAD': 0x07,
    'CKR_ATTRIBUTE_READ_ONLY': 0x10, 'CKR_ATTRIBUTE_SENSITIVE': 0x11,
    'CKR_ATTRIBUTE_TYPE_INVALID': 0x12, 'CKR_ATTRIBUTE_VALUE_INVALID': 0x13,
    'CKR_DEVICE_ERROR': 0x30, 'CKR_KEY_HANDLE_INVALID': 0x60,
    'CKR_WRAPPING_KEY_HANDLE_INVALID': 0x69,
    'CKR_ENCRYPTED_DATA_INVALID': 0x190,
    'CKR_KEY_SIZE_RANGE': 0x62, 'CKR_KEY_TYPE_INCONSISTENT': 0x63,
    'CKR_KEY_UNEXTRACTABLE': 0x6A, 'CKR_MECHANISM_INVALID': 0x70,
    'CKR_MECHANISM_PARAM_INVALID': 0x71, 'CKR_OBJECT_HANDLE_INVALID': 0x82,
    'CKR_OPERATION_ACTIVE': 0x90, 'CKR_OPERATION_NOT_INITIALIZED': 0x91,
    'CKR_PIN_INCORRECT': 0xA0, 'CKR_PIN_LOCKED': 0xA4,
    'CKR_SESSION_HANDLE_INVALID': 0xB3, 'CKR_SESSION_READ_ONLY': 0xB5,
    'CKR_SIGNATURE_INVALID': 0xC0, 'CKR_TEMPLATE_INCOMPLETE': 0xD0,
    'CKR_USER_ALREADY_LOGGED_IN': 0x100, 'CKR_USER_NOT_LOGGED_IN': 0x101,
    'CKR_WRAPPED_KEY_INVALID': 0x160,
}
MECH = {'CKM_AES_KEY_GEN': 0x1080, 'CKM_AES_GCM': 0x1087,
        'CKM_AES_KEY_WRAP': 0x2109, 'CKM_SHA256_HMAC': 0x0251,
        'CKM_GENERIC_SECRET_KEY_GEN': 0x0350}
CKO = {'CKO_SECRET_KEY': 0x04}
CKK = {'CKK_AES': 0x1F, 'CKK_GENERIC_SECRET': 0x10}
CKF_RW_SESSION = 0x02
CKF_SERIAL_SESSION = 0x04


class VirtualToken:
    """A PKCS#11-shaped token living in this process.

    It implements the entry points, the object model, the session/login
    state machine and the CKR_* return-code contract; the crypto behind it is
    the repo's software stack (AES-GCM, AES-KWP, HMAC-SHA256). It exists so
    the PKCS#11 integration can be verified against the standard's CONTRACT -
    which is a different (and stronger) statement than passing a stub, but it
    is still software: hardware=False and fips_validated=False are reported,
    never assumed.
    """

    LIB_VERSION = (3, 0)
    MANUFACTURER = 'papercrane-software-token'

    def __init__(self, pin='Pin-v17-Strong', min_pin=8, max_attempts=5,
                 lockout_s=30.0, slots=1):
        self.pin = str(pin)
        self.min_pin = int(min_pin)
        self.max_attempts = int(max_attempts)
        self.lockout_s = float(lockout_s)
        self.slots = list(range(int(slots)))
        self._next_session = 1
        self._next_object = 1
        self.sessions = {}
        self.objects = {}
        self.initialized = False
        self.login = {'user': None, 'attempts': 0, 'locked_until': 0.0}
        self.wrap_errors = 0
        self.mechanisms = list(MECH)
        self.hardware = False
        self.fips_validated = False

    # ---------------------------------------------------------- lifecycle
    def C_Initialize(self, args=None):
        self.initialized = True
        return CKR['CKR_OK']

    def C_Finalize(self):
        self.initialized = False
        self.sessions.clear()
        self.objects.clear()
        self.login = {'user': None, 'attempts': 0, 'locked_until': 0.0}
        return CKR['CKR_OK']

    def C_GetInfo(self):
        return CKR['CKR_OK'], {
            'cryptokiVersion': {'major': self.LIB_VERSION[0],
                                'minor': self.LIB_VERSION[1]},
            'manufacturerID': self.MANUFACTURER,
            'libraryDescription': 'papercrane virtual token (software)',
            'hardware': self.hardware, 'fips_validated': self.fips_validated,
            'entry_points': sorted(n for n in dir(self) if n.startswith('C_'))}

    def C_GetSlotList(self, token_present=True):
        return CKR['CKR_OK'], list(self.slots)

    def C_GetTokenInfo(self, slot):
        if slot not in self.slots:
            return CKR['CKR_SLOT_ID_INVALID'], None
        return CKR['CKR_OK'], {
            'slot': slot, 'label': 'PC-SOFT-TOKEN', 'model': 'virtual',
            'manufacturerID': self.MANUFACTURER, 'hardware': self.hardware,
            'fips_validated': self.fips_validated,
            'sessions': len(self.sessions), 'objects': len(self.objects),
            'login_state': self.login['user'],
            'pin_policy': {'min_length': self.min_pin,
                           'max_attempts': self.max_attempts,
                           'lockout_s': self.lockout_s}}

    def C_GetMechanismList(self, slot):
        if slot not in self.slots:
            return CKR['CKR_SLOT_ID_INVALID'], None
        return CKR['CKR_OK'], [{'mechanism': m, 'code': MECH[m],
                                'implementation': 'software'}
                               for m in self.mechanisms]

    # ------------------------------------------------------------ sessions
    def _session(self, h):
        return self.sessions.get(int(h))

    def C_OpenSession(self, slot, flags=CKF_SERIAL_SESSION):
        if slot not in self.slots:
            return CKR['CKR_SLOT_ID_INVALID'], None
        h = self._next_session
        self._next_session += 1
        self.sessions[h] = {'slot': slot,
                            'read_write': bool(flags & CKF_RW_SESSION),
                            'logged_in': False,
                            'oper': None, 'found': None}
        return CKR['CKR_OK'], h

    def C_CloseSession(self, h):
        if self._session(h) is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        self.sessions.pop(int(h), None)
        if not self.sessions:
            self.login['user'] = None
        return CKR['CKR_OK']

    def C_GetSessionInfo(self, h):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        return CKR['CKR_OK'], dict(s, handle=int(h))

    def C_Login(self, h, pin=None, user='user'):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        now = time.time()
        if self.login['locked_until'] > now:
            return CKR['CKR_PIN_LOCKED']
        if self.login['user'] == user:
            return CKR['CKR_USER_ALREADY_LOGGED_IN']
        given = '' if pin is None else str(pin)
        if len(given) < self.min_pin or not hmac.compare_digest(given, self.pin):
            self.login['attempts'] += 1
            if self.login['attempts'] >= self.max_attempts:
                self.login['locked_until'] = now + self.lockout_s
                self.login['attempts'] = 0
                return CKR['CKR_PIN_LOCKED']
            return CKR['CKR_PIN_INCORRECT']
        self.login['attempts'] = 0
        self.login['user'] = user
        for sess in self.sessions.values():
            sess['logged_in'] = True
        return CKR['CKR_OK']

    def C_Logout(self, h):
        if self._session(h) is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        if self.login['user'] is None:
            return CKR['CKR_USER_NOT_LOGGED_IN']
        self.login['user'] = None
        for sess in self.sessions.values():
            sess['logged_in'] = False
        return CKR['CKR_OK']

    # ----------------------------------------------------------- objects
    def C_GenerateKey(self, h, mechanism=None, template=None, value=None):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        # argument validity is reported before state: an unknown mechanism is
        # an error in the call, not a property of the session
        if mechanism not in MECH:
            return CKR['CKR_MECHANISM_INVALID'], None
        if not s['logged_in']:
            return CKR['CKR_USER_NOT_LOGGED_IN'], None
        if not s['read_write']:
            return CKR['CKR_SESSION_READ_ONLY'], None
        tpl = dict(template or {})
        size = int(tpl.get('CKA_VALUE_LEN', 32))
        if size < 16 or size > 64:
            return CKR['CKR_KEY_SIZE_RANGE'], None
        if mechanism == 'CKM_AES_KEY_GEN':
            tpl.setdefault('CKA_KEY_TYPE', 'CKK_AES')
        elif mechanism == 'CKM_GENERIC_SECRET_KEY_GEN':
            tpl.setdefault('CKA_KEY_TYPE', 'CKK_GENERIC_SECRET')
        else:
            return CKR['CKR_MECHANISM_INVALID'], None
        tpl.setdefault('CKA_CLASS', 'CKO_SECRET_KEY')
        tpl.setdefault('CKA_SENSITIVE', True)
        tpl.setdefault('CKA_EXTRACTABLE', False)
        tpl.setdefault('CKA_TOKEN', True)
        tpl['CKA_VALUE'] = value if value is not None else os.urandom(size)
        return CKR['CKR_OK'], self._store(tpl, s['slot'])

    def _store(self, tpl, slot):
        h = self._next_object
        self._next_object += 1
        self.objects[h] = {'attrs': tpl, 'slot': slot, 'destroyed': False}
        return h

    def C_CreateObject(self, h, template=None):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        if not s['read_write']:
            return CKR['CKR_SESSION_READ_ONLY'], None
        tpl = dict(template or {})
        if 'CKA_CLASS' not in tpl or 'CKA_VALUE' not in tpl:
            return CKR['CKR_TEMPLATE_INCOMPLETE'], None
        return CKR['CKR_OK'], self._store(tpl, s['slot'])

    def C_DestroyObject(self, h, obj):
        if self._session(h) is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        rec = self.objects.get(int(obj))
        if rec is None or rec['destroyed']:
            return CKR['CKR_OBJECT_HANDLE_INVALID']
        rec['destroyed'] = True
        return CKR['CKR_OK']

    def C_FindObjectsInit(self, h, template=None):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        tpl = dict(template or {})
        s['found'] = [o for o, rec in sorted(self.objects.items())
                      if not rec['destroyed'] and
                      all(rec['attrs'].get(k) == v for k, v in tpl.items())]
        return CKR['CKR_OK']

    def C_FindObjects(self, h, max_count=10):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        if s['found'] is None:
            return CKR['CKR_OPERATION_NOT_INITIALIZED'], None
        out, s['found'] = s['found'][:int(max_count)], s['found'][int(max_count):]
        return CKR['CKR_OK'], out

    def C_FindObjectsFinal(self, h):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        s['found'] = None
        return CKR['CKR_OK']

    SENSITIVE = ('CKA_VALUE',)

    def C_GetAttributeValue(self, h, obj, attrs=('CKA_CLASS',)):
        if self._session(h) is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        rec = self.objects.get(int(obj))
        if rec is None or rec['destroyed']:
            return CKR['CKR_OBJECT_HANDLE_INVALID'], None
        out = {}
        for name in attrs:
            # a sensitive attribute is refused even when it exists
            if name in self.SENSITIVE and rec['attrs'].get('CKA_SENSITIVE'):
                return CKR['CKR_ATTRIBUTE_SENSITIVE'], out
            if name not in rec['attrs']:
                return CKR['CKR_ATTRIBUTE_TYPE_INVALID'], out
            out[name] = rec['attrs'][name]
        return CKR['CKR_OK'], out

    # ---------------------------------------------------------- operation
    def _key(self, h, obj):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        rec = self.objects.get(int(obj))
        if rec is None or rec['destroyed']:
            return CKR['CKR_OBJECT_HANDLE_INVALID'], None
        return CKR['CKR_OK'], rec['attrs']

    def C_SignInit(self, h, mechanism=None, key=None):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        if mechanism not in MECH:
            return CKR['CKR_MECHANISM_INVALID']
        code, attrs = self._key(h, key)
        if code != CKR['CKR_OK']:
            return code
        if mechanism == 'CKM_SHA256_HMAC' and \
                attrs.get('CKA_KEY_TYPE') != 'CKK_GENERIC_SECRET':
            return CKR['CKR_KEY_TYPE_INCONSISTENT']
        if not s['logged_in']:
            return CKR['CKR_USER_NOT_LOGGED_IN']
        s['oper'] = {'type': 'sign', 'mech': mechanism, 'key': attrs}
        return CKR['CKR_OK']

    def C_Sign(self, h, data=b''):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        if not s['oper'] or s['oper']['type'] != 'sign':
            return CKR['CKR_OPERATION_NOT_INITIALIZED'], None
        sig = hmac.new(s['oper']['key']['CKA_VALUE'], bytes(data),
                       hashlib.sha256).digest()
        s['oper'] = None
        return CKR['CKR_OK'], sig

    def C_VerifyInit(self, h, mechanism=None, key=None):
        return self.C_SignInit(h, mechanism=mechanism, key=key)

    def C_Verify(self, h, data=b'', signature=b''):
        code, sig = self.C_Sign(h, data)
        if code != CKR['CKR_OK']:
            return code
        return CKR['CKR_OK'] if hmac.compare_digest(sig, bytes(signature)) \
            else CKR['CKR_SIGNATURE_INVALID']

    def C_EncryptInit(self, h, mechanism=None, key=None):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID']
        if mechanism not in MECH:
            return CKR['CKR_MECHANISM_INVALID']
        code, attrs = self._key(h, key)
        if code != CKR['CKR_OK']:
            return code
        if mechanism == 'CKM_AES_GCM' and attrs.get('CKA_KEY_TYPE') != 'CKK_AES':
            return CKR['CKR_KEY_TYPE_INCONSISTENT']
        s['oper'] = {'type': 'encrypt', 'mech': mechanism, 'key': attrs}
        return CKR['CKR_OK']

    def _aesgcm(self, attrs, data, encrypt=True):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        aead = AESGCM(bytes(attrs['CKA_VALUE']))
        if encrypt:
            nonce = os.urandom(12)
            return nonce + aead.encrypt(nonce, bytes(data), None)
        nonce, blob = bytes(data)[:12], bytes(data)[12:]
        return aead.decrypt(nonce, blob, None)

    def C_Encrypt(self, h, data=b''):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        if not s['oper'] or s['oper']['type'] != 'encrypt':
            return CKR['CKR_OPERATION_NOT_INITIALIZED'], None
        out = self._aesgcm(s['oper']['key'], data, encrypt=True)
        s['oper'] = None
        return CKR['CKR_OK'], out

    def C_DecryptInit(self, h, mechanism=None, key=None):
        code = self.C_EncryptInit(h, mechanism=mechanism, key=key)
        if code == CKR['CKR_OK']:
            self.sessions[int(h)]['oper']['type'] = 'decrypt'
        return code

    def C_Decrypt(self, h, data=b''):
        s = self._session(h)
        if s is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        if not s['oper'] or s['oper']['type'] != 'decrypt':
            return CKR['CKR_OPERATION_NOT_INITIALIZED'], None
        try:
            out = self._aesgcm(s['oper']['key'], data, encrypt=False)
        except Exception:
            self.wrap_errors += 1
            return CKR['CKR_ENCRYPTED_DATA_INVALID'], None
        s['oper'] = None
        return CKR['CKR_OK'], out

    # -------------------------------------------------------------- keys
    def C_WrapKey(self, h, mechanism=None, wrapping_key=None, key=None):
        from cryptography.hazmat.primitives.keywrap import aes_key_wrap
        if mechanism != 'CKM_AES_KEY_WRAP':
            return CKR['CKR_MECHANISM_INVALID'], None
        code, kek = self._key(h, wrapping_key)
        if code != CKR['CKR_OK']:
            return CKR['CKR_WRAPPING_KEY_HANDLE_INVALID'], None
        code, target = self._key(h, key)
        if code != CKR['CKR_OK']:
            return code, None
        if not target.get('CKA_EXTRACTABLE'):
            return CKR['CKR_KEY_UNEXTRACTABLE'], None
        return CKR['CKR_OK'], aes_key_wrap(bytes(kek['CKA_VALUE']),
                                           bytes(target['CKA_VALUE']))

    def C_UnwrapKey(self, h, mechanism=None, unwrapping_key=None,
                    wrapped=b'', template=None):
        from cryptography.hazmat.primitives.keywrap import (
            aes_key_unwrap, InvalidUnwrap)
        if mechanism != 'CKM_AES_KEY_WRAP':
            return CKR['CKR_MECHANISM_INVALID'], None
        code, kek = self._key(h, unwrapping_key)
        if code != CKR['CKR_OK']:
            return CKR['CKR_WRAPPING_KEY_HANDLE_INVALID'], None
        try:
            value = aes_key_unwrap(bytes(kek['CKA_VALUE']), bytes(wrapped))
        except (InvalidUnwrap, ValueError):
            self.wrap_errors += 1
            return CKR['CKR_WRAPPED_KEY_INVALID'], None
        tpl = dict(template or {})
        tpl.setdefault('CKA_CLASS', 'CKO_SECRET_KEY')
        tpl.setdefault('CKA_KEY_TYPE', 'CKK_AES')
        tpl.setdefault('CKA_SENSITIVE', True)
        tpl['CKA_VALUE'] = value
        return CKR['CKR_OK'], self._store(tpl, self.sessions[int(h)]['slot'])

    def C_GenerateRandom(self, h, num_bytes=32):
        if self._session(h) is None:
            return CKR['CKR_SESSION_HANDLE_INVALID'], None
        return CKR['CKR_OK'], os.urandom(int(num_bytes))

# ------------------------------------------------ PKCS#11 conformance suite
def pkcs11_conformance(token=None, pin='Pin-v17-Strong'):
    """Run the CKR_* contract against a token. Returns per-level results."""
    tk = token or VirtualToken(pin=pin)
    levels = {}

    def collect(name, pairs):
        checks = [{'check': c, 'ok': bool(v)} for c, v in pairs]
        ok = sum(1 for c in checks if c['ok'])
        levels[name] = {'checks': len(checks), 'passed': ok,
                        'failed': [c['check'] for c in checks if not c['ok']],
                        'ok': ok == len(checks)}

    tk.C_Initialize()
    slot = tk.C_GetSlotList()[1][0]

    # level 1 - the RETURN CODE contract on the error paths
    h = tk.C_OpenSession(slot, flags=CKF_RW_SESSION | CKF_SERIAL_SESSION)[1]
    collect('return_codes', [
        ('bad slot', tk.C_OpenSession(99)[0] == CKR['CKR_SLOT_ID_INVALID']),
        ('bad session', tk.C_SignInit(9999, 'CKM_SHA256_HMAC', 1) ==
         CKR['CKR_SESSION_HANDLE_INVALID']),
        ('bad mechanism', tk.C_GenerateKey(h, 'CKM_NOPE', {})[0] ==
         CKR['CKR_MECHANISM_INVALID']),
        ('crypto before login', tk.C_GenerateKey(h, 'CKM_AES_KEY_GEN',
                                                 {'CKA_VALUE_LEN': 32})[0] ==
         CKR['CKR_USER_NOT_LOGGED_IN']),
        ('short pin', tk.C_Login(h, pin='Pin') == CKR['CKR_PIN_INCORRECT']),
        ('wrong pin', tk.C_Login(h, pin='WrongPin-123') ==
         CKR['CKR_PIN_INCORRECT']),
        ('bad object handle', tk.C_DestroyObject(h, 4242) ==
         CKR['CKR_OBJECT_HANDLE_INVALID']),
        ('sign without init', tk.C_Sign(h, b'x')[0] ==
         CKR['CKR_OPERATION_NOT_INITIALIZED']),
    ])

    # level 2 - object lifecycle: create, find, read, destroy, use-after-free
    tk.C_Login(h, pin=pin)
    code, key = tk.C_GenerateKey(h, 'CKM_AES_KEY_GEN', {'CKA_VALUE_LEN': 32})
    code2, gen2 = tk.C_GenerateKey(h, 'CKM_GENERIC_SECRET_KEY_GEN',
                                   {'CKA_VALUE_LEN': 32})
    tk.C_FindObjectsInit(h, {'CKA_CLASS': 'CKO_SECRET_KEY'})
    found = tk.C_FindObjects(h, 10)[1]
    tk.C_FindObjectsFinal(h)
    attrs = tk.C_GetAttributeValue(h, key, ('CKA_CLASS', 'CKA_KEY_TYPE',
                                            'CKA_VALUE_LEN'))[1]
    sens = tk.C_GetAttributeValue(h, key, ('CKA_VALUE',))[0]
    unk = tk.C_GetAttributeValue(h, key, ('CKA_NO_SUCH_ATTR',))[0]
    destroyed = tk.C_DestroyObject(h, key)
    used = tk.C_GetAttributeValue(h, key, ('CKA_CLASS',))[0]
    collect('object_lifecycle', [
        ('key generated', code == CKR['CKR_OK'] and key > 0),
        ('second key generated', code2 == CKR['CKR_OK'] and gen2 > 0),
        ('find by class', sorted(found) == sorted([key, gen2])),
        ('attributes read', attrs.get('CKA_CLASS') == 'CKO_SECRET_KEY' and
         attrs.get('CKA_KEY_TYPE') == 'CKK_AES'),
        ('sensitive value refused', sens == CKR['CKR_ATTRIBUTE_SENSITIVE']),
        ('unknown attribute', unk == CKR['CKR_ATTRIBUTE_TYPE_INVALID']),
        ('destroy ok', destroyed == CKR['CKR_OK']),
        ('use after destroy', used == CKR['CKR_OBJECT_HANDLE_INVALID']),
    ])

    # level 3 - session/login state machine, including the lockout
    tk2 = VirtualToken(pin='Pin-v17-Strong', max_attempts=3, lockout_s=30.0)
    tk2.C_Initialize()
    s2 = tk2.C_GetSlotList()[1][0]
    h2 = tk2.C_OpenSession(s2, flags=CKF_RW_SESSION)[1]
    hro = tk2.C_OpenSession(s2)[1]
    first_login = tk2.C_Login(h2, pin='Pin-v17-Strong')
    double = tk2.C_Login(h2, pin='Pin-v17-Strong')
    ro_create = tk2.C_CreateObject(hro, {'CKA_CLASS': 'CKO_SECRET_KEY',
                                         'CKA_VALUE': b'x' * 16})[0]
    logout = tk2.C_Logout(h2)
    after_logout = tk2.C_GenerateKey(h2, 'CKM_AES_KEY_GEN',
                                     {'CKA_VALUE_LEN': 32})[0]
    last = None
    for _ in range(3):
        last = tk2.C_Login(h2, pin='Nope-Pin-1')
    relogin = tk2.C_Login(h2, pin='Pin-v17-Strong')
    tk2.C_CloseSession(h2)
    closed = tk2.C_Login(h2, pin='Pin-v17-Strong')
    collect('session_state', [
        ('open two sessions', h2 != hro),
        ('login ok', first_login == CKR['CKR_OK']),
        ('double login', double == CKR['CKR_USER_ALREADY_LOGGED_IN']),
        ('read-only session refuses create', ro_create ==
         CKR['CKR_SESSION_READ_ONLY']),
        ('logout ok', logout == CKR['CKR_OK']),
        ('crypto after logout refused', after_logout ==
         CKR['CKR_USER_NOT_LOGGED_IN']),
        ('lockout after 3 bad pins', last == CKR['CKR_PIN_LOCKED']),
        ('locked out even with good pin', relogin == CKR['CKR_PIN_LOCKED']),
        ('closed session refused', closed == CKR['CKR_SESSION_HANDLE_INVALID']),
    ])

    # level 4 - key isolation: extractable flags, wrap/unwrap, wrong KEK
    tk3 = VirtualToken(pin='Pin-v17-Strong')
    tk3.C_Initialize()
    s3 = tk3.C_GetSlotList()[1][0]
    h3 = tk3.C_OpenSession(s3, flags=CKF_RW_SESSION)[1]
    tk3.C_Login(h3, pin='Pin-v17-Strong')
    kek = tk3.C_GenerateKey(h3, 'CKM_AES_KEY_GEN', {'CKA_VALUE_LEN': 32})[1]
    kek2 = tk3.C_GenerateKey(h3, 'CKM_AES_KEY_GEN', {'CKA_VALUE_LEN': 32})[1]
    sealed = tk3.C_GenerateKey(h3, 'CKM_AES_KEY_GEN',
                               {'CKA_VALUE_LEN': 32,
                                'CKA_EXTRACTABLE': False})[1]
    openk = tk3.C_GenerateKey(h3, 'CKM_AES_KEY_GEN',
                              {'CKA_VALUE_LEN': 32,
                               'CKA_EXTRACTABLE': True})[1]
    refused = tk3.C_WrapKey(h3, 'CKM_AES_KEY_WRAP', kek, sealed)[0]
    wrapped = tk3.C_WrapKey(h3, 'CKM_AES_KEY_WRAP', kek, openk)
    unwrapped = tk3.C_UnwrapKey(h3, 'CKM_AES_KEY_WRAP', kek, wrapped[1],
                                {'CKA_VALUE_LEN': 32})[1]
    wrong = tk3.C_UnwrapKey(h3, 'CKM_AES_KEY_WRAP', kek2, wrapped[1],
                            {'CKA_VALUE_LEN': 32})[0]
    # the unwrapped key must really be the same key: encrypt with the
    # original, decrypt with the unwrapped copy
    tk3.C_EncryptInit(h3, 'CKM_AES_GCM', openk)
    blob = tk3.C_Encrypt(h3, b'key-isolation-proof')[1]
    tk3.C_DecryptInit(h3, 'CKM_AES_GCM', unwrapped)
    plain = tk3.C_Decrypt(h3, blob)
    collect('key_isolation', [
        ('non-extractable refused', refused == CKR['CKR_KEY_UNEXTRACTABLE']),
        ('extractable wrapped', wrapped[0] == CKR['CKR_OK'] and
         len(wrapped[1]) > 32),
        ('unwrap ok', unwrapped > 0),
        ('wrong kek refused', wrong == CKR['CKR_WRAPPED_KEY_INVALID']),
        ('unwrapped key is the same key', plain[0] == CKR['CKR_OK'] and
         plain[1] == b'key-isolation-proof'),
    ])

    # level 5 - mechanism honesty: what the token claims must be true
    info = tk.C_GetInfo()[1]
    tinfo = tk.C_GetTokenInfo(slot)[1]
    mechs = tk.C_GetMechanismList(slot)[1]
    collect('mechanism_honesty', [
        ('hardware flag honest', info['hardware'] is False and
         tinfo['hardware'] is False),
        ('fips flag honest', info['fips_validated'] is False),
        ('mechanisms listed with implementation',
         all(m['implementation'] == 'software' for m in mechs) and
         len(mechs) == len(MECH)),
        ('entry points exposed', len(info['entry_points']) >= 20),
        ('pin policy reported', tinfo['pin_policy']['min_length'] >= 8),
    ])
    ok = all(v['ok'] for v in levels.values())
    return {'levels': levels, 'levels_ok': sum(1 for v in levels.values()
                                               if v['ok']),
            'levels_total': len(levels),
            'checks': sum(v['checks'] for v in levels.values()),
            'passed': sum(v['passed'] for v in levels.values()),
            'ok': ok, 'hardware': False,
            'scope': 'software token; no PKCS#11 device in this environment'}


# =============================================== 3. LMS production profile
PRODUCTION_HEIGHT = 10          # 2^10 = 1024 one-time signatures


def lms_production(root, name='lms-prod', height=PRODUCTION_HEIGHT):
    """Build/load the production LMS key (h=10) and measure what it costs.

    Persisted, so the (expensive) tree build is paid once per key root and
    the one-time-index discipline runs through the real state file.
    """
    from . import pqlink as P
    t0 = time.perf_counter()
    lms, pub, state, state_p = P.load_or_create(root, name=name,
                                                height=int(height))
    keygen_s = time.perf_counter() - t0
    before = int(state['index'])
    msg = b'lms-production-profile-%d' % before
    sig, new_state = P.sign_stateful(lms, state, state_p, msg)
    # LMS.verify returns a RESULT DICT, so a bare bool() is always True -
    # the harness has to read ['ok'] explicitly (this was a real bug caught
    # here: bool(dict) made a broken signature look valid)
    vr = P.LMS.verify(pub['root'], msg, sig)
    ok = bool(isinstance(vr, dict) and vr.get('ok'))
    badr = P.LMS.verify(pub['root'], b'other-message', sig)
    bad = bool(isinstance(badr, dict) and badr.get('ok'))
    sig_bytes = (sum(len(bytes.fromhex(x)) for x in sig['sig']) +
                 sum(len(bytes.fromhex(x)) for x in sig['auth']))
    return {'root_hash': pub['root'][:32], 'height': pub['height'],
            'max_signatures': pub['max_signatures'],
            'used_before': before, 'used_after': int(new_state['index']),
            'keygen_seconds': round(keygen_s, 3),
            'signature_bytes': sig_bytes, 'verified': ok,
            'rejects_other_message': (not bad),
            'state_path': str(state_p),
            'ok': bool(ok and not bad and pub['max_signatures'] ==
                       (1 << int(height)) and
                       int(new_state['index']) == before + 1)}
