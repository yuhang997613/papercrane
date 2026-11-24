# tx: two-phase-commit transaction manager for atomic cross-queue publish
# over the durable file-backed MessageBus.
#
# Problem: MessageBus.put() is atomic per queue, so publishing one logical
# event to N queues is N independent atomic steps - a crash between them
# leaves some queues with the message and others without. TxManager turns the
# N publishes into one transaction with atomic visibility under recovery:
#
#   begin(name...)         open a transaction; durable journal at <root>/tx/<id>.json
#   stage(id, q, payload)  buffer the payload under <qdir>/staged/<id>/...
#                          (fsync + os.replace, invisible to consumers)
#   prepare(id)            atomically move every staged file under
#                          <qdir>/prepared/<id>/..., journal state PREPARED
#   commit(id)             write-ahead decision=COMMITTED (fsync'd FIRST),
#                          then os.replace every prepared file into its live
#                          queue dir with a canonical <20-digit-ns>-<suf>.msg
#                          name; returns only once every participant can see
#                          its message. Idempotent: second commit is a no-op.
#   abort(id)              decision=ABORTED first, then delete staged +
#                          prepared files; journal state ABORTED.
#   recover(id=None, ttl_s=3600)
#                          crash healing: redo COMMITTED txs whose prepared
#                          files survived the crash; clean up ABORTED
#                          leftovers; time out undecided txs older than ttl_s.
#   list_txs(state=None)   journal summaries.
#
# Visibility: staged/prepared dirs live BELOW the queue dir
# (<qdir>/staged/<id>/ and <qdir>/prepared/<id>/). MessageBus.get()/stats()
# only scan top-level *.msg of the queue dir, so buffered transaction payloads
# are never seen by consumers until commit's final os.replace publishes them
# into the queue dir. Commit/abort state is recorded in the journal per
# participant, fsync'd after each participant, so a crash at ANY point leaves
# enough durable state for recover() to finish the job deterministically.
#
# Atomicity model: this is a single-coordinator write-ahead log, NOT
# consensus. commit() guarantees all participants are published before it
# returns, and any crash in between is healed by recover() (redo for an
# interrupted commit, cleanup for an interrupted abort). A consumer polling
# DURING commit may briefly observe a partial set; a consumer polling after
# commit (or after recover) never does.
from __future__ import annotations

import json
import os
import re
import secrets
import time
import uuid
from pathlib import Path

_TXID_RE = re.compile(r'^tx-[0-9a-fA-F]{2,}$')
_CANON = '%020d-%s.msg'
_UNDECIDED_STATES = ('UNDECIDED', 'PENDING', 'OPEN')


def _fsync_dir(path: Path):
    """Best-effort directory fsync (POSIX); Windows cannot open dirs."""
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


class TxError(Exception):
    """Transaction protocol violation or unrecoverable manager error."""
    pass


class TxManager:
    """Two-phase-commit coordinator over file-backed MessageBus queues.

    A manager owns one journal root (<root>/tx). Participants are queue names
    (strings) or MessageBus instances; the participant queue directory is
    resolved as <root>/fq/<name> (the MessageBus file layout), so a fresh
    TxManager(root) can recover() journals written by any other instance on
    the same root. add_queue() rejects non-file buses with a clear error;
    begin() accepts either plain queue names or MessageBus objects (which are
    validated to be file-backed on the same root).
    """

    def __init__(self, root, leader_id=None, epoch=0):
        self.root = Path(root)
        self._txdir = self.root / 'tx'
        self._txdir.mkdir(parents=True, exist_ok=True)
        self._queues = {}   # queue name -> Path, registered via add_queue
        self._seq = 0       # cosmetic per-manager staged-file sequence
        self.leader_id = leader_id  # B2: primary/backup epoch marker
        self.epoch = int(epoch)     # B2: epoch clock (bumped on promote)

    # ------------------------------------------------------- participant set
    def add_queue(self, bus):
        """Register a participant queue, validated to be file-backed.

        memory/redis MessageBus instances are rejected with a clear error:
        the tx protocol moves real files under the queue directory, which
        only the file backend has."""
        fdir = getattr(bus, 'file_dir', None)
        if getattr(bus, 'kind', '?') != 'file' or fdir is None:
            raise TxError(
                'tx participants must be file-backed MessageBus queues; '
                '%r has kind=%r (memory/redis cannot take part in a tx)'
                % (getattr(bus, 'name', '<no-name>'),
                   getattr(bus, 'kind', '?')))
        self._queues[str(bus.name)] = Path(fdir)
        return self

    register = add_queue  # alias

    def _qdir(self, name):
        return self._queues.get(str(name)) or (self.root / 'fq' / str(name))

    # ----------------------------------------------------------- journal I/O
    def _jpath(self, tx_id):
        if not isinstance(tx_id, str) or not _TXID_RE.match(tx_id):
            raise TxError('malformed tx_id: %r' % (tx_id,))
        return self._txdir / (tx_id + '.json')

    @staticmethod
    def _atomic_write(path, text):
        """Write text durably: fsync the content, then atomic os.replace."""
        path = Path(path)
        tmp = path.with_name(path.name + '.tmp')
        with open(str(tmp), 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
        _fsync_dir(path.parent)

    def _save(self, doc):
        self._atomic_write(self._jpath(doc['tx_id']),
                           json.dumps(doc, ensure_ascii=False, indent=1))

    def _load(self, tx_id):
        p = self._jpath(tx_id)
        if not p.is_file():
            raise TxError('unknown transaction %s' % tx_id)
        try:
            doc = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise TxError('corrupt journal for %s: %s' % (tx_id, exc))
        if doc.get('tx_id') != tx_id:
            raise TxError('journal tx_id mismatch for %s' % tx_id)
        return doc

    # ------------------------------------------------------------ lifecycle
    def begin(self, participants):
        """Open a new transaction over the given queue participants.

        participants: iterable of queue names (str) or file-backed MessageBus
        instances. Returns a tx_id of the form 'tx-<hex>' and persists an
        fsync'd journal <root>/tx/<tx_id>.json with every participant in
        state BEGIN and decision None."""
        names = []
        for p in participants:
            if isinstance(p, str):
                name = p
            elif isinstance(p, Path):
                raise TxError('tx participant must be a queue name or '
                              'MessageBus, got Path: %r' % (p,))
            else:
                # a MessageBus (or file-backed stand-in): validate backend
                fdir = getattr(p, 'file_dir', None)
                if getattr(p, 'kind', '?') != 'file' or fdir is None:
                    raise TxError(
                        'tx participants must be file-backed MessageBus '
                        'queues; %r has kind=%r (memory/redis rejected)'
                        % (getattr(p, 'name', '<no-name>'),
                           getattr(p, 'kind', '?')))
                if Path(fdir) != self.root / 'fq' / str(p.name):
                    raise TxError(
                        'participant bus %r lives under %s, not this '
                        "manager's root %s" % (p.name, fdir, self.root))
                name = str(p.name)
            if not name:
                raise TxError('empty participant queue name')
            if name not in names:
                names.append(name)
        if not names:
            raise TxError('begin requires at least one participant queue')
        tx_id = 'tx-' + secrets.token_hex(8)
        doc = {
            'tx_id': tx_id,
            'participants': [{'name': n, 'state': 'BEGIN'} for n in names],
            'decision': None,
            'created': time.time(),
            'leader': self.leader_id,  # B2: epoch/leader marker
            'epoch': self.epoch,        # B2: epoch clock
        }
        self._save(doc)
        return tx_id

    def stage(self, tx_id, queue_name, payload):
        """Buffer one payload for queue_name of tx_id.

        Validates that queue_name is a participant of tx_id (stage for a
        queue that never began raises) and that the tx has no decision yet.
        Writes the payload to <qdir>/staged/<tx_id>/<seq>-<uuid>.msg with the
        same fsync-then-os.replace discipline MessageBus.put uses. The staged
        dir is BELOW the queue dir, so normal get() never sees it."""
        doc = self._load(tx_id)
        if doc.get('decision') is not None:
            raise TxError('tx %s already has decision %s; cannot stage'
                          % (tx_id, doc['decision']))
        name = str(queue_name)
        if not any(p['name'] == name for p in doc['participants']):
            raise TxError('queue %r is not a participant of tx %s'
                          % (name, tx_id))
        qdir = self._qdir(name)
        if not qdir.is_dir():
            raise TxError('participant queue dir missing for %s (stage %s)'
                          % (name, tx_id))
        try:
            blob = json.dumps(payload, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise TxError('payload for %s is not JSON-serializable: %s'
                          % (name, exc))
        sdir = qdir / 'staged' / tx_id
        sdir.mkdir(parents=True, exist_ok=True)
        self._seq += 1
        fn = '%d-%s.msg' % (self._seq, uuid.uuid4().hex)
        tmp = sdir / (fn + '.tmp')
        with open(str(tmp), 'w', encoding='utf-8') as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(sdir / fn))
        return fn

    def prepare(self, tx_id):
        """Make every staged payload of tx_id durable and immutable.

        Moves staged/<tx_id>/*.msg into <qdir>/prepared/<tx_id>/ with an
        atomic os.replace per file (each file was already fsync'd by stage),
        then records participant state PREPARED in the fsync'd journal. If any
        participant queue dir is missing it raises TxError; the caller may
        abort() to roll the transaction back."""
        doc = self._load(tx_id)
        if doc.get('decision') == 'COMMITTED':
            raise TxError('tx %s is already committed' % tx_id)
        if doc.get('decision') == 'ABORTED':
            raise TxError('cannot prepare aborted tx %s' % tx_id)
        prepared = []
        for p in doc['participants']:
            name = p['name']
            qdir = self._qdir(name)
            if not qdir.is_dir():
                raise TxError(
                    'participant queue dir missing for %s (prepare %s); '
                    'call abort() to roll back' % (name, tx_id))
            pdir = qdir / 'prepared' / tx_id
            pdir.mkdir(parents=True, exist_ok=True)
            sdir = qdir / 'staged' / tx_id
            if sdir.is_dir():
                for f in sorted(sdir.glob('*.msg')):
                    os.replace(str(f), str(pdir / f.name))
                try:
                    sdir.rmdir()
                except OSError:
                    pass
                try:
                    (qdir / 'staged').rmdir()  # only succeeds when empty
                except OSError:
                    pass
            p['state'] = 'PREPARED'
            self._save(doc)  # fsync'd journal state, participant by participant
            prepared.append(name)
        return {'tx_id': tx_id, 'status': 'prepared', 'prepared': prepared}

    def _publish(self, doc, name):
        """Move surviving prepared files of one participant into its queue
        dir with fresh canonical names; returns list of published file names.
        Files already moved are skipped (idempotent redo)."""
        qdir = self._qdir(name)
        if not qdir.is_dir():
            raise TxError('participant queue dir missing for %s (publish %s)'
                          % (name, doc['tx_id']))
        pdir = qdir / 'prepared' / doc['tx_id']
        tail = doc['tx_id'][len('tx-'):]
        moved = []
        if pdir.is_dir():
            for f in sorted(pdir.glob('*.msg')):
                dst = qdir / (_CANON % (time.time_ns(),
                                        tail + '-' + uuid.uuid4().hex))
                os.replace(str(f), str(dst))
                moved.append(dst.name)
            try:
                pdir.rmdir()
            except OSError:
                pass
            try:
                (qdir / 'prepared').rmdir()  # only succeeds when empty
            except OSError:
                pass
        return moved

    def commit(self, tx_id):
        """Publish every prepared message of tx_id to its queue atomically.

        WRITE-AHEAD: journal['decision'] = 'COMMITTED' is fsync'd FIRST; then
        each prepared file is os.replace'd into the real queue dir under a
        fresh canonical '%020d-%s.msg' name and the participant journal state
        is updated to COMMITTED (+ts) and fsync'd. commit() returns only after
        all participants are published. Idempotent: files already moved are
        skipped, so committing twice is a no-op reporting 'already-committed'
        and a retry after a crash between the decision write and the moves
        finishes the interrupted publish."""
        doc = self._load(tx_id)
        if doc.get('decision') == 'ABORTED':
            raise TxError('cannot commit aborted tx %s' % tx_id)
        already = doc.get('decision') == 'COMMITTED'
        if not already:
            anchor = self._prepared_hash(doc)
            doc['decision'] = 'COMMITTED'
            doc['anchor'] = anchor
            self._save(doc)  # decision durable BEFORE any file becomes visible
        published = []
        for p in doc['participants']:
            if p['state'] == 'COMMITTED':
                continue  # already done (idempotent redo / earlier commit)
            moved = self._publish(doc, p['name'])
            published.extend({'queue': p['name'], 'file': f} for f in moved)
            p['state'] = 'COMMITTED'
            p['ts'] = time.time()
            self._save(doc)
        return {'tx_id': tx_id,
                'status': 'already-committed' if already else 'committed',
                'published': published,
                'anchor': doc.get('anchor')}

    def _prepared_hash(self, doc):
        """F3: content anchor over prepared payloads."""
        import hashlib
        h = hashlib.sha256()
        for p in doc['participants']:
            qd = self.root / 'fq' / p['name']
            pd = qd / 'prepared' / doc['tx_id']
            if pd.is_dir():
                for f in sorted(pd.iterdir()):
                    h.update(f.read_bytes())
        return h.hexdigest()[:16]

    @staticmethod
    def _cleanup_tx(qdir, tx_id):
        """Delete staged+prepared files of tx_id under qdir and prune now
        empty tx/prepared/staged dirs. Returns number of files removed."""
        n = 0
        for sub in ('staged', 'prepared'):
            d = Path(qdir) / sub / tx_id
            if d.is_dir():
                for f in list(d.iterdir()):
                    try:
                        f.unlink()
                        n += 1
                    except OSError:
                        pass
                try:
                    d.rmdir()
                except OSError:
                    pass
            parent = Path(qdir) / sub
            if parent.is_dir():
                try:
                    parent.rmdir()   # only succeeds when empty
                except OSError:
                    pass
        return n

    def abort(self, tx_id):
        """Roll tx_id back: decision=ABORTED written first, then every staged
        and prepared file is deleted and the journal state set to ABORTED.
        abort after commit raises TxError; abort after abort is a no-op."""
        doc = self._load(tx_id)
        if doc.get('decision') == 'COMMITTED':
            raise TxError('cannot abort committed tx %s' % tx_id)
        if doc.get('decision') == 'ABORTED':
            return {'tx_id': tx_id, 'status': 'already-aborted',
                    'cleaned': []}
        doc['decision'] = 'ABORTED'
        self._save(doc)  # decision durable BEFORE any delete
        cleaned = []
        for p in doc['participants']:
            n = self._cleanup_tx(self._qdir(p['name']), tx_id)
            p['state'] = 'ABORTED'
            cleaned.append({'queue': p['name'], 'files_removed': n})
        self._save(doc)
        return {'tx_id': tx_id, 'status': 'aborted', 'cleaned': cleaned}

    # ------------------------------------------------------------ recovery
    def recover(self, tx_id=None, ttl_s=3600.0, leader=None, adopt=None):
        """B2 cluster crash healing over the journal dir (or one journal
        when tx_id is given).

        decision=COMMITTED  -> redo the commit: any prepared files that
                               survived the crash are published into their
                               queue dirs and the journal finished (files
                               already moved are skipped).
        decision=ABORTED    -> delete leftover staged/prepared files.
        no decision         -> undecided transaction: left in place and listed
                               ('left-undecided'); if older than ttl_s seconds
                               (default 3600) it is rolled back via abort
                               ('abort-ttl'). ttl_s=0 time-outs every
                               undecided tx because age >= 0 always holds.

        Cluster guards (B2):
          epoch-ahead    - journal written under a HIGHER epoch clock than
                           this coordinator's (a stale standby must never
                           clobber a newer coordinator's journals).
          foreign-leader - journal owned by another coordinator identity.
          redis-journal  - redis-backend transaction, owned by the
                           RedisTxCoordinator (file recovery skips it).
          adopt=<id>     - take over journals of a failed predecessor
                           coordinator (standby replay after failover);
                           journals must carry epoch <= this coordinator's.
        leader=<id>       heal only journals whose leader is <id>.

        Returns a list of action records, one per journal examined."""
        if tx_id is not None:
            jfiles = [self._jpath(tx_id)]
            if not jfiles[0].is_file():
                raise TxError('unknown transaction %s' % tx_id)
        else:
            jfiles = sorted(self._txdir.glob('*.json'))
        actions = []
        for jf in jfiles:
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                actions.append({'tx_id': jf.stem, 'action': 'unreadable',
                                'error': str(exc)})
                continue
            tid = doc.get('tx_id') or jf.stem
            if doc.get('backend') == 'redis':
                actions.append({'tx_id': tid, 'action': 'redis-journal',
                                'backend': 'redis'})
                continue
            doc_epoch = int(doc.get('epoch') or 0)
            if doc_epoch > self.epoch:
                actions.append({'tx_id': tid, 'action': 'epoch-ahead',
                                'epoch': doc_epoch,
                                'coordinator_epoch': self.epoch})
                continue
            eff = leader if leader is not None else self.leader_id
            owner = doc.get('leader')
            mine = (owner is None
                    or (eff is not None and owner == eff)
                    or (adopt is not None and owner == adopt
                        and doc_epoch <= self.epoch))
            if not mine:
                actions.append({'tx_id': tid, 'action': 'foreign-leader',
                                'leader': owner})
                continue
            decision = doc.get('decision')
            if decision == 'COMMITTED':
                try:
                    published = []
                    for p in doc.get('participants', []):
                        if p['state'] == 'COMMITTED':
                            continue
                        moved = self._publish(doc, p['name'])
                        published.extend(moved)
                        p['state'] = 'COMMITTED'
                        p['ts'] = time.time()
                        self._save(doc)
                    actions.append({'tx_id': tid, 'action': 'redo-commit',
                                    'files_published': len(published)})
                except TxError as exc:
                    actions.append({'tx_id': tid, 'action': 'redo-failed',
                                    'error': str(exc)})
            elif decision == 'ABORTED':
                removed = 0
                changed = False
                for p in doc.get('participants', []):
                    removed += self._cleanup_tx(self._qdir(p['name']), tid)
                    if p.get('state') != 'ABORTED':
                        p['state'] = 'ABORTED'
                        changed = True
                if changed:
                    try:
                        self._save(doc)
                    except TxError:
                        pass
                actions.append({'tx_id': tid, 'action': 'abort-cleanup',
                                'files_removed': removed})
            else:
                age = time.time() - float(doc.get('created') or 0.0)
                if age >= float(ttl_s):
                    self.abort(tid)
                    actions.append({'tx_id': tid, 'action': 'abort-ttl',
                                    'age_s': round(age, 3)})
                else:
                    actions.append({'tx_id': tid, 'action': 'left-undecided',
                                    'age_s': round(age, 3)})
        return actions

    def list_txs(self, state=None):
        """Journal summaries, optionally filtered by decision state.

        state matches the journal decision exactly ('COMMITTED', 'ABORTED');
        use 'UNDECIDED' (alias 'PENDING'/'OPEN') for transactions with no
        decision yet. Returns one dict per journal: tx_id, decision,
        participants [{name, state}], created, mtime."""
        want = None
        if state is not None:
            want = None if state in _UNDECIDED_STATES else state
        out = []
        for jf in sorted(self._txdir.glob('*.json')):
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if state is not None and doc.get('decision') != want:
                continue
            try:
                mtime = jf.stat().st_mtime
            except OSError:
                mtime = None
            out.append({'tx_id': doc.get('tx_id'),
                        'decision': doc.get('decision'),
                        'participants': doc.get('participants', []),
                        'created': doc.get('created'),
                        'mtime': mtime,
                        'backend': doc.get('backend'),
                        'leader': doc.get('leader'),
                        'epoch': doc.get('epoch')})
        return out

    # ---------------------------------------- B2 cluster extensions
    def discover_participants(self):
        """B2: participant discovery - union of live queue dirs under
        <root>/fq and every queue named in any journal. Returns sorted
        [{queue, dir, journals}] where dir marks a live queue directory
        and journals counts how many journals name that queue."""
        found = {}
        fq = self.root / 'fq'
        if fq.is_dir():
            for d in sorted(fq.iterdir()):
                if d.is_dir():
                    found.setdefault(d.name, {'queue': d.name, 'dir': True,
                                              'journals': 0})
        for jf in sorted(self._txdir.glob('*.json')):
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            for p in doc.get('participants', []):
                e = found.setdefault(str(p['name']),
                                     {'queue': str(p['name']), 'dir': False,
                                      'journals': 0})
                e['journals'] += 1
        return sorted(found.values(), key=lambda x: x['queue'])

    def promote(self, new_leader=None):
        """B2: standby-to-primary failover. Bumps the epoch clock and
        optionally adopts a new coordinator identity; callers then run
        recover(adopt=<failed leader>) to replay the predecessor's logs."""
        if new_leader is not None:
            self.leader_id = str(new_leader)
        self.epoch += 1
        return {'leader': self.leader_id, 'epoch': self.epoch}

    def cluster_status(self):
        """B2: coordinator view - epoch clock, leader, participants and
        journal census (incl. journals this coordinator must not touch)."""
        from collections import Counter
        census = Counter()
        for jf in sorted(self._txdir.glob('*.json')):
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
                census[doc.get('decision') or 'UNDECIDED'] += 1
            except (OSError, ValueError):
                census['unreadable'] += 1
        return {'leader': self.leader_id, 'epoch': self.epoch,
                'participants': self.discover_participants(),
                'journals': dict(census)}

    def journal_replay(self, tx_id=None, adopt=None):
        """B2: read-only log replay. Rebuilds the visible state a standby
        would see: for every journal this coordinator may heal (same
        leader, adopted predecessor, or leaderless), report its decision
        and how many prepared files are still pending publication. Never
        mutates."""
        if tx_id is not None:
            jfiles = [self._jpath(tx_id)]
            if not jfiles[0].is_file():
                raise TxError('unknown transaction %s' % tx_id)
        else:
            jfiles = sorted(self._txdir.glob('*.json'))
        out = []
        for jf in jfiles:
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                out.append({'tx_id': jf.stem, 'replayable': False,
                            'error': 'unreadable'})
                continue
            tid = doc.get('tx_id') or jf.stem
            if doc.get('backend') == 'redis':
                out.append({'tx_id': tid, 'backend': 'redis',
                            'replayable': False})
                continue
            doc_epoch = int(doc.get('epoch') or 0)
            owner = doc.get('leader')
            mine = (owner is None
                    or (self.leader_id is not None and owner == self.leader_id)
                    or (adopt is not None and owner == adopt
                        and doc_epoch <= self.epoch))
            pending = 0
            if mine and doc_epoch <= self.epoch:
                for p in doc.get('participants', []):
                    pd = self.root / 'fq' / p['name'] / 'prepared' / tid
                    if pd.is_dir():
                        pending += len(list(pd.iterdir()))
            out.append({'tx_id': tid, 'decision': doc.get('decision'),
                        'leader': owner, 'epoch': doc_epoch,
                        'replayable': bool(mine and doc_epoch <= self.epoch),
                        'pending_files': pending})
        return out


class RedisTxCoordinator:
    """B2: two-phase-commit coordinator over redis-backed MessageBus
    queues (real redis or fakeredis - the adapter only talks list ops).

    Why: the file TxManager moves real files under queue dirs and
    therefore rejects memory/redis buses. The redis adapter keeps the
    same write-ahead protocol but stages/prepares payloads in redis
    lists (pc:tx:<txid>:(staged|prepared):<qname>) that consumers never
    touch, and keeps the DECISION JOURNAL as a durable file under
    <root>/tx (tagged backend='redis') so a standby can replay a crash
    mid-commit. Commit pushes each prepared payload into the live queue
    list under a deterministic tx mid; recovery rescans the live list,
    so redo is idempotent (never double-delivers).

    Visibility: consumers only pop from the live queue key, so staged
    and prepared payloads are invisible until commit publishes them."""

    def __init__(self, root, coordinator_id=None, prefix=''):
        self.root = Path(root)
        self._txdir = self.root / 'tx'
        self._txdir.mkdir(parents=True, exist_ok=True)
        self.coordinator_id = coordinator_id
        self.prefix = str(prefix or '')   # global redis namespace
        self._buses = {}   # queue name -> redis-backed MessageBus

    def add_bus(self, bus):
        """Register one participant redis-backed bus (kind='redis' and
        sharing the coordinator's redis store with the other buses)."""
        if getattr(bus, 'kind', '?') != 'redis' or getattr(bus, '_redis', None) is None:
            raise TxError('RedisTxCoordinator participants must be redis-'
                          'backed MessageBus instances (got kind=%r)'
                          % getattr(bus, 'name', '?'))
        self._buses[str(bus.name)] = bus
        return self

    # --------------------------------------------------- journal (file)
    def _jpath(self, tx_id):
        if not isinstance(tx_id, str) or not _TXID_RE.match(tx_id):
            raise TxError('malformed tx_id: %r' % (tx_id,))
        return self._txdir / (tx_id + '.json')

    def _save(self, doc):
        TxManager._atomic_write(self._jpath(doc['tx_id']),
                                json.dumps(doc, ensure_ascii=False, indent=1))

    def _load(self, tx_id):
        p = self._jpath(tx_id)
        if not p.is_file():
            raise TxError('unknown transaction %s' % tx_id)
        try:
            doc = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise TxError('corrupt journal for %s: %s' % (tx_id, exc))
        if doc.get('tx_id') != tx_id:
            raise TxError('journal tx_id mismatch for %s' % tx_id)
        return doc

    def _skey(self, tx_id, phase, qname):
        return '%spc:tx:%s:%s:%s' % (self.prefix, tx_id, phase, qname)

    # ------------------------------------------------------ lifecycle
    def begin(self, participants):
        """Open a redis transaction over the given participant queues
        (names or redis MessageBus instances registered via add_bus)."""
        names = []
        for b in participants:
            if isinstance(b, str):
                name = b
            else:
                if getattr(b, 'kind', '?') != 'redis' or getattr(b, '_redis', None) is None:
                    raise TxError('redis tx participant must be a redis-'
                                  'backed MessageBus or a queue name')
                name = str(b.name)
            if not name:
                raise TxError('empty participant queue name')
            if name not in names:
                names.append(name)
        if not names:
            raise TxError('begin requires at least one participant queue')
        tx_id = 'tx-' + secrets.token_hex(8)
        doc = {'tx_id': tx_id, 'backend': 'redis',
               'coordinator': self.coordinator_id,
               'participants': [{'name': n, 'state': 'BEGIN'}
                                for n in names],
               'decision': None, 'created': time.time()}
        self._save(doc)
        return tx_id

    def stage(self, tx_id, queue_name, payload):
        """Buffer one payload for queue_name (invisible until commit)."""
        doc = self._load(tx_id)
        if doc.get('decision') is not None:
            raise TxError('tx %s already has decision %s; cannot stage'
                          % (tx_id, doc['decision']))
        name = str(queue_name)
        if not any(p['name'] == name for p in doc['participants']):
            raise TxError('queue %r is not a participant of tx %s'
                          % (name, tx_id))
        bus = self._buses.get(name)
        if bus is None:
            raise TxError('no redis bus registered for %r (add_bus)' % name)
        try:
            blob = json.dumps(payload, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise TxError('payload for %s is not JSON-serializable: %s'
                          % (name, exc))
        mid = '%s-%s-%s' % (name, tx_id, uuid.uuid4().hex[:8])
        bus._redis.rpush(self._skey(tx_id, 'staged', name),
                         json.dumps({'mid': mid, 'blob': blob},
                                    ensure_ascii=False))
        return mid

    def _move_staged(self, doc, name):
        bus = self._buses.get(name)
        if bus is None:
            return 0
        src = self._skey(doc['tx_id'], 'staged', name)
        dst = self._skey(doc['tx_id'], 'prepared', name)
        n = 0
        while True:
            try:
                item = bus._redis.rpoplpush(src, dst)
            except Exception:
                break
            if item is None:
                break
            n += 1
        return n

    def prepare(self, tx_id):
        """Move every staged payload into its prepared list (durable
        journal state per participant)."""
        doc = self._load(tx_id)
        if doc.get('decision') == 'COMMITTED':
            raise TxError('tx %s is already committed' % tx_id)
        if doc.get('decision') == 'ABORTED':
            raise TxError('cannot prepare aborted tx %s' % tx_id)
        for p in doc['participants']:
            n = self._move_staged(doc, p['name'])
            p['state'] = 'PREPARED'
            p['moved'] = n
            self._save(doc)
        return {'tx_id': tx_id, 'status': 'prepared'}

    def _live_has_mid(self, bus, mid):
        try:
            items = bus._redis.lrange(bus._list_key(), 0, -1) or []
        except Exception:
            return False
        for it in items:
            try:
                if json.loads(it.decode('utf-8')).get('mid') == mid:
                    return True
            except Exception:
                pass
        return False

    def _publish_prepared(self, doc, name):
        """Publish prepared payloads into the live queue; skip mids
        already visible (idempotent redo)."""
        bus = self._buses.get(name)
        if bus is None:
            raise TxError('no redis bus registered for %r (recover/commit)'
                          % name)
        key = self._skey(doc['tx_id'], 'prepared', name)
        out = []
        while True:
            raw = bus._redis.lpop(key)
            if raw is None:
                break
            try:
                item = json.loads(raw.decode('utf-8'))
            except Exception:
                continue
            mid = item.get('mid')
            blob = item.get('blob')
            if blob is None:
                continue
            if self._live_has_mid(bus, mid):
                continue
            try:
                msg = json.loads(blob)
            except Exception:
                continue
            if isinstance(msg, dict):
                msg.setdefault('mid', mid)
            bus.put(msg)
            out.append(mid)
        return out

    def commit(self, tx_id):
        """Decision=COMMITTED written to the durable file journal FIRST,
        then every prepared payload is pushed into its live queue list."""
        doc = self._load(tx_id)
        if doc.get('decision') == 'ABORTED':
            raise TxError('cannot commit aborted tx %s' % tx_id)
        already = doc.get('decision') == 'COMMITTED'
        if not already:
            doc['decision'] = 'COMMITTED'
            self._save(doc)
        published = []
        for p in doc['participants']:
            if p['state'] == 'COMMITTED':
                continue
            mids = self._publish_prepared(doc, p['name'])
            published.append({'queue': p['name'], 'mids': mids})
            p['state'] = 'COMMITTED'
            p['ts'] = time.time()
            self._save(doc)
        return {'tx_id': tx_id,
                'status': 'already-committed' if already else 'committed',
                'published': published}

    def _cleanup(self, doc):
        removed = 0
        for p in doc.get('participants', []):
            bus = self._buses.get(p['name'])
            if bus is None:
                continue
            for phase in ('staged', 'prepared'):
                k = self._skey(doc['tx_id'], phase, p['name'])
                try:
                    removed += int(bus._redis.llen(k) or 0)
                    bus._redis.delete(k)
                except Exception:
                    pass
        return removed

    def abort(self, tx_id):
        """Roll back: decision=ABORTED first, then drop staged+prepared."""
        doc = self._load(tx_id)
        if doc.get('decision') == 'COMMITTED':
            raise TxError('cannot abort committed tx %s' % tx_id)
        if doc.get('decision') == 'ABORTED':
            return {'tx_id': tx_id, 'status': 'already-aborted',
                    'cleaned': 0}
        doc['decision'] = 'ABORTED'
        self._save(doc)
        removed = 0
        for p in doc['participants']:
            removed += self._cleanup(doc)
            p['state'] = 'ABORTED'
        self._save(doc)
        return {'tx_id': tx_id, 'status': 'aborted', 'cleaned': removed}

    # --------------------------------------------------------- recovery
    def recover(self, tx_id=None, ttl_s=3600.0):
        """B2: crash healing for redis journals. COMMITTED journals are
        redo-published (idempotent); ABORTED journals are cleaned;
        undecided journals are aborted past ttl_s. Journals without
        backend='redis' are skipped (they belong to the file TxManager)."""
        if tx_id is not None:
            jfiles = [self._jpath(tx_id)]
            if not jfiles[0].is_file():
                raise TxError('unknown transaction %s' % tx_id)
        else:
            jfiles = sorted(self._txdir.glob('*.json'))
        actions = []
        for jf in jfiles:
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
            except (OSError, ValueError) as exc:
                actions.append({'tx_id': jf.stem, 'action': 'unreadable',
                                'error': str(exc)})
                continue
            tid = doc.get('tx_id') or jf.stem
            if doc.get('backend') != 'redis':
                actions.append({'tx_id': tid, 'action': 'file-journal'})
                continue
            decision = doc.get('decision')
            if decision == 'COMMITTED':
                try:
                    published = []
                    for p in doc.get('participants', []):
                        if p['state'] == 'COMMITTED':
                            continue
                        mids = self._publish_prepared(doc, p['name'])
                        published.append({'queue': p['name'], 'mids': mids})
                        p['state'] = 'COMMITTED'
                        p['ts'] = time.time()
                        self._save(doc)
                    actions.append({'tx_id': tid, 'action': 'redo-commit',
                                    'published': published})
                except TxError as exc:
                    actions.append({'tx_id': tid, 'action': 'redo-failed',
                                    'error': str(exc)})
            elif decision == 'ABORTED':
                removed = self._cleanup(doc)
                actions.append({'tx_id': tid, 'action': 'abort-cleanup',
                                'removed': removed})
            else:
                age = time.time() - float(doc.get('created') or 0.0)
                if age >= float(ttl_s):
                    self.abort(tid)
                    actions.append({'tx_id': tid, 'action': 'abort-ttl',
                                    'age_s': round(age, 3)})
                else:
                    actions.append({'tx_id': tid, 'action': 'left-undecided',
                                    'age_s': round(age, 3)})
        return actions

    def list_txs(self, state=None):
        """Journal summaries (redis transactions only)."""
        out = []
        for jf in sorted(self._txdir.glob('*.json')):
            try:
                doc = json.loads(jf.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if doc.get('backend') != 'redis':
                continue
            if state is not None:
                want = None if state in _UNDECIDED_STATES else state
                if doc.get('decision') != want:
                    continue
            out.append({'tx_id': doc.get('tx_id'),
                        'decision': doc.get('decision'),
                        'participants': doc.get('participants', []),
                        'created': doc.get('created'),
                        'backend': 'redis',
                        'coordinator': doc.get('coordinator')})
        return out
