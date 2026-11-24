# papercrane.unified evidence runner -> UNIFIED_EVIDENCE.json (ASCII notes)
from __future__ import annotations
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HERE = Path(__file__).resolve().parent


def main() -> int:
    from papercrane.unified import selftest
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = selftest.main()
    out = buf.getvalue()
    ok = code == 0 and 'PC-UNIFIED-OK' in out
    passed = out.count('[PASS]')
    failed = out.count('[FAIL]')
    # A third verdict (2026-10-09 review, section 4-2): checks that could not be
    # exercised because an optional artifact or library is absent. They are
    # counted separately and reported, never folded into `passed`. `checks_total`
    # keeps including them so the total stays comparable across environments,
    # while `checks_executed` is what was actually verified.
    unsupported = out.count('[UNSUPPORTED]')
    # A failing count without the failing check is how a real failure stayed
    # invisible for a whole round: the evidence file recorded 578/579 and
    # nothing else, so the name and the detail had to be re-derived by hand.
    # The artifact now carries them.
    lines = out.splitlines()
    failures = []
    for i, line in enumerate(lines):
        if '[FAIL]' in line:
            detail = lines[i + 1].strip() if i + 1 < len(lines) else ''
            failures.append((line.strip() + ' | ' + detail)[:600])
    # Per-check enumeration. The aggregate alone left two questions unanswerable
    # for a reader holding only this file: WHICH 594 checks exist, and which of
    # them passed only because a dependency was absent. `checks` now carries
    # every verdict line the runner printed, in order. The text after the tag is
    # kept verbatim rather than split into name/detail, because the runner joins
    # them with a single space and any split would be a guess.
    enumerated = []
    for line in lines:
        for _v in ('PASS', 'FAIL', 'UNSUPPORTED'):
            _tag = '[%s] ' % _v
            if line.startswith(_tag):
                enumerated.append({'verdict': _v, 'text': line[len(_tag):]})
                break
    ev = {
        'tool': 'papercrane.unified',
        # `checks_total` includes unsupported checks so the total stays
        # comparable across environments; `checks_executed` is what actually
        # verified something. The earlier F4 change counted `unsupported` but
        # left this line as `passed + failed`, i.e. the code did not do what the
        # commit message and docs/ §6 said it did -- caught and corrected in the
        # same pass, and worth recording because it is the exact defect class
        # this review exists to find (a claim whose artifact disagrees).
        'checks_total': passed + failed + unsupported,
        'checks_executed': passed + failed,
        'checks_passed': passed,
        'checks_failed': failed,
        'checks_unsupported': unsupported,
        'checks_enumerated': len(enumerated),
        'checks': enumerated,
        'failures': failures,
        'marker': 'PC-UNIFIED-OK' if ok else 'PC-UNIFIED-FAIL',
        'selftest_exit': code,
        'version': '1.7.0',
        'notes_ascii': [
            'v1.6.0 pq: hash-based post-quantum signatures (LMS/Winternitz',
            '+Merkle, RFC 8554 family) with one-time-key reuse refusal',
            'v1.6.0 pq: hybrid KEM X25519 + real BB84 QKD from quantum_base',
            '(ML-KEM honestly reported unavailable in this environment)',
            'v1.6.0 pq: quantum observables (QBER/intrusion gap/CHSH 2.828/',
            'entanglement entropy) injected into the neural routing path',
            'v1.6.0 mcast: global hopping multicast (TTL, dedupe, HMAC',
            'per hop, tamper refusal, no central broadcaster)',
            'v1.6.0 kuramoto: continuous RK4 oscillator bank driving a',
            'smooth scheduling control signal (steady-state jump ~0)',
            'v1.6.0 guard: staged pipeline collect/features/neural/policy/',
            'decision/enforce/audit with timings, short-circuit, PQ-signed',
            'v1.6.0 boundaries: dynamic-import guards, SoftHsm PIN policy +',
            'scrypt + key-file second factor + lockout, PKCS#11-style',
            'provider conformance, writable mmap index with append/reload',
            'v1.5.0 defects: json was never imported in redis_full, so ACL',
            'persistence silently wrote empty files (now imported, errors',
            'surfaced via acl_error, and a static missing-import guard',
            'scans the whole package)',
            'v1.5.0 defects: length-prefixed KMS envelopes - a random',
            'nonce containing the delimiter broke ~5% of key blobs',
            'v1.5.0 defects: RedisRuntime now iterates with SCAN instead',
            'of blocking KEYS; ACL key patterns cover every key-taking',
            'command (multi-key included); HNSW save(mmap=True)',
            'v1.5.0 defects: CLI devops perf-gate/coverage/matrix/',
            'observability implemented; hardware HSM provider injectable',
            'and the audit chain can be signed by the key back end',
            'v1.4.0 pq: kmeans++ codebooks + ADC tables + float rerank',
            '(m16 adc 0.42 -> rerank 0.993, m32 -> 1.000, 16-32x smaller)',
            'v1.4.0 pq: metric-aware standardisation - cosine data must not',
            'be mean-centred (that broke ranking: recall 0.007 vs 0.42)',
            'v1.4.0 coverage: dynamic stdlib-trace gate, files discovered',
            'from the run, per-file report, least-covered/hottest lists',
            'v1.4.0 hsm: SoftHsm software back end (AES-GCM wrap with the',
            'key id as AAD, PIN enrolment) so HSM paths run without',
            'hardware; the PKCS#11 path stays and is labelled honestly',
            'v1.3.0 scale: IVF/IVF-PQ index - 10k build 0.16s, 100k p95',
            '3.8ms, numba/numexpr kernels, mmap storage, PQ codes',
            'v1.3.0 perf: redis SCAN cursor/pipeline/TTL policy/sampling',
            'v1.3.0 sec: redis ACL subset, per-tenant instances, KMS/HSM',
            'back ends, audit hash chain + HMAC, RBAC points, quota',
            'v1.3.0 ha: leader leases + auto election + fencing tokens,',
            'cluster-scoped locks, multi-process failover drill',
            'v1.3.0 cicd: perf regression gate, artifact signing, stdlib',
            'coverage gate, multi-OS matrix, tracing spans, grafana+alerts',
            'v1.3.0 neuro: sampling distillation, model registry+rollback,',
            'confidence->quota closed loop, vector context retrieval',
            'v1.3.0 product: TUI dashboard, deploy manifests (docker/',
            'compose/systemd/k8s), runbook + chaos drills + compatibility',
            'v1.2.0 pool: quantum+PCU+eMRAM+QIS in one resource pool',
            'v1.2.0 pool: no-central gossip (roster fan-out, LWW merge)',
            'v1.2.0 pool: tunnel balancing w/ crosstalk+temperature caps',
            'v1.2.0 pool: Wave-MoE sparse activation (barrier off sleep)',
            'v1.2.0 pool: QIS RTL inventory + real PCUScheduler/Kuramoto',
            'v1.1.0 global redis: per-store namespaces on one server,',
            'global queue/2PC/ops, scoped flush, runtime census',
            'v1.1.0 ops agent: agents drive pipeline/devops with audit',
            'v1.1.0 hnsw perf: cached matrix + heap beam search + bench',
            'v1.1.0 heavy gate: image/neuro/agentsched real selfcheck',
            'v1.0.0 redis: full self-built redis (strings/lists/hashes/',
            'sets/zsets/keys+expiry/pubsub/multi-exec/16 dbs/AOF)',
            'v1.0.0 vector: local HNSW ann db (recall-measured, persisted)',
            'v1.0.0 seed: LAN seed registry + dual-address discovery',
            'v1.0.0 cicd: one-stop pipeline + devops health/metrics/rollback',
            'v1.0.0 submodule: per-module selfcheck + evolution tracking',
            'v1.0.0 relations: global relation graph (agent lineage/radius)',
            'v0.16 redis: self-built RESP2 server+client real TCP',
            'v0.16 redis: probe tiers real-redis/self-redis/unreachable',
            'v0.16 B3: cross-process node drill (independent process)',
            'v0.16 C4: IANA timezones with real DST (zoneinfo)',
            'v0.16 neuro: hyper decode evidence landed in ledger',
            'v0.15 B3: HTTP RPC transport (remote.py NodeRpcServer/Client)',
            'v0.15 B3: envelope factory + execute shared file/RPC paths',
            'v0.15 B2: redis store probe real/fakeredis explicit + inject',
            'v0.15 C3: cold-start policy audit/strict + ledger rows',
            'v0.15 C4: night window clock source local/utc/offset',
            'v0.14 B2: cluster 2PC participants/epoch/promote/replay',
            'v0.14 B2: RedisTxCoordinator redis queue 2PC adapter',
            'v0.14 B3: remote-executor v1 envelope + result ack + nodes',
            'v0.14 B3: AgentDaemon cross-machine failover handoff',
            'v0.14 C3: object quota (rate x window) x habits cross-check',
            'v0.14 C4: rotation plan + night re-encrypt window',
            'v0.14 C4: explicit-key persist policy (block bypass)',
            'v0.13 landing: E1 target profiles, C3 hourly quota',
            'v0.13 landing: A4 rule-vs-neural conflict flag',
            'v0.13 landing: B2 tx leader epoch filter, B3 remote submit',
            'v0.13 landing: C4 master steward, D2 kpi ledger, A3 adapter',
            'v0.13 landing: D1 console watch cmd (js), desktop probe 200',
            'v0.12 P1: three-source risk (level x expert x novelty/session)',
            'v0.12 P2: guard federation fed_push/import + queue subscribe',
            'v0.12 P3: ns write channel (policy/guard-rules) + teams view',
            'v0.12 E3: session_risk continuous + triple-high protected audit',
            'v0.12 F1/F2: ledger entropy source + alert quantum_anchor',
            'v0.12 C1/C2: integrity cache + multi-anchor (enforce all)',
            'v0.12 F3: tx content anchor (idempotency probe) + corpus ledger',
            'v0.11 hyper decode: real HYPER_V3R decode 4.2s fields op/rd/rs',
            'v0.11 quantum: real ledger entropy/phase/amp into manifold feats',
            'v0.10 hypernet: HYPER_V3R/V4 real assets inventory + route slot',
            'v0.10 manifold: GRU sequence expert (quantum features opt-in)',
            'v0.10 neural sched: job rec neural annotation (agentsched)',
            'v0.10 worker: guard resident subprocess autopoll worker',
            'v0.9.0 quantum: QuantumLedger real QuantumSQL rows (量子台账)',
            'v0.9.0 ext: guard rules DSL + real-history expert training',
            'v0.9.0 fix: merge strategy(binary/ws/rename)+rename-rename',
            'v0.9.0 fix: ExactlyOnceConsumer dedupe ack (effectively-once)',
            'v0.9.0 fix: KeyVault import/remove explicit keys vault-managed',
            'v0.9.0 fix: demo-password risk report + boot WARN (sec)',
            'v0.8.0 training: formal LOTO_GUARD experts (MLP torch cuda,',
            'train/val, checkpoint guard_expert_<FAM>.pt + meta json)',
            'v0.8.0 training: routing first + expert inference fused in polls',
            'v0.7.0 governance: snapshot/telemetry/sec-audit/slo/kpi/corpus',
            'v0.7.0 governance: drift predictor + export bundle + ns deep views',
            'v0.6.0 guard enrich: drift grading/cause/alert bus/autopoll/rebind',
            'v0.6.0 neuro: Padmakali chain + LOTO pool deep fusion (route note)',
            'v0.5.1 guard: smart-pool agent one-to-one fixed-point tracking',
            'v0.5.1 guard: repo/image/library management + habit feed unified',
            'v0.5.0 tx: cross-queue two-phase commit (atomic publish)',
            'v0.5.0 sec: out-of-band seal anchor + enforced blocking',
            'v0.5.0 keys: master-key rotation/undo + passphrase escrow',
            'v0.4.1 merge: rename detection (exact+fuzzy) + ws auto-resolve',
            'v0.4.1 queue: transactional file backend (fsync+inproc claim/recover)',
            'v0.4.1 keys: KeyVault Fernet at-rest, policy auto-rotation, AESGCM enc',
            'v0.4.1 sec: integrity sealing + tamper detect + lockdown demo pws',
            'v0.4.1 habits: prototype memory + robust median/MAD threshold',
            'v0.4 sec: account expiry + password max age policies enforced at logon',
            'v0.4 sec: risk-based TOTP second factor (ELNN novelty, RFC6238 no-dep)',
            'v0.4 qc: channel key rotation with old-key grace (keep 3) + key stats',
            'v0.4 agentsched: AgentDaemon watch/burst supervision (backoff+cap)',
            'v0.4 resolve: interactive merge-conflict resolver (ours/theirs/base)',
            'v0.4 ns: linux-style namespace /etc /var /srv /dev /run /proc /home',
            'v0.4 desktop: papercrane console window (os.js + pc_console.js)',
            'Repo: git-like commit/checkout/branch snapshots (no git binary)',
            'Mirror: three-way diff3 merge (clean union / conflict markers / ff)',
            'MessageBus: durable file queue (cross-process) | memory | redis',
            'QuantumChannel: HMAC-SHA256 authenticated frames (channel key file)',
            'sec: NT-like kernel - accounts/groups/privileges/tokens/DACL/SRM/audit',
            'agentsched: jobs scheduled via weave_summer_os PCUScheduler + AgentPool',
            'habits: ELNN (neurocognitive) user-habit fingerprint, gradual re-adaptation',
        ],
    }
    with open(str(HERE / 'UNIFIED_EVIDENCE.json'), 'w',
              encoding='utf-8', newline='\n') as _ef:
        _ef.write(json.dumps(ev, indent=1, ensure_ascii=False) + '\n')
    print('EVIDENCE ' + json.dumps(ev, ensure_ascii=False))

    # The global flow diagram is generated FROM these artifacts, so it is
    # refreshed here, in the same step that writes them. Regenerating it by hand
    # is how a figure ends up quoting last week's numbers: the evidence moves,
    # nobody re-runs the generator, and the picture stays confident.
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location('os_global_flow',
                                                      ROOT / 'os_global_flow.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main([])
    except Exception as exc:
        print('os_global_flow: %s: %s' % (type(exc).__name__, exc))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
