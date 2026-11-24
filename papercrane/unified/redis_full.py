# redis_full.py - papercrane.unified FULL self-built redis (v1.0.0).
#
# redis_server.py ships the lightweight RESP2 core (lists + the ops the
# queue/2PC layers need). This module is the complete data-type and
# operational surface, reusing that module's wire codec so both servers
# speak exactly the same protocol:
#
#   types    strings | lists | hashes | sets | sorted sets
#   keys     DEL EXISTS TYPE KEYS SCAN DBSIZE EXPIRE TTL PERSIST RENAME
#   strings  SET(+EX/NX/XX) GET MGET MSET INCR DECR INCRBY DECRBY APPEND
#            STRLEN SETEX GETSET
#   lists    LPUSH RPUSH LPOP RPOP BLPOP BRPOP RPOPLPUSH LRANGE LLEN
#            LINDEX LSET
#   hashes   HSET HGET HDEL HGETALL HKEYS HVALS HLEN HEXISTS HINCRBY
#   sets     SADD SREM SMEMBERS SISMEMBER SCARD SPOP
#   zsets    ZADD ZRANGE ZREVRANGE ZRANGEBYSCORE ZSCORE ZINCRBY ZREM ZCARD
#   pub/sub  PUBLISH SUBSCRIBE PSUBSCRIBE UNSUBSCRIBE (server push)
#   tx       MULTI EXEC DISCARD WATCH
#   server   PING ECHO AUTH SELECT INFO TIME SAVE BGREWRITEAOF FLUSHDB
#            FLUSHALL COMMAND
#
# Durability: optional AOF (aof=path) - every write is appended in RESP
# form and replayed on start. Expiry: lazy + 1s active sweep.
# FullRedisClient is the matching client (generic execute() plus typed
# helpers), and probe_redis_store() accepts either client type.
from __future__ import annotations

import fnmatch
import json
import os
import socketserver
import threading
import time
from collections import deque
from pathlib import Path

from .redis_server import _b, _read_command

CRLF = bytes((13, 10))


def _s(v):
    return v.decode('utf-8', 'replace') if isinstance(v, bytes) else str(v)


def _enc_int(n):
    return b':' + str(int(n)).encode('utf-8') + CRLF


def _enc_bulk(v):
    if v is None:
        return b'$-1' + CRLF
    vb = _b(v)
    return b'$' + str(len(vb)).encode('utf-8') + CRLF + vb + CRLF


def _enc_arr(items):
    return (b'*' + str(len(items)).encode('utf-8') + CRLF
            + b''.join(items))


def _enc_simple(txt):
    return b'+' + _b(txt) + CRLF


def _enc_err(msg):
    return b'-ERR ' + _b(msg) + CRLF


def _encode_cmd(args):
    parts = [b'*' + str(len(args)).encode('utf-8') + CRLF]
    for a in args:
        ab = _b(a)
        parts.append(b'$' + str(len(ab)).encode('utf-8') + CRLF + ab + CRLF)
    return b''.join(parts)

# key-taking commands -> how many leading args are keys ('all' = every arg
# is a key, 'pairs' = MSET-style arg0/arg2/...). ACL key patterns are
# enforced against every one of them.
KEY_ARGS = {
    'get': 1, 'set': 1, 'setex': 1, 'getset': 1, 'incr': 1, 'decr': 1,
    'incrby': 1, 'decrby': 1, 'append': 1, 'strlen': 1, 'type': 1,
    'expire': 1, 'ttl': 1, 'persist': 1, 'rename': 2, 'lpush': 1,
    'rpush': 1, 'lpop': 1, 'rpop': 1, 'llen': 1, 'lrange': 1,
    'lindex': 1, 'lset': 1, 'rpoplpush': 2, 'blpop': 'all', 'brpop': 'all',
    'hset': 1, 'hget': 1, 'hdel': 1, 'hgetall': 1, 'hkeys': 1, 'hvals': 1,
    'hlen': 1, 'hexists': 1, 'hincrby': 1, 'sadd': 1, 'srem': 1,
    'smembers': 1, 'sismember': 1, 'scard': 1, 'spop': 1, 'zadd': 1,
    'zrange': 1, 'zrevrange': 1, 'zrangebyscore': 1, 'zscore': 1,
    'zincrby': 1, 'zrem': 1, 'zcard': 1, 'del': 'all', 'exists': 'all',
    'mget': 'all', 'mset': 'pairs',
}


class _AofConn:
    """Connection state used while replaying the AOF (no push target)."""

    def __init__(self, db=0):
        self.db = int(db)
        self.authed = True
        self.acl_user = 'default'   # replay must not trip the ACL gate
        self.multi = False
        self.queue = []
        self.channels = []
        self.replaying = True
        self.server = None

    def push(self, data):
        pass


WRITE_CMDS = {
    b'SET', b'SETEX', b'GETSET', b'MSET', b'INCR', b'DECR', b'INCRBY',
    b'DECRBY', b'APPEND', b'DEL', b'EXPIRE', b'PERSIST', b'RENAME',
    b'LPUSH', b'RPUSH', b'LPOP', b'RPOP', b'RPOPLPUSH', b'LSET',
    b'HSET', b'HDEL', b'HINCRBY', b'SADD', b'SREM', b'SPOP', b'ZADD',
    b'ZINCRBY', b'ZREM', b'FLUSHDB', b'FLUSHALL',
}


class FullRedisServer:
    """Complete self-built redis (RESP2, stdlib only)."""

    def __init__(self, host='127.0.0.1', port=0, dbs=16, password=None,
                 aof=None, aof_fsync=False, acl_path=None):
        self.host = str(host)
        self.port = int(port)
        self.dbs = max(1, int(dbs))
        self.password = password
        self.aof_path = Path(aof) if aof else None
        self.aof_fsync = bool(aof_fsync)
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.data = [{} for _ in range(self.dbs)]  # key -> [type,val,exp]
        self.subs = {}
        # ACL subset (v1.3.0): per-user passwords, enabled flag, command
        # allow/deny tokens ('+get', '-set', '+@all', '-@all') and key
        # patterns ('~pc:storeA:*')
        self.acl = {'default': {'passwords': ([password] if password
                                              else []),
                                'enabled': True, 'nopass': not bool(password),
                                'commands': ['+@all'], 'keys': ['*']}}
        self.acl_log = []
        self.acl_error = None
        # ACL rules survive a restart: persisted next to the AOF (or at
        # PC_ACL_PATH) and reloaded on start
        self.acl_path = (Path(acl_path) if acl_path else (
            Path(os.environ['PC_ACL_PATH']) if os.environ.get('PC_ACL_PATH')
            else (Path(str(aof) + '.acl.json') if aof else None)))
        self.commands_served = 0
        self._aof_db = 0        # last db recorded in the AOF
        self._conns = []
        self._conn_lock = threading.Lock()
        self._srv = None
        self._thread = None
        self._sweeper = None
        self._stop = threading.Event()
        if self.acl_path is not None and self.acl_path.is_file():
            self.load_acl()
        if self.aof_path is not None:
            self.replay_aof()

    # --------------------------------------------------------- internals
    def _db(self, i):
        return self.data[int(i) % self.dbs]

    def _gone(self, db, key):
        rec = db.get(key)
        if rec is None:
            return True
        if rec[2] is not None and rec[2] <= time.time():
            db.pop(key, None)
            return True
        return False

    def _get(self, db, key, typ=None):
        if self._gone(db, key):
            return None
        rec = db.get(key)
        if rec is None or (typ and rec[0] != typ):
            return None
        return rec[1]

    def _put(self, db, key, typ, val, ttl=None):
        db[key] = [typ, val, ttl]

    def sweep(self):
        now = time.time()
        n = 0
        with self.lock:
            for db in self.data:
                for k in [k for k, v in db.items()
                          if v[2] is not None and v[2] <= now]:
                    db.pop(k, None)
                    n += 1
        return n

    # --------------------------------------------------------------- AOF
    def _aof(self, dbidx, args):
        if self.aof_path is None:
            return
        try:
            self.aof_path.parent.mkdir(parents=True, exist_ok=True)
            with open(str(self.aof_path), 'ab') as f:
                if int(dbidx) != int(getattr(self, '_aof_db', 0)):
                    f.write(_encode_cmd([b'SELECT',
                                         str(int(dbidx)).encode()]))
                    self._aof_db = int(dbidx)
                f.write(_encode_cmd(list(args)))
                f.flush()
                if self.aof_fsync:
                    os.fsync(f.fileno())
        except Exception:
            pass

    def replay_aof(self):
        if not self.aof_path or not self.aof_path.is_file():
            return 0
        n = 0
        self.aof_replay_error = None
        try:
            with open(str(self.aof_path), 'rb') as f:
                cur = 0
                while True:
                    cmd = _read_command(f)
                    if not cmd:
                        break
                    name = cmd[0].upper()
                    if name == b'SELECT':
                        cur = int(cmd[1])
                        continue
                    conn = _AofConn(cur)
                    self._apply(name, cmd[1:], conn)
                    n += 1
        except Exception as e:
            # record instead of silently dropping the replay
            self.aof_replay_error = '%s: %s' % (type(e).__name__,
                                                str(e)[:120])
        return n

    # ------------------------------------------------------------- ACL
    def save_acl(self):
        if self.acl_path is None:
            return None
        self.acl_error = None
        try:
            self.acl_path.parent.mkdir(parents=True, exist_ok=True)
            with open(str(self.acl_path), 'w', encoding='utf-8',
                      newline='') as f:
                f.write(json.dumps(self.acl, ensure_ascii=False, indent=1))
            return str(self.acl_path)
        except Exception as e:
            self.acl_error = '%s: %s' % (type(e).__name__, str(e)[:120])
            return None

    def load_acl(self):
        self.acl_error = None
        try:
            data = json.loads(self.acl_path.read_text(encoding='utf-8'))
        except Exception as e:
            self.acl_error = '%s: %s' % (type(e).__name__, str(e)[:120])
            return 0
        n = 0
        for user, rec in dict(data or {}).items():
            self.acl[user] = rec
            n += 1
        return n

    def acl_users(self):
        return sorted(self.acl)

    def _user_allows(self, user, cmd, args):
        rec = self.acl.get(user or 'default')
        if rec is None:
            return False
        name = cmd.decode('utf-8', 'replace').lower()
        cmds = [str(t).lower() for t in (rec.get('commands') or [])]
        if '+@all' in cmds or '+all' in cmds or 'allcommands' in cmds:
            allowed = True
        else:
            # explicit rule set: a command that is not granted is DENIED
            # (-@all is the same as an empty allow list)
            allowed = name in [t[1:] for t in cmds if t.startswith('+')]
        for t in cmds:
            if t.startswith('-') and t[1:] == name:
                allowed = False
        if not allowed:
            return False
        pats = [str(p).lstrip('~') for p in (rec.get('keys') or ['*'])]
        if pats == ['*'] or not args:
            return True
        spec = KEY_ARGS.get(name)
        if spec is None:
            return True
        if spec == 'all':
            keys = [_s(x) for x in args]
        elif spec == 'pairs':
            keys = [_s(args[i]) for i in range(0, len(args) - 1, 2)]
        else:
            keys = [_s(args[i]) for i in range(min(int(spec), len(args)))]
        for key in keys:
            if not any(p == '*' or
                       (p.endswith('*') and key.startswith(p[:-1])) or
                       p == key for p in pats):
                return False
        return True

    def _acl_command(self, a, conn):
        sub = (_s(a[0]).upper() if a else 'LIST')
        rest = a[1:]
        if sub == 'WHOAMI':
            return _enc_bulk(conn.acl_user or 'default')
        if sub == 'USERS':
            return _enc_arr([_enc_bulk(u) for u in sorted(self.acl)])
        if sub == 'LIST':
            out = []
            for u, rec in sorted(self.acl.items()):
                out.append(_enc_bulk('user %s %s %s %s' % (
                    u, 'on' if rec.get('enabled', True) else 'off',
                    ' '.join(rec.get('commands') or ['+@all']),
                    ' '.join('~' + str(p) for p in
                             (rec.get('keys') or ['*'])))))
            return _enc_arr(out)
        if sub == 'GETUSER':
            u = _s(rest[0]) if rest else 'default'
            rec = self.acl.get(u)
            if rec is None:
                return _enc_bulk(None)
            return _enc_arr([
                _enc_bulk('passwords'),
                _enc_arr([_enc_bulk('****') for _ in
                          (rec.get('passwords') or [])]),
                _enc_bulk('commands'),
                _enc_bulk(' '.join(rec.get('commands') or ['+@all'])),
                _enc_bulk('keys'),
                _enc_arr([_enc_bulk(p) for p in
                          (rec.get('keys') or ['*'])])])
        if sub == 'SETUSER':
            if not rest:
                return _enc_err('SETUSER requires a user name')
            u = _s(rest[0])
            fresh = u not in self.acl
            rec = self.acl.setdefault(u, {'passwords': [], 'enabled': True,
                                          'nopass': False,
                                          'commands': ['+@all'],
                                          'keys': ['*']})
            if fresh:
                # a brand-new user with explicit rule tokens starts from an
                # EMPTY rule set (otherwise the implicit +@all silently
                # grants everything)
                toks = [_s(x) for x in rest[1:]]
                if any(t.startswith('+') or t.startswith('-') for t in toks):
                    rec['commands'] = []
                if any(t.startswith('~') for t in toks):
                    rec['keys'] = []
            i = 1
            while i < len(rest):
                tok = _s(rest[i])
                up = tok.upper()
                if up == 'ON':
                    rec['enabled'] = True; i += 1; continue
                if up == 'OFF':
                    rec['enabled'] = False; i += 1; continue
                if up == 'NOPASS':
                    rec['nopass'] = True; rec['passwords'] = []; i += 1
                    continue
                if up == 'RESETPASS':
                    rec['passwords'] = []; rec['nopass'] = False; i += 1
                    continue
                if tok.startswith('>'):
                    rec['passwords'].append(tok[1:]); rec['nopass'] = False
                    i += 1; continue
                if tok.startswith('~'):
                    if rec.get('keys') == ['*']:
                        rec['keys'] = []
                    rec['keys'].append(tok); i += 1; continue
                if tok.startswith('+') or tok.startswith('-'):
                    if rec.get('commands') == ['+@all'] and tok.startswith('-'):
                        rec['commands'] = []
                    rec['commands'].append(tok.lower()); i += 1; continue
                if up == 'RESET':
                    self.acl[u] = {'passwords': [], 'enabled': True,
                                   'nopass': False, 'commands': ['+@all'],
                                   'keys': ['*']}
                    rec = self.acl[u]; i += 1; continue
                if up == 'ALLKEYS':
                    rec['keys'] = ['*']; i += 1; continue
                if up == 'ALLCOMMANDS':
                    rec['commands'] = ['+@all']; i += 1; continue
                i += 1
            self.acl_log.append({'user': u, 'action': 'setuser',
                                 'ok': True, 'ts': time.time()})
            self.save_acl()
            return _enc_simple('OK')
        if sub == 'DELUSER':
            n = 0
            for u in rest:
                if _s(u) != 'default' and self.acl.pop(_s(u), None):
                    n += 1
            self.save_acl()
            return _enc_int(n)
        if sub == 'CAT':
            return _enc_arr([_enc_bulk(x) for x in
                             ('read', 'write', 'keyspace', 'admin',
                              'dangerous')])
        if sub == 'GENPASS':
            import secrets as _sec
            return _enc_bulk(_sec.token_hex(16))
        return _enc_err('unknown ACL subcommand ' + sub)

    def acl_stats(self):
        return {'users': sorted(self.acl), 'log': self.acl_log[-20:],
                'denied': sum(1 for r in self.acl_log if not r.get('ok'))}

    def rewrite_aof(self):
        if self.aof_path is None:
            return 0
        tmp = str(self.aof_path) + '.tmp'
        n = 0
        with open(tmp, 'wb') as f:
            for i, db in enumerate(self.data):
                for k, (typ, val, exp) in db.items():
                    cmds = []
                    if typ == 'string':
                        cmds = [[b'SET', _b(k), val]]
                    elif typ == 'list' and val:
                        cmds = [[b'RPUSH', _b(k)] + list(val)]
                    elif typ == 'hash' and val:
                        cmds = [[b'HSET', _b(k)] + [x for kv in
                                 sorted(val.items())
                                 for x in (_b(kv[0]), kv[1])]]
                    elif typ == 'set' and val:
                        cmds = [[b'SADD', _b(k)] + sorted(val)]
                    elif typ == 'zset' and val:
                        cmds = [[b'ZADD', _b(k)] + [x for kv in
                                 sorted(val.items())
                                 for x in (_b(repr(kv[1])), _b(kv[0]))]]
                    for c in cmds:
                        if i:
                            f.write(_encode_cmd([b'SELECT',
                                                 str(i).encode()]))
                        f.write(_encode_cmd(c))
                        n += 1
        os.replace(tmp, str(self.aof_path))
        return n

    # ------------------------------------------------------------ engine
    def _apply(self, cmd, a, conn):
        db = self._db(conn.db)
        need = len(a)
        if cmd == b'PING':
            return _enc_simple('PONG') if not a else _enc_bulk(a[0])
        if cmd == b'ECHO':
            return _enc_bulk(a[0] if a else b'')
        if cmd == b'COMMAND':
            return _enc_arr([])
        if cmd == b'TIME':
            t = time.time()
            return _enc_arr([_enc_bulk(str(int(t))),
                             _enc_bulk(str(int((t % 1) * 1e6)))])
        if cmd == b'AUTH':
            # AUTH [user] password
            user = 'default' if len(a) == 1 else _s(a[0])
            pw = _s(a[-1]) if a else ''
            rec = self.acl.get(user)
            if rec is None or not rec.get('enabled', True):
                self.acl_log.append({'user': user, 'action': 'auth',
                                     'ok': False, 'ts': time.time()})
                return _enc_err('user disabled or unknown')
            if rec.get('nopass') or pw in [str(x) for x in
                                           rec.get('passwords') or []]:
                conn.authed = True
                conn.acl_user = user
                self.acl_log.append({'user': user, 'action': 'auth',
                                     'ok': True, 'ts': time.time()})
                return _enc_simple('OK')
            self.acl_log.append({'user': user, 'action': 'auth',
                                 'ok': False, 'ts': time.time()})
            return _enc_err('invalid password')
        if cmd == b'ACL':
            return self._acl_command(a, conn)
        if self.password is not None and not conn.authed:
            return _enc_err('NOAUTH Authentication required')
        acl_user = getattr(conn, 'acl_user', 'default')
        if conn.authed and not self._user_allows(acl_user, cmd, a):
            self.acl_log.append({'user': acl_user,
                                 'action': cmd.decode('utf-8', 'replace'),
                                 'ok': False, 'ts': time.time()})
            return _enc_err('NOPERM this user has no permissions to run '
                            'the ' + cmd.decode('utf-8', 'replace')
                            + ' command')
        if cmd == b'SELECT':
            if not a:
                return _enc_err('SELECT requires an index')
            i = int(a[0])
            if i < 0 or i >= self.dbs:
                return _enc_err('DB index out of range')
            conn.db = i
            return _enc_simple('OK')
        if cmd == b'INFO':
            with self.lock:
                keys = sum(len(d) for d in self.data)
                clients = len(self._conns)
            return _enc_bulk(chr(10).join([
                '# Server', 'redis_version:papercrane-1.0.0',
                'redis_mode:standalone', 'os:self-built', '',
                '# Clients', 'connected_clients:%d' % clients, '',
                '# Stats', 'commands_served:%d' % self.commands_served,
                '', '# Keyspace', 'db_total_keys:%d' % keys, '']))
        if cmd == b'FLUSHDB':
            db.clear()
            return _enc_simple('OK')
        if cmd == b'FLUSHALL':
            for d in self.data:
                d.clear()
            with self.cond:
                self.cond.notify_all()
            return _enc_simple('OK')
        if cmd == b'SAVE':
            return _enc_simple('OK')
        if cmd == b'BGREWRITEAOF':
            self.rewrite_aof()
            return _enc_simple('OK')
        if cmd == b'WATCH':
            return _enc_simple('OK')
        # ------------------------------------------------------ keyspace
        if cmd == b'DEL':
            n = 0
            for k in a:
                if not self._gone(db, _s(k)):
                    db.pop(_s(k), None)
                    n += 1
            return _enc_int(n)
        if cmd == b'EXISTS':
            return _enc_int(sum(1 for k in a if not self._gone(db, _s(k))))
        if cmd == b'TYPE':
            if not a or self._gone(db, _s(a[0])):
                return _enc_simple('none')
            return _enc_simple(db[_s(a[0])][0])
        if cmd == b'KEYS':
            pat = _s(a[0]) if a else '*'
            return _enc_arr([_enc_bulk(k) for k in sorted(db)
                             if not self._gone(db, k)
                             and fnmatch.fnmatch(k, pat)])
        if cmd == b'SCAN':
            # real cursor: the opaque cursor is an offset into the sorted
            # live key set, COUNT bounds one page (never KEYS on the whole
            # keyspace at once)
            pat, cur, cnt = '*', 0, 100
            # the cursor is the FIRST argument - parsing it late kept the
            # cursor pinned at 0 and made redis-py's scan_iter loop forever
            if a:
                try:
                    cur = int(a[0])
                except Exception:
                    cur = 0
            i = 1
            while i < len(a):
                tok = _s(a[i]).upper()
                if tok == 'MATCH' and i + 1 < len(a):
                    pat = _s(a[i + 1]); i += 2; continue
                if tok == 'COUNT' and i + 1 < len(a):
                    try:
                        cnt = max(1, int(a[i + 1]))
                    except Exception:
                        cnt = 100
                    i += 2; continue
                try:
                    cur = int(a[i])
                except Exception:
                    cur = 0
                i += 1
            live = [k for k in sorted(db) if not self._gone(db, k)
                    and fnmatch.fnmatch(k, pat)]
            page = live[cur:cur + cnt]
            nxt = cur + cnt
            nxt = 0 if nxt >= len(live) else nxt
            return _enc_arr([_enc_bulk(str(nxt)),
                             _enc_arr([_enc_bulk(k) for k in page])])
        if cmd == b'RANDOMKEY':
            import random
            live = [k for k in db if not self._gone(db, k)]
            if not live:
                return _enc_bulk(None)
            return _enc_bulk(random.choice(live))
        if cmd == b'DBSIZE':
            return _enc_int(sum(1 for k in list(db)
                                if not self._gone(db, k)))
        if cmd == b'EXPIRE':
            k = _s(a[0])
            if self._gone(db, k):
                return _enc_int(0)
            db[k][2] = time.time() + float(a[1])
            return _enc_int(1)
        if cmd == b'TTL':
            k = _s(a[0])
            if self._gone(db, k):
                return _enc_int(-2)
            return _enc_int(-1 if db[k][2] is None
                            else max(0, int(db[k][2] - time.time())))
        if cmd == b'PERSIST':
            k = _s(a[0])
            if self._gone(db, k) or db[k][2] is None:
                return _enc_int(0)
            db[k][2] = None
            return _enc_int(1)
        if cmd == b'RENAME':
            src, dst = _s(a[0]), _s(a[1])
            if self._gone(db, src):
                return _enc_err('no such key')
            db[dst] = db.pop(src)
            return _enc_simple('OK')
        # ------------------------------------------------------- strings
        if cmd == b'SET':
            k, v = _s(a[0]), a[1]
            opts = [_s(x).upper() for x in a[2:]]
            if 'NX' in opts and not self._gone(db, k):
                return _enc_bulk(None)
            if 'XX' in opts and self._gone(db, k):
                return _enc_bulk(None)
            ttl = None
            for i, o in enumerate(opts):
                if o in ('EX', 'PX') and i + 1 < len(opts):
                    secs = float(opts[i + 1])
                    ttl = time.time() + (secs if o == 'EX'
                                         else secs / 1000.0)
            self._put(db, k, 'string', _b(v), ttl)
            return _enc_simple('OK')
        if cmd == b'SETEX':
            self._put(db, _s(a[0]), 'string', _b(a[2]),
                      time.time() + float(a[1]))
            return _enc_simple('OK')
        if cmd == b'GETSET':
            old = self._get(db, _s(a[0]), 'string')
            self._put(db, _s(a[0]), 'string', _b(a[1]))
            return _enc_bulk(old)
        if cmd == b'GET':
            return _enc_bulk(self._get(db, _s(a[0]), 'string'))
        if cmd == b'MGET':
            return _enc_arr([_enc_bulk(self._get(db, _s(k), 'string'))
                             for k in a])
        if cmd == b'MSET':
            if need % 2 != 0:
                return _enc_err('MSET requires key/value pairs')
            for i in range(0, len(a) - 1, 2):
                self._put(db, _s(a[i]), 'string', _b(a[i + 1]))
            return _enc_simple('OK')
        if cmd in (b'INCR', b'DECR', b'INCRBY', b'DECRBY'):
            k = _s(a[0])
            by = 1 if len(a) < 2 else int(a[1])
            if cmd in (b'DECR', b'DECRBY'):
                by = -by
            cur = self._get(db, k, 'string')
            try:
                val = int(cur) if cur is not None else 0
            except Exception:
                return _enc_err('value is not an integer')
            val += by
            self._put(db, k, 'string', _b(str(val)))
            return _enc_int(val)
        if cmd == b'APPEND':
            k = _s(a[0])
            cur = self._get(db, k, 'string') or b''
            new = cur + _b(a[1])
            self._put(db, k, 'string', new)
            return _enc_int(len(new))
        if cmd == b'STRLEN':
            cur = self._get(db, _s(a[0]), 'string')
            return _enc_int(len(cur) if cur else 0)
        # --------------------------------------------------------- lists
        if cmd in (b'LPUSH', b'RPUSH'):
            k = _s(a[0])
            dq = self._get(db, k, 'list')
            if dq is None:
                dq = deque()
                self._put(db, k, 'list', dq)
            for v in a[1:]:
                dq.appendleft(_b(v)) if cmd == b'LPUSH' else dq.append(_b(v))
            with self.cond:
                self.cond.notify_all()
            return _enc_int(len(dq))
        if cmd in (b'LPOP', b'RPOP'):
            dq = self._get(db, _s(a[0]), 'list')
            if not dq:
                return _enc_bulk(None)
            return _enc_bulk(dq.popleft() if cmd == b'LPOP' else dq.pop())
        if cmd in (b'BLPOP', b'BRPOP'):
            timeout = float(a[-1]) if len(a) >= 2 else 0.0
            keys = [_s(k) for k in (a[:-1] if len(a) >= 2 else a)]
            left = cmd == b'BLPOP'
            deadline = time.time() + max(0.0, timeout)
            while True:
                for k in keys:
                    dq = self._get(db, k, 'list')
                    if dq:
                        v = dq.popleft() if left else dq.pop()
                        return _enc_arr([_enc_bulk(k), _enc_bulk(v)])
                if time.time() >= deadline:
                    return b'*-1' + CRLF
                with self.cond:
                    self.cond.wait(0.05)
        if cmd == b'RPOPLPUSH':
            src, dst = _s(a[0]), _s(a[1])
            dq = self._get(db, src, 'list')
            if not dq:
                return _enc_bulk(None)
            v = dq.pop()
            dd = self._get(db, dst, 'list')
            if dd is None:
                dd = deque()
                self._put(db, dst, 'list', dd)
            dd.appendleft(v)
            with self.cond:
                self.cond.notify_all()
            return _enc_bulk(v)
        if cmd == b'LRANGE':
            dq = self._get(db, _s(a[0]), 'list')
            if not dq:
                return _enc_arr([])
            items = list(dq)
            start, stop = int(a[1]), int(a[2])
            if stop < 0:
                stop = len(items) - 1
            return _enc_arr([_enc_bulk(x) for x in items[start:stop + 1]])
        if cmd == b'LLEN':
            dq = self._get(db, _s(a[0]), 'list')
            return _enc_int(len(dq) if dq else 0)
        if cmd == b'LINDEX':
            dq = self._get(db, _s(a[0]), 'list')
            if not dq:
                return _enc_bulk(None)
            try:
                return _enc_bulk(list(dq)[int(a[1])])
            except Exception:
                return _enc_bulk(None)
        if cmd == b'LSET':
            dq = self._get(db, _s(a[0]), 'list')
            if not dq:
                return _enc_err('no such key')
            try:
                dq[int(a[1])] = _b(a[2])
                return _enc_simple('OK')
            except Exception:
                return _enc_err('index out of range')
        # -------------------------------------------------------- hashes
        if cmd == b'HSET':
            if need < 3 or need % 2 == 0:
                return _enc_err('HSET requires field/value pairs')
            h = self._get(db, _s(a[0]), 'hash')
            if h is None:
                h = {}
                self._put(db, _s(a[0]), 'hash', h)
            added = 0
            for i in range(1, len(a) - 1, 2):
                f = _s(a[i])
                if f not in h:
                    added += 1
                h[f] = _b(a[i + 1])
            return _enc_int(added)
        if cmd == b'HGET':
            h = self._get(db, _s(a[0]), 'hash') or {}
            return _enc_bulk(h.get(_s(a[1])))
        if cmd == b'HDEL':
            h = self._get(db, _s(a[0]), 'hash') or {}
            n = 0
            for f in a[1:]:
                if _s(f) in h:
                    h.pop(_s(f))
                    n += 1
            return _enc_int(n)
        if cmd == b'HGETALL':
            h = self._get(db, _s(a[0]), 'hash') or {}
            out = []
            for f, v in sorted(h.items()):
                out += [_enc_bulk(f), _enc_bulk(v)]
            return _enc_arr(out)
        if cmd == b'HKEYS':
            h = self._get(db, _s(a[0]), 'hash') or {}
            return _enc_arr([_enc_bulk(f) for f in sorted(h)])
        if cmd == b'HVALS':
            h = self._get(db, _s(a[0]), 'hash') or {}
            return _enc_arr([_enc_bulk(h[f]) for f in sorted(h)])
        if cmd == b'HLEN':
            h = self._get(db, _s(a[0]), 'hash') or {}
            return _enc_int(len(h))
        if cmd == b'HEXISTS':
            h = self._get(db, _s(a[0]), 'hash') or {}
            return _enc_int(1 if _s(a[1]) in h else 0)
        if cmd == b'HINCRBY':
            k, f = _s(a[0]), _s(a[1])
            h = self._get(db, k, 'hash')
            if h is None:
                h = {}
                self._put(db, k, 'hash', h)
            try:
                val = int(h.get(f, b'0')) + int(a[2])
            except Exception:
                return _enc_err('hash value is not an integer')
            h[f] = _b(str(val))
            return _enc_int(val)
        # ---------------------------------------------------------- sets
        if cmd == b'SADD':
            st = self._get(db, _s(a[0]), 'set')
            if st is None:
                st = set()
                self._put(db, _s(a[0]), 'set', st)
            n = 0
            for v in a[1:]:
                if _b(v) not in st:
                    st.add(_b(v))
                    n += 1
            return _enc_int(n)
        if cmd == b'SREM':
            st = self._get(db, _s(a[0]), 'set') or set()
            n = 0
            for v in a[1:]:
                if _b(v) in st:
                    st.discard(_b(v))
                    n += 1
            return _enc_int(n)
        if cmd == b'SMEMBERS':
            st = self._get(db, _s(a[0]), 'set') or set()
            return _enc_arr([_enc_bulk(x) for x in sorted(st)])
        if cmd == b'SISMEMBER':
            st = self._get(db, _s(a[0]), 'set') or set()
            return _enc_int(1 if _b(a[1]) in st else 0)
        if cmd == b'SCARD':
            st = self._get(db, _s(a[0]), 'set') or set()
            return _enc_int(len(st))
        if cmd == b'SPOP':
            st = self._get(db, _s(a[0]), 'set') or set()
            if not st:
                return _enc_bulk(None)
            v = sorted(st)[0]
            st.discard(v)
            return _enc_bulk(v)
        # --------------------------------------------------------- zsets
        if cmd == b'ZADD':
            k = _s(a[0])
            z = self._get(db, k, 'zset')
            if z is None:
                z = {}
                self._put(db, k, 'zset', z)
            added = 0
            for i in range(1, len(a) - 1, 2):
                m = _s(a[i + 1])
                if m not in z:
                    added += 1
                z[m] = float(a[i])
            return _enc_int(added)
        if cmd in (b'ZRANGE', b'ZREVRANGE'):
            z = self._get(db, _s(a[0]), 'zset') or {}
            items = sorted(z.items(), key=lambda kv: (kv[1], kv[0]),
                           reverse=(cmd == b'ZREVRANGE'))
            try:
                start, stop = int(a[1]), int(a[2])
            except Exception:
                start, stop = 0, -1
            names = [m for m, _ in items]
            if stop < 0:
                stop = len(names) - 1
            sel = names[start:stop + 1]
            withscores = len(a) > 3 and _s(a[3]).upper() == 'WITHSCORES'
            out = []
            for m in sel:
                out.append(_enc_bulk(m))
                if withscores:
                    out.append(_enc_bulk(repr(z[m])))
            return _enc_arr(out)
        if cmd == b'ZRANGEBYSCORE':
            z = self._get(db, _s(a[0]), 'zset') or {}
            lo, hi = float(a[1]), float(a[2])
            sel = sorted([(m, s) for m, s in z.items() if lo <= s <= hi],
                         key=lambda kv: (kv[1], kv[0]))
            return _enc_arr([_enc_bulk(m) for m, _ in sel])
        if cmd == b'ZSCORE':
            z = self._get(db, _s(a[0]), 'zset') or {}
            m = _s(a[1])
            return _enc_bulk(repr(z[m])) if m in z else _enc_bulk(None)
        if cmd == b'ZINCRBY':
            k, m = _s(a[0]), _s(a[2])
            z = self._get(db, k, 'zset')
            if z is None:
                z = {}
                self._put(db, k, 'zset', z)
            z[m] = z.get(m, 0.0) + float(a[1])
            return _enc_bulk(repr(z[m]))
        if cmd == b'ZREM':
            z = self._get(db, _s(a[0]), 'zset') or {}
            n = 0
            for m in a[1:]:
                if _s(m) in z:
                    z.pop(_s(m))
                    n += 1
            return _enc_int(n)
        if cmd == b'ZCARD':
            z = self._get(db, _s(a[0]), 'zset') or {}
            return _enc_int(len(z))
        # ------------------------------------------------------- pub/sub
        if cmd in (b'SUBSCRIBE', b'PSUBSCRIBE'):
            for ch in a:
                c = _s(ch)
                self.subs.setdefault(c, []).append(conn)
                conn.channels.append(c)
                conn.push(_enc_arr([_enc_bulk(cmd.decode().lower()),
                                    _enc_bulk(c), _enc_int(
                                        len(conn.channels))]))
            return None
        if cmd == b'UNSUBSCRIBE':
            for ch in list(conn.channels):
                lst = self.subs.get(ch, [])
                if conn in lst:
                    lst.remove(conn)
                conn.channels.remove(ch)
                conn.push(_enc_arr([_enc_bulk('unsubscribe'),
                                    _enc_bulk(ch),
                                    _enc_int(len(conn.channels))]))
            return None
        if cmd == b'PUBLISH':
            ch, payload = _s(a[0]), a[1]
            n = 0
            for c in list(self.subs.get(ch, [])):
                c.push(_enc_arr([_enc_bulk('message'), _enc_bulk(ch),
                                 _enc_bulk(payload)]))
                n += 1
            for pat, lst in list(self.subs.items()):
                if '*' in pat and pat != ch and fnmatch.fnmatch(ch, pat):
                    for c in list(lst):
                        c.push(_enc_arr([_enc_bulk('pmessage'),
                                         _enc_bulk(pat), _enc_bulk(ch),
                                         _enc_bulk(payload)]))
                        n += 1
            return _enc_int(n)
        return _enc_err('unknown command ' + cmd.decode('utf-8', 'replace'))

    # --------------------------------------------------- command dispatch
    def handle_command(self, cmd, conn):
        with self.lock:
            self.commands_served += 1
            if not cmd:
                return b'\r\n'
            name = cmd[0].upper()
            if name == b'MULTI':
                conn.multi = True
                conn.queue = []
                return _enc_simple('OK')
            if name == b'DISCARD':
                conn.multi = False
                conn.queue = []
                return _enc_simple('OK')
            if name == b'EXEC':
                if not conn.multi:
                    return _enc_err('EXEC without MULTI')
                queued = conn.queue
                conn.multi = False
                conn.queue = []
                out = []
                for q in queued:
                    r = self._apply(q[0].upper(), q[1:], conn)
                    if q[0].upper() in WRITE_CMDS and not conn.replaying:
                        self._aof(conn.db, q)
                    out.append(r if r is not None else _enc_simple('OK'))
                return _enc_arr(out)
            if conn.multi:
                conn.queue.append(cmd)
                return _enc_simple('QUEUED')
            res = self._apply(name, cmd[1:], conn)
            if name in WRITE_CMDS and not conn.replaying:
                self._aof(conn.db, cmd)
            return res

    # -------------------------------------------------------- lifecycle
    def start(self):
        srv = self
        if self._srv is None:
            class _Srv(socketserver.ThreadingTCPServer):
                allow_reuse_address = True
                daemon_threads = True

                def process_request(self, request, client_address):
                    with srv._conn_lock:
                        srv._conns.append(request)
                    super().process_request(request, client_address)

            self._srv = _Srv((self.host, self.port), _Dispatch)
            self._srv.server = self
            self.host, self.port = self._srv.server_address[:2]
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._srv.serve_forever,
                                            daemon=True, name='full-redis')
            self._thread.start()
        if self._sweeper is None:
            self._sweeper = threading.Thread(target=self._sweep_loop,
                                             daemon=True,
                                             name='full-redis-sweep')
            self._sweeper.start()
        return self

    def _sweep_loop(self):
        while not self._stop.wait(1.0):
            try:
                self.sweep()
            except Exception:
                pass

    def stop(self):
        self._stop.set()
        if self._srv is not None:
            try:
                self._srv.shutdown()
            except Exception:
                pass
            try:
                self._srv.server_close()
            except Exception:
                pass
            self._srv = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        return self

    @property
    def url(self):
        return 'redis://%s:%d' % (self.host, self.port)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False


class _Conn:
    """Per-connection state (multi/exec, pubsub, db, auth)."""

    def __init__(self, db=0):
        self.db = int(db)
        self.authed = False
        self.acl_user = 'default'
        self.multi = False
        self.queue = []
        self.channels = []
        self.replaying = False
        self.server = None

    def push(self, data):
        pass


class _Dispatch(socketserver.StreamRequestHandler):
    def handle(self):
        srv = getattr(self.server, 'server', None)
        if srv is None:
            return
        conn = _Conn(0)
        conn.server = srv
        wlock = threading.Lock()

        def push(data):
            with wlock:
                try:
                    self.connection.sendall(data)
                except Exception:
                    pass

        conn.push = push
        try:
            self.connection.settimeout(600.0)
            f = self.connection.makefile('rb')
            while True:
                try:
                    cmd = _read_command(f)
                except Exception:
                    break
                if cmd is None:
                    break
                if cmd and cmd[0].upper() == b'QUIT':
                    push(_enc_simple('OK'))
                    break
                reply = srv.handle_command(cmd, conn)
                if reply is not None:
                    push(reply)
        except Exception:
            pass
        finally:
            try:
                self.connection.close()
            except Exception:
                pass


class FullRedisClient:
    """Client for FullRedisServer (or any redis): generic execute() plus
    typed helpers; the handshake is pure RESP2 so the official redis-py
    client works against the same server."""

    def __init__(self, host='127.0.0.1', port=6379, timeout=5.0,
                 password=None):
        self.host = str(host)
        self.port = int(port)
        self.timeout = float(timeout)
        self.password = password
        self._sock = None
        self._f = None
        self._lock = threading.Lock()
        self._connect()

    def _connect(self):
        import socket as _socket
        self._sock = _socket.create_connection((self.host, self.port),
                                               timeout=self.timeout)
        self._f = self._sock.makefile('rb')
        if self.password:
            self.execute('AUTH', self.password)

    def _read_reply(self):
        line = self._f.readline()
        if not line:
            raise ConnectionError('full-redis closed')
        line = line.rstrip(b'\r\n')
        if not line:
            return self._read_reply()
        t, rest = line[:1], line[1:]
        if t == b'+':
            return rest
        if t == b'-':
            raise RuntimeError('redis error: %s'
                               % rest.decode('utf-8', 'replace'))
        if t == b':':
            return int(rest)
        if t == b'$':
            n = int(rest)
            if n < 0:
                return None
            return self._f.read(n + 2)[:n]
        if t == b'*':
            n = int(rest)
            if n < 0:
                return None
            return [self._read_reply() for _ in range(n)]
        return rest

    def execute(self, *args):
        with self._lock:
            self._sock.sendall(_encode_cmd(list(args)))
            return self._read_reply()

    # ------------------------------------------------------- typed sugar
    def ping(self):
        return self.execute('PING') == b'PONG'

    def set(self, key, value, ex=None, nx=False, xx=False):
        args = ['SET', key, value]
        if ex:
            args += ['EX', int(ex)]
        if nx:
            args.append('NX')
        if xx:
            args.append('XX')
        return self.execute(*args)

    def get(self, key):
        return self.execute('GET', key)

    def mset(self, mapping):
        args = ['MSET']
        for k, v in mapping.items():
            args += [k, v]
        return self.execute(*args) == b'OK'

    def incr(self, key, amount=1):
        return self.execute('INCRBY', key, int(amount))

    def hset(self, key, field, value):
        return self.execute('HSET', key, field, value)

    def hget(self, key, field):
        return self.execute('HGET', key, field)

    def hgetall(self, key):
        flat = self.execute('HGETALL', key) or []
        return {flat[i]: flat[i + 1] for i in range(0, len(flat) - 1, 2)}

    def sadd(self, key, *values):
        return self.execute('SADD', key, *values)

    def smembers(self, key):
        return self.execute('SMEMBERS', key)

    def zadd(self, key, mapping):
        args = ['ZADD', key]
        for m, s in mapping.items():
            args += [s, m]
        return self.execute(*args)

    def zrange(self, key, start=0, stop=-1, withscores=False):
        args = ['ZRANGE', key, start, stop]
        if withscores:
            args.append('WITHSCORES')
        return self.execute(*args)

    def expire(self, key, seconds):
        return self.execute('EXPIRE', key, int(seconds))

    def ttl(self, key):
        return self.execute('TTL', key)

    def keys(self, pattern='*'):
        return self.execute('KEYS', pattern)

    def delete(self, *keys):
        return self.execute('DEL', *keys)

    def flushall(self):
        return self.execute('FLUSHALL') == b'OK'

    def publish(self, channel, message):
        return self.execute('PUBLISH', channel, message)

    # ------------------------------------------------- perf/batch surface
    def scan_iter(self, match='*', count=100):
        """Iterate the keyspace with a real SCAN cursor (no KEYS)."""
        cur = 0
        while True:
            res = self.execute('SCAN', cur, 'MATCH', match,
                               'COUNT', int(count))
            nxt = int(res[0])
            for k in res[1] or []:
                yield k
            if nxt == 0:
                return
            cur = nxt

    def pipeline(self, commands):
        """Send a batch in ONE round trip and read all replies."""
        wire = b''.join(_encode_cmd(list(c)) for c in commands)
        with self._lock:
            self._sock.sendall(wire)
            return [self._read_reply() for _ in commands]

    def sample_keys(self, n=10, tries=200):
        """Sampled key census (RANDOMKEY) instead of a full KEYS scan."""
        out = []
        seen = set()
        for _ in range(int(tries)):
            if len(out) >= int(n):
                break
            k = self.execute('RANDOMKEY')
            if k is None:
                break
            kb = k.decode() if isinstance(k, bytes) else str(k)
            if kb not in seen:
                seen.add(kb)
                out.append(kb)
        return out

    def expire_scope(self, match='*', ttl_s=3600, count=100):
        """Apply a TTL policy to every matching key (batched pipeline)."""
        keys = list(self.scan_iter(match=match, count=count))
        if not keys:
            return {'keys': 0, 'expired': 0}
        cmds = [['EXPIRE', k, int(ttl_s)] for k in keys]
        res = self.pipeline(cmds)
        return {'keys': len(keys),
                'expired': sum(1 for x in res if int(x or 0) == 1)}

    def sampled_stats(self, n=10):
        """Sampling-based stats (bounded cost on big keyspaces)."""
        sampled = self.sample_keys(n=n)
        types = {}
        ttls = []
        for k in sampled:
            t = self.execute('TYPE', k)
            t = t.decode() if isinstance(t, bytes) else str(t)
            types[t] = types.get(t, 0) + 1
            ttls.append(int(self.execute('TTL', k) or -1))
        return {'sampled': len(sampled), 'types': types,
                'ttl_known': sum(1 for x in ttls if x >= 0),
                'ttl_missing': sum(1 for x in ttls if x == -1),
                'dbsize': int(self.execute('DBSIZE') or 0)}

    def close(self):
        try:
            if self._sock is not None:
                self._sock.close()
        except Exception:
            pass
        self._sock = None
