# relations.py - papercrane.unified global relation graph (v1.0.0).
#
# The guard used to know only its own one-to-one bindings and the
# scheduler only its own jobs. This module walks EVERY subsystem of a
# store and materialises one global relation graph:
#
#   nodes: user | agent | binding | target(file/repo/image/lib) | repo |
#          image | queue | channel | job | daemon | node(sched node) |
#          ledger-kind | collection(vector) | release | module
#   edges: owns(user->binding) tracks(agent->binding) targets(binding->target)
#          runs(job->image) executed-by(job->agent) supervises(daemon->image)
#          observed-in(binding->ledger-kind) indexes(collection->ledger-kind)
#          published(release->version) peer(node<->node) contains(...)
#
# Queries: neighbors(), path(), blast_radius() (transitive impact count),
# agent_lineage() (agent -> bindings -> targets -> jobs), stats().
# The graph is JSON round-trippable and rebuilt on demand, so it is always
# a view of real store state - never hand-maintained metadata.
from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path


class RelationError(Exception):
    pass


class RelationGraph:
    def __init__(self, root=None):
        self.root = Path(root) if root else None
        self.nodes = {}   # id -> {'id','type',**attrs}
        self.edges = []   # {'src','dst','rel',**attrs}
        self.built = None

    # ------------------------------------------------------------- build
    def add_node(self, nid, ntype, **attrs):
        rec = self.nodes.get(nid)
        if rec is None:
            rec = {'id': nid, 'type': ntype}
            self.nodes[nid] = rec
        rec.update(attrs)
        return rec

    def add_edge(self, src, dst, rel, **attrs):
        for e in self.edges:
            if e['src'] == src and e['dst'] == dst and e['rel'] == rel:
                e.update(attrs)
                return e
        e = {'src': src, 'dst': dst, 'rel': rel}
        e.update(attrs)
        self.edges.append(e)
        return e

    def build(self, manager):
        """Rebuild the graph from a live Manager (real store state)."""
        self.nodes, self.edges = {}, []
        root = Path(manager.root)
        self.root = root
        # --- guard bindings: users / agents / targets
        try:
            bindings = manager.guard().status() or {}
        except Exception:
            bindings = {}
        for bid, b in bindings.items():
            agent = b.get('agent_id') or 'agent-?'
            user = b.get('user') or 'ADMIN'
            kind = b.get('kind', 'file')
            target = b.get('target', '-')
            tnode = 'target:%s:%s' % (kind, target)
            self.add_node('binding:' + str(bid), 'binding', kind=kind,
                          target=target, protected=bool(b.get('protected')),
                          slo=b.get('slo_pct'))
            self.add_node('agent:' + str(agent), 'agent')
            self.add_node('user:' + str(user), 'user')
            self.add_node(tnode, 'target', kind=kind, name=target)
            self.add_edge('user:' + str(user), 'binding:' + str(bid),
                          'owns')
            self.add_edge('agent:' + str(agent), 'binding:' + str(bid),
                          'tracks')
            self.add_edge('binding:' + str(bid), tnode, 'targets')
            cnt = b.get('counters', {})
            self.add_edge('binding:' + str(bid), 'ledger:' + kind,
                          'observed-in', polls=cnt.get('polls', 0),
                          drifts=cnt.get('drifts', 0))
        # --- scheduler: jobs / daemons / nodes
        sroot = root / 'sched'
        self.add_node('ledger:file', 'ledger-kind', kind='file')
        jobs = []
        jf = sroot / 'jobs.jsonl'
        if jf.is_file():
            for line in jf.read_text(encoding='utf-8').splitlines():
                if line.strip():
                    try:
                        jobs.append(json.loads(line))
                    except Exception:
                        continue
        for j in jobs[-200:]:
            jid = 'job:' + str(j.get('job_id'))
            self.add_node(jid, 'job', state=j.get('state'),
                          kind=j.get('kind'))
            img = str(j.get('image') or '-')
            self.add_node('image:' + img, 'image')
            self.add_edge(jid, 'image:' + img, 'runs',
                          state=j.get('state'))
            if j.get('agent_id'):
                self.add_node('agent:' + str(j['agent_id']), 'agent')
                self.add_edge(jid, 'agent:' + str(j['agent_id']),
                              'executed-by')
        df = sroot / 'daemons.json'
        if df.is_file():
            try:
                for d in json.loads(df.read_text(encoding='utf-8')):
                    did = 'daemon:' + str(d.get('daemon_id'))
                    self.add_node(did, 'daemon',
                                  state=d.get('state'),
                                  image=d.get('image'))
                    img = str(d.get('image') or '-') + ':' + str(
                        d.get('tag') or 'latest')
                    self.add_node('image:' + img, 'image')
                    self.add_edge(did, 'image:' + img, 'supervises')
            except Exception:
                pass
        nd = sroot / 'nodes'
        if nd.is_dir():
            for f in sorted(nd.glob('*.json')):
                try:
                    n = json.loads(f.read_text(encoding='utf-8'))
                except Exception:
                    continue
                nid = 'node:' + str(n.get('node_id'))
                self.add_node(nid, 'node',
                              heartbeat=n.get('heartbeat'))
        # --- repos / images / queues / channels on disk
        for sub, ntype in (('repos', 'repo'), ('registry', 'image'),
                           ('fq', 'queue'), ('keys', 'channel'),
                           ('vectors', 'collection')):
            d = root / sub
            if not d.is_dir():
                continue
            for p in sorted(d.iterdir()):
                if ntype == 'channel' and not p.name.endswith('.key'):
                    continue
                name = p.name.replace('.key', '')
                self.add_node('%s:%s' % (ntype, name), ntype)
        # --- vector collections index the ledger
        vd = root / 'vectors'
        if vd.is_dir():
            for p in sorted(vd.iterdir()):
                if p.is_dir():
                    self.add_edge('collection:' + p.name, 'ledger:file',
                                  'indexes')
        # --- releases
        rl = root / 'releases.jsonl'
        if rl.is_file():
            for line in rl.read_text(encoding='utf-8').splitlines()[-20:]:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                rid = 'release:' + str(r.get('version'))
                self.add_node(rid, 'release', commit=r.get('commit'),
                              marker=r.get('marker'))
        self.built = time.time()
        return self.stats()

    # ------------------------------------------------------------ query
    def neighbors(self, nid, rel=None, direction='both'):
        out = []
        for e in self.edges:
            if rel is not None and e['rel'] != rel:
                continue
            if direction in ('both', 'out') and e['src'] == nid:
                out.append({'node': e['dst'], 'rel': e['rel'],
                            'dir': 'out', **{k: v for k, v in e.items()
                                             if k not in ('src', 'dst',
                                                          'rel')}})
            if direction in ('both', 'in') and e['dst'] == nid:
                out.append({'node': e['src'], 'rel': e['rel'],
                            'dir': 'in', **{k: v for k, v in e.items()
                                            if k not in ('src', 'dst',
                                                         'rel')}})
        return out

    def path(self, a, b, max_depth=5):
        """Shortest undirected path between two nodes (BFS)."""
        if a == b:
            return [a]
        seen = {a}
        dq = deque([(a, [a])])
        while dq:
            cur, trail = dq.popleft()
            if len(trail) > max_depth:
                continue
            for nb in self.neighbors(cur):
                n = nb['node']
                if n == b:
                    return trail + [n]
                if n not in seen:
                    seen.add(n)
                    dq.append((n, trail + [n]))
        return []

    def blast_radius(self, nid, max_depth=4):
        """Transitive set of nodes reachable from nid (its impact area)."""
        seen = set()
        dq = deque([(nid, 0)])
        while dq:
            cur, d = dq.popleft()
            if d >= max_depth:
                continue
            for nb in self.neighbors(cur, direction='out'):
                n = nb['node']
                if n not in seen and n != nid:
                    seen.add(n)
                    dq.append((n, d + 1))
        by_type = {}
        for n in seen:
            t = self.nodes.get(n, {}).get('type', '?')
            by_type[t] = by_type.get(t, 0) + 1
        return {'node': nid, 'reachable': len(seen),
                'by_type': by_type, 'nodes': sorted(seen)}

    def agent_lineage(self, agent_id):
        """One agent's full lineage: bindings, targets, jobs, daemons."""
        aid = agent_id if agent_id.startswith('agent:') else (
            'agent:' + str(agent_id))
        out = {'agent': aid, 'bindings': [], 'targets': [],
               'jobs': [], 'daemons': []}
        for nb in self.neighbors(aid):
            n = nb['node']
            t = self.nodes.get(n, {}).get('type')
            if t == 'binding':
                out['bindings'].append(n)
                for nb2 in self.neighbors(n, rel='targets'):
                    out['targets'].append(nb2['node'])
            elif t == 'job':
                out['jobs'].append(n)
            elif t == 'daemon':
                out['daemons'].append(n)
        # jobs executed by this agent are linked job -> agent (in-edges)
        for nb in self.neighbors(aid, direction='in'):
            if self.nodes.get(nb['node'], {}).get('type') == 'job':
                if nb['node'] not in out['jobs']:
                    out['jobs'].append(nb['node'])
        return out

    def stats(self):
        by_type = {}
        for n in self.nodes.values():
            by_type[n['type']] = by_type.get(n['type'], 0) + 1
        by_rel = {}
        for e in self.edges:
            by_rel[e['rel']] = by_rel.get(e['rel'], 0) + 1
        return {'nodes': len(self.nodes), 'edges': len(self.edges),
                'by_type': by_type, 'by_rel': by_rel,
                'built': self.built}

    # ---------------------------------------------------------- persistence
    def to_dict(self):
        return {'fmt': 'pc-relations-1', 'nodes': self.nodes,
                'edges': self.edges, 'built': self.built}

    def save(self, path=None):
        p = Path(path) if path else (self.root / 'relations.json')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False),
                     encoding='utf-8')
        return p

    def load(self, path=None):
        p = Path(path) if path else (self.root / 'relations.json')
        d = json.loads(p.read_text(encoding='utf-8'))
        if d.get('fmt') != 'pc-relations-1':
            raise RelationError('unsupported graph format %r' % d.get('fmt'))
        self.nodes = d['nodes']
        self.edges = d['edges']
        self.built = d.get('built')
        self.root = p.parent
        return self
