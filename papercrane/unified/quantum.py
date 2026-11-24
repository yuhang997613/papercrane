# quantum.py - quantum-flavored ledger on real quantum_comm primitives.
# Every guard/library event can be appended to a QuantumSQL row log
# (quantum_comm QuantumSQL, sqlite) - the unified system's quantum
# ledger; falls back to a jsonl audit when quantum_comm is unavailable.
from __future__ import annotations
import json
import threading
from pathlib import Path

from ._util import now_iso


class QuantumLedgerError(Exception):
    pass


class QuantumLedger:
    """Append-only quantum row ledger for system events."""

    def __init__(self, manager, name='pc_ledger'):
        self.mgr = manager
        self.name = name
        self._lock = threading.Lock()
        self._qsql = None
        self._fallback = None
        self._rows = 0
        self._engine = 'off'
        self._init()

    def _init(self):
        try:
            from quantum_comm import QuantumSQL
            from quantum_comm.backends.storage import StorageBackend
            self._qsql = QuantumSQL(
                db_name='ql_' + self.name,
                rng=None,
                storage=StorageBackend(kind='sqlite',
                                       path=str(self.mgr.root /
                                                (self.name + '.sqlite'))))
            try:
                self._qsql.execute('CREATE TABLE qlog (data JSON)')
            except Exception:
                self._qsql.execute('SELECT * FROM qlog')
            self._engine = 'quantum_comm.QuantumSQL'
        except Exception as e:
            self._engine = 'jsonl-fallback'
            fb = self.mgr.root / (self.name + '.jsonl')
            self._fallback = fb
            fb.parent.mkdir(parents=True, exist_ok=True)
            self._last_err = str(e)[:160]

    def append(self, kind, target, event='poll', status='stable',
               changed=False, extra=None):
        """Append one ledger row (json payload)."""
        row = {'ts': now_iso(), 'kind': str(kind), 'target': str(target)[:120],
               'event': str(event), 'status': str(status)[:60],
               'changed': bool(changed)}
        if extra:
            row['extra'] = dict(extra)
        blob = json.dumps(row, ensure_ascii=False)
        with self._lock:
            if self._qsql is not None:
                try:
                    self._qsql.execute('INSERT INTO qlog VALUES ('
                                       + blob + ')')
                    self._rows += 1
                    return row
                except Exception as e:
                    self._qsql = None
                    self._engine = 'jsonl-fallback'
            if self._fallback is not None:
                with open(str(self._fallback), 'a', encoding='utf-8') as f:
                    f.write(blob + chr(10))
                self._rows += 1
        return row

    def read(self, n=20):
        """Last n rows (quantum select or fallback tail)."""
        out = []
        with self._lock:
            if self._qsql is not None:
                try:
                    res = self._qsql.execute('SELECT * FROM qlog')
                    if isinstance(res, dict):
                        rows = res.get('results', [])
                    elif hasattr(res, 'results'):
                        rows = res.results
                    else:
                        rows = []
                    for r in rows[-n:]:
                        if isinstance(r, dict) and isinstance(
                                r.get('metadata'), dict):
                            inner = r['metadata'].get('data')
                            if inner is not None:
                                out.append(dict(inner,
                                                _quantum=r.get('state_hash'),
                                                _entropy=r.get('entropy'),
                                                _phase=r.get(
                                                    'dominant_phase'),
                                                _amp=r.get('max_amplitude'),
                                                _spec=self._spec_of(r)))
                                continue
                        if isinstance(r, (list, tuple)) and r:
                            out.append(r[-1])
                        elif isinstance(r, dict):
                            out.append(r)
                        else:
                            out.append(str(r))
                    return out
                except Exception:
                    pass
            if self._fallback is not None and self._fallback.exists():
                lines = [x for x in
                         open(str(self._fallback), encoding='utf-8')
                         if x.strip()]
                out = [json.loads(x) for x in lines[-n:]]
        return out

    @staticmethod
    def _spec_of(r):
        """Top-4 amplitude magnitudes of the quantum state row."""
        try:
            import re
            txt = str(r.get('quantum_state_precision', ''))
            vals = re.findall(r'[-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?',
                              txt)
            mags = []
            i = 0
            while i + 1 < len(vals):
                try:
                    re_p = float(vals[i])
                    im_p = float(vals[i + 1])
                    mags.append((re_p * re_p + im_p * im_p) ** 0.5)
                except Exception:
                    pass
                i += 2
            mags.sort(reverse=True)
            tot = sum(mags) or 1.0
            return [round(m / tot, 4) for m in mags[:4]]
        except Exception:
            return []

    def entropy_mean(self):
        """Mean quantum entropy of recent rows (system entropy source)."""
        try:
            rows = self.read(30)
            ent = [float(x['_entropy']) for x in rows
                   if isinstance(x, dict) and x.get('_entropy') is not None]
            if not ent:
                return 0.0
            return sum(ent) / len(ent)
        except Exception:
            return 0.0

    def last_state_hash(self):
        """Quantum anchor of the newest ledger row (cascade tracing)."""
        try:
            rows = self.read(1)
            if rows and isinstance(rows[0], dict):
                return rows[0].get('_quantum')
        except Exception:
            return None
        return None

    def stats(self):
        """Ledger engine + row counts."""
        with self._lock:
            sql_n = None
            if self._qsql is not None:
                try:
                    res = self._qsql.execute('SELECT * FROM qlog')
                    if isinstance(res, dict):
                        rows = res.get('results', [])
                    elif hasattr(res, 'results'):
                        rows = res.results
                    else:
                        rows = []
                    sql_n = len(rows)
                except Exception:
                    sql_n = None
            return {'engine': self._engine, 'rows_known': self._rows,
                    'rows_sql': sql_n, 'file': str(self._fallback or
                                                   (self.mgr.root /
                                                    (self.name + '.sqlite')))}

    def verify(self):
        """Consistency probe: count matches expectation."""
        s = self.stats()
        ok = s['rows_sql'] is not None and s['rows_sql'] == s['rows_known']
        return {'ok': bool(ok), 'stats': s}