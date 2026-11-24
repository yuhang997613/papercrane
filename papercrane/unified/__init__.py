# papercrane.unified - PaperCrane unified management layer
# git/linux-style repos + files, docker-like images (software-level reuse
# and deploy), mirror (three-way merge), queue (cross-process) and quantum
# channels (HMAC-authenticated), under an NT-like security kernel.
from __future__ import annotations

from .repo import Repo
from .fs import FS
from .images import ImageRegistry, IMAGE
from .mirror import Mirror
from .qc import QuantumChannel, MessageBus
from .sec import SecKernel, AccessToken, SecError
from .merge3 import merge_text, merge_trees

VERSION = '1.7.0'
__all__ = ['Repo', 'FS', 'ImageRegistry', 'IMAGE', 'Mirror', 'QuantumChannel',
           'MessageBus', 'SecKernel', 'AccessToken', 'SecError',
           'merge_text', 'merge_trees', 'Manager', 'VERSION']


class Manager:
    """Unified entry: one root dir manages repos / images / queues / mirrors
    under one security kernel (root/sec). Operations run as the current
    subject token; default subject is SYSTEM (bootstrap)."""

    def __init__(self, root, with_sec=True):
        import contextlib
        from pathlib import Path
        self.root = Path(root)
        self._cm = contextlib
        self.repos_root = self.root / 'repos'
        self.images_root = self.root / 'images'
        self.queues_root = self.root / 'queues'
        self.mirror_root = self.root / 'mirror'
        self._with_sec = with_sec
        (self.root / 'habits').mkdir(parents=True, exist_ok=True)
        self._sec = (SecKernel(self.root / 'sec', boot=True,
                               habits_dir=self.root / 'habits')
                     if with_sec else None)
        self._subject = (self._sec.token('SYSTEM') if self._sec else None)
        self._ns = None
        self._guard = None
        self._neuro = None
        self._ledger = None
        for d in (self.repos_root, self.images_root, self.queues_root,
                  self.mirror_root):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- security
    @property
    def sec(self):
        return self._sec

    @property
    def subject(self):
        return self._subject

    def login(self, name, pw):
        """Logon and become that user for subsequent operations."""
        if self._sec is None:
            raise SecError('manager has no security kernel')
        self._subject = self._sec.logon(name, pw)
        return self._subject

    def as_user(self, name, pw=None):
        """Impersonation context: run a block as another subject."""
        tok = self._sec.token(name) if pw is None else self._sec.logon(name, pw)
        return self._impersonate(tok)

    def as_token(self, token):
        return self._impersonate(token)

    def _impersonate(self, tok):
        @self._cm.contextmanager
        def _ctx():
            prev = self._subject
            self._subject = tok
            try:
                yield self
            finally:
                self._subject = prev
        return _ctx()

    # ---------------------------------------------------------------- repos
    def repo(self, name, create=True):
        return Repo(self.repos_root / str(name), create=create,
                    sec=self._sec, subject=self._subject)

    def fs(self, name=None):
        if name is None:
            return FS(self.repos_root, sec=self._sec, subject=self._subject)
        return self.repo(name).fs

    def images(self):
        return ImageRegistry(self.images_root, sec=self._sec,
                             subject=self._subject)

    def mirror(self):
        return Mirror(self.mirror_root)

    def queue(self, name, kind='file', url=None):
        return MessageBus(self.queues_root, str(name), kind=kind, url=url,
                          sec=self._sec, subject=self._subject)

    def channel(self, name, kind='file', url=None):
        return QuantumChannel(self.queues_root, str(name), kind=kind, url=url,
                              sec=self._sec, subject=self._subject)

    def habits(self, user):
        from .habits import HabitFingerprint
        return HabitFingerprint(self.root / 'habits', user)

    def tx(self):
        """Two-phase-commit coordinator for atomic cross-queue publish."""
        from .tx import TxManager
        return TxManager(self.root)

    def ledger(self):
        """Quantum-flavored event ledger (real QuantumSQL when available)."""
        from .quantum import QuantumLedger
        if self._ledger is None:
            self._ledger = QuantumLedger(self)
        return self._ledger

    def guard(self):
        """Agent one-to-one fixed-point tracking + library + fingerprint
        management on the smart agent pool."""
        from .guard import AgentGuard
        if self._guard is None:
            self._guard = AgentGuard(self)
        return self._guard

    def neuro(self):
        """Padmakali/LOTO neural-chain fusion facade."""
        from .neuro import NeuroLink
        if self._neuro is None:
            self._neuro = NeuroLink(self)
        return self._neuro

    @property
    def ns(self):
        """Linux-style namespace over this manager (mounts /etc /var /srv /
        /dev /run /proc /home)."""
        from .ns import Namespace
        if self._ns is None:
            self._ns = Namespace(self)
        return self._ns

    def sched(self):
        from .agentsched import AgentScheduler
        return AgentScheduler(self.root / 'sched', self)

    def vectors(self):
        """Local HNSW vector database (v1.0.0)."""
        from .vector import VectorStore
        if getattr(self, '_vectors', None) is None:
            self._vectors = VectorStore(self.root / 'vectors')
        return self._vectors

    def relations(self):
        """Global relation graph built from live store state."""
        from .relations import RelationGraph
        g = RelationGraph()
        g.build(self)      # build() returns stats; the graph is returned
        return g

    def pipeline(self, **kw):
        """CI/CD pipeline runner rooted at this store."""
        from .pipeline import Pipeline
        return Pipeline(self.root, **kw)

    def submodules(self):
        """Per-submodule self-check / evolution module."""
        from . import submodule
        return submodule

    def redis(self, url=None, store=None, namespace=None, kind=None):
        """GLOBAL redis service (v1.1.0): env PC_REDIS_URL or an embedded
        self-built redis, namespaced per store so several stores can share
        one server. Queues / 2PC / ops all run on it."""
        from .redis_global import RedisRuntime
        if getattr(self, '_redis_rt', None) is None:
            self._redis_rt = RedisRuntime(self, url=url, store=store,
                                          namespace=namespace, kind=kind)
        return self._redis_rt

    def pool(self, **kw):
        """Global compute pool (quantum + PCU + eMRAM + QIS) with tunnel /
        Wave-MoE coordinated scheduling (v1.2.0)."""
        from .pool import GlobalPool
        if getattr(self, '_pool', None) is None:
            self._pool = GlobalPool(self, **kw)
        return self._pool

    def ops(self, principal='ADMIN', **kw):
        """Agent-facing DevOps worker (pipeline/health/release/...)."""
        from .opsagent import OpsAgent
        return OpsAgent(self, principal=principal, **kw)

    def snapshot(self):
        out = {'version': VERSION, 'root': str(self.root)}
        if self._sec is not None:
            out['security'] = self._sec.stats()
        return out