# qc: unified queue + quantum channel
# - MessageBus: memory | file (durable, cross-process) | redis (fakeredis fallback)
#   file backend is transactional: put fsyncs before an atomic os.replace, and
#   get uses an inproc claim protocol (delivery == deletion; a crash between
#   claim and delete is recovered and re-delivered => at-least-once).
# - QuantumChannel: frames authenticated with HMAC-SHA256 (channel key), crc32
#   fast path; channel keys live encrypted at rest under the KeyVault master.
#   enc=True additionally AEAD-encrypts payloads (AES-256-GCM) in frames.
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import zlib
from collections import deque
from pathlib import Path

from .keys import KeyVault, KeyVaultError

_AESGCM = None


def probe_redis_store(url=None, timeout=2.0):
    """Connect the redis store for queue/2PC traffic (v0.16 explicit).

    url given -> try, in order:
      1. the official redis-py client against the endpoint ('real-redis');
      2. the self-built RESP2 client (papercrane.unified.redis_server
         MiniRedisClient) against the endpoint ('self-redis') - so a real
         TCP redis round-trip works with a redis we own;
      3. otherwise a clear 'unreachable:<reason>' report (never a silent
         fallback).
    url None -> bundled fakeredis store ('fakeredis', deterministic).

    Returns (store, kind); store is None on 'unreachable'. Shared-store
    semantics are identical for every kind: each bus that receives the
    SAME store object sees the same keyspace, exactly what a real redis
    server provides to all of its clients."""
    if url:
        try:
            import redis  # type: ignore
            store = redis.Redis.from_url(url,
                                         socket_connect_timeout=timeout)
            store.ping()
            return store, 'real-redis'
        except Exception:
            pass
        try:
            from .redis_server import MiniRedisClient
            import urllib.parse as _up
            pr = _up.urlparse(url)
            store = MiniRedisClient(host=pr.hostname or '127.0.0.1',
                                    port=pr.port or 6379,
                                    timeout=timeout)
            store.ping()
            return store, 'self-redis'
        except Exception as e:
            return None, 'unreachable:%s' % str(e)[:80]
    try:
        import fakeredis  # type: ignore
        return fakeredis.FakeStrictRedis(), 'fakeredis'
    except Exception as e:
        return None, 'fakeredis-missing:%s' % str(e)[:80]


def _get_aesgcm():
    """Lazily import AESGCM (enc=True requires cryptography)."""
    global _AESGCM
    if _AESGCM is None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except Exception as exc:  # pragma: no cover
            raise QuantumChannel.Error(
                'payload encryption requires the cryptography package '
                '(pip install cryptography): %s' % exc)
        _AESGCM = AESGCM
    return _AESGCM


def _crc(obj) -> str:
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return '%08x' % (zlib.crc32(blob) & 0xffffffff)


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')


def _mac(key: bytes, payload) -> str:
    return hmac.new(key, _canon(payload), hashlib.sha256).hexdigest()


class MessageBus:
    """Unified queue with three backends:
      memory: in-process deque (fast, tests)
      file:   durable directory store, safe across processes
      redis:  real redis or fakeredis list
    Every op is mirrored to a jsonl audit under <root>/<name>.jsonl.

    File backend transactionality: put fsyncs the payload then publishes with
    an atomic os.replace. get first sweeps the inproc dir (crash recovery),
    then claims the oldest queued message. A claim acquires an O_EXCL marker
    file (atomic on every OS - Windows renames can double-succeed, markers
    cannot), moves the message under that ownership into the inproc dir and
    only then parses it; delivery is completed by deleting the message file.
    A crash between claim and delete leaves the message in inproc where a
    later recover() (each get start) moves it back -> at-least-once."""

    class Error(Exception):
        pass

    def __init__(self, root, name, kind='file', url=None, sec=None,
                 subject=None, redis_store=None, prefix=''):
        self.root = Path(root)
        self.name = str(name)
        self.kind = kind
        self.url = url
        self.prefix = str(prefix or '')   # global redis namespace
        self._sec = sec
        self._subject = subject
        self.root.mkdir(parents=True, exist_ok=True)
        self._mem = deque()
        self._lock = threading.RLock()
        self._audit = self.root / (self.name + '.jsonl')
        self._fdir = None
        self._inproc = None
        self._redis = None
        self._recovered = 0
        self._consumer = None  # cached ExactlyOnceConsumer (see consumer())
        if kind == 'file':
            self._fdir = self.root / 'fq' / self.name
            self._fdir.mkdir(parents=True, exist_ok=True)
            self._inproc = self._fdir / 'inproc'
            self._inproc.mkdir(parents=True, exist_ok=True)
        elif kind == 'redis':
            if redis_store is not None:
                # v0.15: explicit shared store injection - every bus that
                # receives the same store sees the same keyspace (exactly
                # what a real redis server gives all of its clients).
                self._redis = redis_store
            else:
                try:
                    import redis  # type: ignore
                    self._redis = (redis.Redis.from_url(url)
                                   if url else None)
                except Exception:
                    self._redis = None
                if self._redis is None:
                    import fakeredis  # type: ignore
                    self._redis = fakeredis.FakeStrictRedis()

    @property
    def file_dir(self):
        """Queue directory for the file backend (None for memory/redis).
        Exposed so external coordinators (tx.TxManager) can place staged /
        prepared transaction files below the live queue dir where the bus's
        get() (top-level *.msg scan) never sees them."""
        return self._fdir

    def _list_key(self):
        return self.prefix + 'pc:queue:' + self.name

    def _audit_write(self, blob):
        with self._lock:
            with open(str(self._audit), 'a', encoding='utf-8') as f:
                f.write(blob + chr(10))

    def _g(self, right):
        if self._sec is not None and self._subject is not None:
            self._sec.guard(self._subject, 'queue', str(self.name), right,
                            action='queue.' + right.lower())

    def put(self, msg: dict) -> str:
        self._g('WRITE')
        msg = dict(msg)
        msg.setdefault('mid', self.name + '-' + str(time.time_ns()))
        msg.setdefault('ts', time.time())
        blob = json.dumps(msg, ensure_ascii=False)
        if self._redis is not None:
            self._redis.lpush(self._list_key(), blob)
        elif self._fdir is not None:
            fn = '%020d-%s.msg' % (time.time_ns(), secrets.token_hex(6))
            p = self._fdir / fn
            tmp = self._fdir / (fn + '.tmp')
            # transactional publish: durable file content first, then the
            # atomic rename that makes the message visible in the queue.
            with open(str(tmp), 'w', encoding='utf-8') as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
            os.replace(str(tmp), str(p))  # atomic publish
        else:
            with self._lock:
                self._mem.append(blob)
        self._audit_write(blob)
        return str(msg['mid'])

    # ------------------------------------------------------- claim protocol
    def _marker(self, fname):
        return self._inproc / (fname + '.lock')

    def _claim(self, f):
        """Exclusively claim queued file f. Returns the inproc payload path on
        success, None when another consumer owns the message right now."""
        marker = self._marker(f.name)
        try:
            fd = os.open(str(marker),
                         os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except (FileExistsError, OSError):
            return None  # already claimed by someone else (active or stale)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as mh:
                mh.write(f.name + chr(10))
        except OSError:
            pass
        dst = self._inproc / f.name
        try:
            os.replace(str(f), str(dst))
        except (FileNotFoundError, OSError):
            try:
                marker.unlink()
            except OSError:
                pass
            return None
        # refresh mtime: recovery grace counts from claim time, not put time
        try:
            os.utime(str(dst), None)
        except OSError:
            pass
        return dst

    def _release_claim(self, claimed):
        """Drop the marker that guards a claimed message file."""
        try:
            self._marker(claimed.name).unlink()
        except OSError:
            pass

    def recover(self, ttl_s=60.0):
        """Move claimed-but-unfinished messages back into the queue.

        Any message file sitting in the inproc dir longer than ttl_s (measured
        from its mtime, refreshed at claim time) belonged to a consumer that
        crashed between claim and delete; moving it back re-delivers it
        (at-least-once). Stale claim markers are cleaned up the same way.
        Returns how many messages were recovered."""
        if self._fdir is None or self._inproc is None:
            return 0
        count = 0
        # 1) stale claimed payloads -> back into the queue
        try:
            stale = [f for f in self._inproc.glob('*.msg')
                     if self._older_than(f, ttl_s)]
        except OSError:
            stale = []
        for f in stale:
            try:
                os.replace(str(f), str(self._fdir / f.name))
                count += 1
            except FileNotFoundError:
                continue  # another consumer already recovered it
            except OSError:
                continue
            self._release_claim(f)
        # 2) stale markers (crash between marker-create and payload move, or
        #    marker left behind after a delivery) -> remove the marker only
        try:
            stale_m = [m for m in self._inproc.glob('*.lock')
                       if self._older_than(m, ttl_s)]
        except OSError:
            stale_m = []
        for m in stale_m:
            fname = m.name[:-len('.lock')]
            if (self._inproc / fname).exists() and                     not self._older_than(self._inproc / fname, ttl_s):
                continue  # claim still in progress (payload freshly moved)
            try:
                m.unlink()
            except OSError:
                pass
        if count:
            with self._lock:
                self._recovered += count
            self._audit_write(json.dumps(
                {'ev': 'queue.recovered', 'queue': self.name,
                 'count': count, 'ts': time.time()}, ensure_ascii=False))
        return count

    @staticmethod
    def _older_than(f, ttl_s):
        try:
            return time.time() - f.stat().st_mtime >= ttl_s
        except OSError:
            return False

    def get(self, timeout=1.0):
        """Pop next message (FIFO). Returns None on timeout.

        File backend: at-least-once via the claim handshake above - a crash
        between claim and delete is undone by recover() at the start of the
        next get (re-delivery)."""
        self._g('WRITE')
        if self._fdir is not None:
            self.recover()
        end = time.time() + timeout
        while time.time() < end:
            if self._redis is not None:
                item = self._redis.brpop(self._list_key(), timeout=1)
                if item:
                    return json.loads(item[1].decode('utf-8'))
            elif self._fdir is not None:
                claimed = None
                for f in sorted(self._fdir.glob('*.msg')):
                    dst = self._claim(f)
                    if dst is not None:
                        claimed = dst
                        break
                if claimed is None:
                    time.sleep(0.02)
                    continue
                try:
                    txt = claimed.read_text(encoding='utf-8')
                    msg = json.loads(txt)
                except Exception:
                    # unparsable - drop it and try the next message
                    try:
                        claimed.unlink()
                    except OSError:
                        pass
                    self._release_claim(claimed)
                    continue
                # delivery: deletion of the claimed message file
                try:
                    claimed.unlink()
                except OSError:
                    pass
                self._release_claim(claimed)
                return msg
            else:
                with self._lock:
                    if self._mem:
                        return json.loads(self._mem.popleft())
            time.sleep(0.02)
        return None

    def stats(self):
        self._g('READ')
        depth = 0
        inproc = 0
        if self._redis is not None:
            depth = int(self._redis.llen(self._list_key()) or 0)
        elif self._fdir is not None:
            depth = len(list(self._fdir.glob('*.msg')))
            try:
                inproc = len(list(self._inproc.glob('*.msg')))
            except OSError:
                inproc = 0
        else:
            with self._lock:
                depth = len(self._mem)
        with self._lock:
            recovered = self._recovered
        audit_n = 0
        if self._audit.exists():
            audit_n = sum(1 for _ in open(str(self._audit), encoding='utf-8'))
        return {'queue': self.name, 'kind': self.kind, 'depth': depth,
                'inproc': inproc, 'recovered': recovered,
                'audited_total': audit_n}


    def consumer(self):
        """Effectively-once consumer bound to this bus (cached)."""
        if getattr(self, '_consumer', None) is None:
            self._consumer = ExactlyOnceConsumer(self)
        return self._consumer

    def subscribe(self, callback, interval=0.5, max_calls=0, timeout=1.0):
        """Subscription: poll get() in a daemon thread; callback(msg)."""
        stop = threading.Event()
        state = {'count': 0}

        def _loop():
            while not stop.is_set():
                msg = self.get(timeout)
                if msg is not None:
                    state['count'] += 1
                    try:
                        callback(msg)
                    except Exception:
                        pass
                    if max_calls and state['count'] >= max_calls:
                        break
                else:
                    stop.wait(interval)

        t = threading.Thread(target=_loop, daemon=True)
        t.start()
        return {'thread': t, 'stop': stop, 'state': state}

    def clear(self):
        if self._redis is not None:
            self._redis.delete(self._list_key())
        elif self._fdir is not None:
            for f in list(self._fdir.glob('*.msg')):
                try:
                    f.unlink()
                except OSError:
                    pass
            for f in list(self._inproc.glob('*')):
                try:
                    f.unlink()
                except OSError:
                    pass
        else:
            with self._lock:
                self._mem.clear()
        return True

    def consumer(self):
        """Cached ExactlyOnceConsumer over this bus (attribute _consumer).
        A single shared consumer instance is created per bus on first call and
        reused afterwards."""
        with self._lock:
            if self._consumer is None:
                self._consumer = ExactlyOnceConsumer(self)
            return self._consumer


class ExactlyOnceConsumer:
    """Exactly-once consumer helper on top of the at-least-once MessageBus.

    Every message returned to the caller is first durably recorded in an
    append-only ack log (one mid per line, fsync'ed). The at-least-once bus
    re-delivers a message when a consumer crashed between claim and delete;
    the ack log lets a (possibly fresh) consumer recognise such a redelivery
    as already processed and skip it, so each mid is handed out at most once
    -> exactly-once from the application's point of view.

    Ack log location (default <bus.root>/acks/<bus.name>.jsonl):
      * ack_store=None   -> <bus.root>/acks/<bus.name>.jsonl
      * ack_store=Path   -> a plain directory; the log file is
                            <ack_store>/<bus.name>.jsonl
      * ack_store=MessageBus -> a durable acks bus (e.g. name 'acks'); each
                            processed mid is put on that bus (queue-scoped),
                            shared across consumers/processes.
    Only the most recent 100000 acked mids are kept in memory."""

    class Error(Exception):
        pass

    _MAX_ACKS = 100000

    def __init__(self, bus, ack_store=None):
        self._bus = bus
        self._lock = threading.Lock()
        self._consumed = 0
        self._deduped = 0
        self._mids = None          # lazily loaded in-memory seen-set
        self._ack_bus = None
        self._acks_file = None
        if isinstance(ack_store, MessageBus):
            self._ack_bus = ack_store
        elif ack_store is None:
            self._acks_file = bus.root / 'acks' / (bus.name + '.jsonl')
        else:
            self._acks_file = Path(ack_store) / (bus.name + '.jsonl')

    # ------------------------------------------------------------ ack log
    def _keep(self, entry):
        """Extract the mid from a stored ack entry, or None. Entries written
        to a shared acks bus carry a 'queue' tag; only mids of our bus pass."""
        if not isinstance(entry, dict):
            return None
        q = entry.get('queue')
        if q is not None and str(q) != self._bus.name:
            return None
        mid = entry.get('mid')
        return mid if isinstance(mid, str) else None

    def _scan_ack_log(self):
        """Mids already durable in the ack log, newest-last, capped at
        _MAX_ACKS entries so memory stays bounded."""
        ab = self._ack_bus
        if ab is not None:
            out = []
            if ab._fdir is not None:
                files = sorted(ab._fdir.glob('*.msg'))
                for f in files:
                    try:
                        entry = json.loads(f.read_text(encoding='utf-8'))
                    except Exception:
                        continue
                    mid = self._keep(entry)
                    if mid is not None:
                        out.append(mid)
            elif ab._redis is not None:
                items = ab._redis.lrange(ab._list_key(), 0, -1) or []
                for raw in reversed(items):  # oldest -> newest
                    try:
                        entry = json.loads(raw.decode('utf-8'))
                    except Exception:
                        continue
                    mid = self._keep(entry)
                    if mid is not None:
                        out.append(mid)
            else:
                with ab._lock:
                    blobs = list(ab._mem)
                for blob in blobs:  # oldest -> newest
                    try:
                        entry = json.loads(blob)
                    except Exception:
                        continue
                    mid = self._keep(entry)
                    if mid is not None:
                        out.append(mid)
            return out[-self._MAX_ACKS:]
        if self._acks_file is None or not self._acks_file.exists():
            return []
        try:
            lines = self._acks_file.read_text(
                encoding='utf-8').splitlines()
        except OSError:
            return []
        return lines[-self._MAX_ACKS:]

    def _load_mids(self):
        """Lazily load the in-memory seen-set from the ack log (once)."""
        if self._mids is None:
            self._mids = set(self._scan_ack_log())
        return self._mids

    def _seen(self, mid):
        with self._lock:
            return mid in self._load_mids()

    def _mark_seen(self, mid):
        """Durably append mid to the ack log (flush + fsync), then keep it in
        the in-memory set. Caller holds self._lock."""
        ab = self._ack_bus
        if ab is not None:
            ab.put({'queue': self._bus.name, 'mid': mid, 'ts': time.time()})
        else:
            p = self._acks_file
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(str(p), 'a', encoding='utf-8') as f:
                f.write(mid + chr(10))
                f.flush()
                os.fsync(f.fileno())
        self._load_mids().add(mid)

    # ----------------------------------------------------------------- get
    def get(self, timeout=1.0, dedupe=True):
        """Next message, or None after timeout. dedupe=True (default) marks
        each returned mid as seen before returning it and skips redeliveries
        of already-seen mids (exactly-once). dedupe=False is a plain passthrough
        to MessageBus.get (at-least-once)."""
        if not dedupe:
            return self._bus.get(timeout=timeout)
        while True:
            msg = self._bus.get(timeout=timeout)
            if msg is None:
                return None
            mid = msg.get('mid')
            if not isinstance(mid, str):
                # no dedupe key available: hand it over untouched
                with self._lock:
                    self._consumed += 1
                return msg
            with self._lock:
                if mid in self._load_mids():
                    self._deduped += 1
                    continue  # redelivery of an already-processed mid: skip
                try:
                    self._mark_seen(mid)  # durable before the caller sees it
                except OSError:
                    raise
                self._consumed += 1
                return msg

    # --------------------------------------------------------------- stats
    def stats(self):
        with self._lock:
            if self._acks_file is not None:
                ack_loc = str(self._acks_file)
            else:
                ack_loc = '%s (acks via MessageBus %r)' % (
                    self._bus.root / 'acks' / (self._bus.name + '.jsonl'),
                    self._ack_bus.name)
            return {'consumed': self._consumed, 'deduped': self._deduped,
                    'acks_file': ack_loc}




class ExactlyOnceConsumer:
    """Effectively-once consumer: ack mid durably before delivery;
    redelivered (already-acked) mids are skipped (crash replay dedupe)."""

    def __init__(self, bus, ack_store=None):
        self.bus = bus
        self._ack_bus = None
        if ack_store is None:
            base = Path(getattr(bus, 'root', None))
            self._ack = (base / 'acks' / (str(bus.name) + '.jsonl')
                         if base else None)
        elif isinstance(ack_store, MessageBus):
            self._ack_bus = ack_store
            self._ack = None
        else:
            self._ack = Path(ack_store) / (str(bus.name) + '.jsonl')
        self._seen = None
        self._lock = threading.Lock()
        self._consumed = 0
        self._deduped = 0

    def _load_seen(self):
        if self._seen is not None:
            return
        s = set()
        if self._ack is not None and self._ack.exists():
            for ln in open(str(self._ack), encoding='utf-8'):
                mid = ln.strip()
                if mid:
                    s.add(mid)
        self._seen = s

    def _ack_write(self, mid):
        if self._ack is not None:
            self._ack.parent.mkdir(parents=True, exist_ok=True)
            with open(str(self._ack), 'a', encoding='utf-8') as fh:
                fh.write(str(mid) + chr(10))
                fh.flush()
                import os as _os
                _os.fsync(fh.fileno())
        elif self._ack_bus is not None:
            self._ack_bus.put({'queue': self.bus.name, 'mid': str(mid)})

    def get(self, timeout=1.0, dedupe=True):
        """Next message; dedupe=True skips already-acked mids."""
        import time as _t
        end = _t.time() + timeout
        while True:
            msg = self.bus.get(max(0.2, min(1.0, timeout)))
            if msg is None:
                if _t.time() >= end:
                    return None
                continue
            if not dedupe:
                return msg
            mid = msg.get('mid')
            with self._lock:
                self._load_seen()
                if mid in self._seen:
                    self._deduped += 1
                    continue
                self._ack_write(mid)
                self._seen.add(mid)
                self._consumed += 1
            return msg

    def stats(self):
        with self._lock:
            self._load_seen()
            return {'consumed': self._consumed, 'deduped': self._deduped,
                    'acks_file': (str(self._ack) if self._ack is not None
                                  else 'acks-bus')}

class QuantumChannel:
    """Quantum-communication facade on the unified bus. Every frame carries
    crc32 (fast checksum) + HMAC-SHA256 (keyed authentication); channel keys
    are stored encrypted at rest by the KeyVault and rotated on policy. With
    enc=True the payload is additionally AEAD-encrypted (AES-256-GCM) inside
    the frame and crc/mac are computed over the stored ciphertext, so no
    plaintext ever hits disk or the wire. When quantum_comm is importable the
    sender also stores the payload as a real QuantumSQL row (quantum log),
    else jsonl audit."""

    class Error(Exception):
        pass

    def __init__(self, root, name, kind='file', url=None, key=None,
                 sec=None, subject=None, enc=False):
        self.root = Path(root)
        self.name = str(name)
        self._sec = sec
        self._subject = subject
        self.bus = MessageBus(root, name, kind=kind, url=url, sec=sec,
                              subject=subject)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / 'keys').mkdir(parents=True, exist_ok=True)
        self._key_path = self.root / 'keys' / (name + '.key')
        self._enc = bool(enc)
        self._vault = None
        if key is not None:
            # explicit caller-provided key: bypass the vault, not persisted
            # C4: when the vault policy requires persisted explicit keys,
            # this bypass mode is BLOCKED (import via KeyVault instead).
            try:
                _pol = KeyVault(self.root).explicit_key_policy()
                if _pol.get('require_persist'):
                    raise QuantumChannel.Error(
                        'explicit key non-persist mode is BLOCKED by vault '
                        'policy (explicit_key_persist_required); import the '
                        'key via KeyVault.import_explicit_key(...)')
            except QuantumChannel.Error:
                raise
            except Exception:
                pass  # no vault policy here - explicit key allowed
            self._key = key if isinstance(key, bytes) else key.encode('utf-8')
            self._old_keys = []
        else:
            try:
                self._vault = KeyVault(self.root)
            except KeyVaultError as exc:
                raise QuantumChannel.Error('key vault unavailable: %s' % exc)
            self._key = self._vault.get_channel_key(self.name)
            self._old_keys = None
        if self._enc:
            _get_aesgcm()  # clear QuantumChannel.Error when cryptography is absent
        self._keys = None            # [current] + retained old keys
        self._klock = threading.Lock()
        self._qsql = None
        self._qsql_path = self.root / (name + '_quantum.sqlite')
        self._init_quantum_log()

    # ------------------------------------------------------------- key chain
    def _archives(self):
        """[current key] + retained old keys (newest first, grace window)."""
        if self._vault is not None:
            return self._vault.channel_key_history(self.name)
        return [self._key] + list(self._old_keys or [])

    def _key_chain(self):
        """[current key] + retained old keys (newest first, grace window)."""
        with self._klock:
            if self._keys is None:
                self._keys = self._archives()
            return list(self._keys)

    def _maybe_auto_rotate(self):
        """Policy-driven rotation: rotate at the next send once the current
        key is older than rotate_days (channel key age, not the master)."""
        if self._vault is None:
            return
        try:
            rd = int((self._vault.policy_info(self.name) or {}).get(
                'rotate_days') or 0)
        except Exception:
            rd = 0
        if rd <= 0:
            return
        try:
            info = self._vault.channel_key_info(self.name)
            if info.get('age_s', 0) > rd * 86400.0:
                self.rotate_key()
        except Exception:
            pass  # rotation must never break a send

    def rotate_key(self):
        """Rotate the channel key (NT-like scheduled key rotation).

        The current key file becomes <name>.key.<epoch> (last 3 old keys
        retained, all encrypted at rest), and a fresh 32-byte random key
        becomes current. Frames already in flight keep verifying against the
        retained old keys. Returns {'key_id', 'kept_old', 'rotated_at'}."""
        self._g('MANAGE')
        if self._vault is not None:
            res = self._vault.rotate_channel_key(self.name, keep=3)
            with self._klock:
                self._key = self._vault.get_channel_key(self.name)
                self._keys = None
            res['key_id'] = hashlib.sha256(self._key).hexdigest()[:8]
            return res
        # explicit in-memory key (not persisted): keep old keys in memory only
        with self._klock:
            if self._old_keys is None:
                self._old_keys = []
            self._old_keys.insert(0, self._key)
            del self._old_keys[3:]
            self._key = secrets.token_bytes(32)
            self._keys = [self._key] + list(self._old_keys)
        return {'key_id': hashlib.sha256(self._key).hexdigest()[:8],
                'rotated_at': time.time(),
                'kept_old': len(self._old_keys)}

    # ------------------------------------------------------------ quantum log
    def _init_quantum_log(self):
        try:
            from quantum_comm import QuantumSQL
            from quantum_comm.backends.storage import StorageBackend
            self._qsql = QuantumSQL(
                db_name='qc_' + self.name,
                rng=None,
                storage=StorageBackend(kind='sqlite',
                                       path=str(self._qsql_path)))
            try:
                self._qsql.execute('CREATE TABLE qc_log (data JSON)')
            except Exception:
                # table already exists from an earlier process - probe it
                self._qsql.execute('SELECT * FROM qc_log')
        except Exception:
            self._qsql = None

    def _g(self, right):
        if self._sec is not None and self._subject is not None:
            self._sec.guard(self._subject, 'channel', str(self.name), right,
                            action='channel.' + right.lower())

    # ------------------------------------------------------------------ send
    def send(self, payload, src='pc', priority='NORMAL'):
        self._g('WRITE')
        self._maybe_auto_rotate()
        mid = self.name + '-' + str(time.time_ns())
        src = str(src)
        priority = str(priority)
        if self._enc:
            # AEAD payload encryption: nonce(12) + ciphertext+tag, b64'ed.
            # crc/mac are computed over the stored payload_enc so a receiver
            # authenticates before it ever sees plaintext.
            aad = (mid + src + priority).encode('utf-8')
            nonce = secrets.token_bytes(12)
            ct = _get_aesgcm()(self._key).encrypt(
                nonce, _canon(payload), aad)
            pe = base64.b64encode(nonce + ct).decode('ascii')
            frame = {'mid': mid, 'ts': time.time(), 'src': src,
                     'priority': priority, 'payload_enc': pe,
                     'crc': _crc(pe), 'mac': _mac(self._key, pe)}
        else:
            frame = {'mid': mid, 'ts': time.time(), 'src': src,
                     'priority': priority, 'payload': payload,
                     'crc': _crc(payload), 'mac': _mac(self._key, payload)}
        self.bus.put(frame)
        if self._qsql is not None:
            try:
                if self._enc:
                    row = json.dumps({'mid': frame['mid'],
                                      'payload_enc': frame['payload_enc']},
                                     ensure_ascii=False)
                else:
                    row = json.dumps({'mid': frame['mid'], 'payload': payload},
                                     ensure_ascii=False)
                self._qsql.execute('INSERT INTO qc_log VALUES (' + row + ')')
            except Exception:
                pass
        return mid

    # ------------------------------------------------------------------ recv
    def recv(self, timeout=2.0, verify=True):
        """Receive next frame; crc or HMAC mismatch raises QuantumChannel.Error
        (frame consumed). verify=False skips integrity checking (encrypted
        frames still have to be decrypted before the payload can be returned;
        a failed AEAD authentication raises QuantumChannel.Error)."""
        self._g('WRITE')
        frame = self.bus.get(timeout=timeout)
        if frame is None:
            return None
        if isinstance(frame.get('payload_enc'), str):
            return self._recv_enc(frame, verify)
        payload = frame.get('payload')
        if verify:
            if frame.get('crc') != _crc(payload):
                raise QuantumChannel.Error(
                    'crc mismatch on %s' % frame.get('mid'))
            # accept the current key OR any retained old key (rotation
            # grace period for frames that were already in flight)
            ok_mac = False
            for k in self._key_chain():
                if frame.get('mac') == _mac(k, payload):
                    ok_mac = True
                    break
            if not ok_mac:
                raise QuantumChannel.Error(
                    'hmac mismatch on %s (tampered or foreign key)'
                    % frame.get('mid'))
        return {'mid': frame.get('mid'), 'src': frame.get('src'),
                'priority': frame.get('priority'), 'payload': payload}

    def _recv_enc(self, frame, verify):
        mid = frame.get('mid')
        pe = frame['payload_enc']
        chain = self._key_chain()
        if verify:
            if frame.get('crc') != _crc(pe):
                raise QuantumChannel.Error('crc mismatch on %s' % mid)
            key = None
            for k in chain:
                if frame.get('mac') == _mac(k, pe):
                    key = k
                    break
            if key is None:
                raise QuantumChannel.Error(
                    'hmac mismatch on %s (tampered or foreign key)' % mid)
        else:
            key = None
        # aad mirrors the sender: mid+src+priority concatenated
        aad = ('%s%s%s' % (frame.get('mid') or '', frame.get('src') or '',
                            frame.get('priority') or '')).encode('utf-8')
        try:
            raw = base64.b64decode(pe)
            if len(raw) <= 12:
                raise ValueError('payload_enc too short')
            nonce, data = raw[:12], raw[12:]
        except Exception:
            raise QuantumChannel.Error(
                'aead auth failed on %s (bad payload_enc)' % mid)
        candidates = [key] if key is not None else chain
        pt = None
        for k in candidates:
            try:
                pt = _get_aesgcm()(k).decrypt(nonce, data, aad)
                break
            except Exception:
                continue
        if pt is None:
            raise QuantumChannel.Error(
                'aead auth failed on %s (tampered ciphertext or wrong key)'
                % mid)
        try:
            payload = json.loads(pt.decode('utf-8'))
        except Exception:
            raise QuantumChannel.Error(
                'aead auth failed on %s (undecodable plaintext)' % mid)
        return {'mid': frame.get('mid'), 'src': frame.get('src'),
                'priority': frame.get('priority'), 'payload': payload}

    # ----------------------------------------------------------------- stats
    def stats(self):
        s = self.bus.stats()
        s['quantum_log'] = self._qsql is not None
        s['mac'] = 'hmac-sha256'
        s['enc'] = bool(self._enc)
        with self._klock:
            cur_key = self._key
        if self._vault is not None:
            try:
                info = self._vault.channel_key_info(self.name)
                key_id = info['key_id']
                age = info['age_s']
                nxt = info['next_rotate_in_s']
                kept = max(0, len(self._vault.channel_key_history(self.name))
                           - 1)
            except KeyVaultError:
                key_id = hashlib.sha256(cur_key).hexdigest()[:8]
                age = 0.0
                nxt = None
                kept = max(0, len(self._key_chain()) - 1)
        else:
            key_id = hashlib.sha256(cur_key).hexdigest()[:8]
            try:
                age = time.time() - self._key_path.stat().st_mtime
            except OSError:
                age = 0.0
            nxt = None
            kept = max(0, len(self._key_chain()) - 1)
        s['key_id'] = key_id
        s['key_age_seconds'] = round(age, 3)
        s['next_rotate_in_s'] = nxt
        s['keys_kept'] = kept
        return s