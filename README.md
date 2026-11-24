# Papercrane Artifact Lifecycle

[![CI](https://github.com/yuhang997613/papercrane/actions/workflows/ci.yml/badge.svg)](https://github.com/yuhang997613/papercrane/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> One repository, one subproject — part of a [29-repository research portfolio](https://github.com/yuhang997613?tab=repositories).

Lifecycle, evolution and resource management for **papercranes** — self-contained
wave-domain model artifacts that can be hatched, flown, folded, pooled, evolved,
quantised, registered and recycled.

This repository is a single-purpose export of the `papercrane` package from the
WeaveSummer monorepo (source commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`).
It contains the artifact lifecycle layer, its supporting schedulers, pools,
registry, meta-crane coordination layer, a `unified` management subsystem with
NIST ACVP conformance vectors, and the RTL/simulation assets that model the same
scheduling concepts in hardware.

`python verify.py` passes. `python -m pytest` passes (29 tests).

---

## What this is

A papercrane is a *model artifact plus lifecycle*: a wave-domain embedding and
layer stack (`Papercrane`) that also carries an agent memory, an inference policy,
a capability set, a fold strategy, a PCU budget and a lifecycle state. The
repository provides the machinery that manages such artifacts over time:

| Concern | Module | Entry point |
|---|---|---|
| Lifecycle state machine | `papercrane/lifecycle.py` | `LifecycleManager` |
| Morph (fold/split/merge/mirror) | `papercrane/morph.py` | `MorphEngine` |
| Evolution (mutate/crossover/select) | `papercrane/evolve.py` | `Evolver` |
| Pool scheduling (PCU allocation) | `papercrane/scheduler.py` | `PapercranePoolScheduler` |
| Memory pool (byte allocator) | `papercrane/memory_pool.py` | `MemoryPool` |
| Quantisation | `papercrane/quantize.py` | `Quantizer` |
| Registry / discovery / dispatch | `papercrane/registry.py` | `PapercraneRegistry` |
| Model core | `papercrane/papercrane.py` | `Papercrane` |
| Variant factory | `papercrane/variants.py` | `VariantFactory` |
| Meta-crane (emergent collectives) | `papercrane/meta_crane.py` | `MetaCrane` |
| Unified management subsystem | `papercrane/unified/` | `Manager` |
| RTL / simulation assets | `papercrane/sim/` | `weave_top.v`, `run_simulation.py` |

The full public surface is re-exported from `papercrane/__init__.py`
(102 names in `__all__`).

## Why it exists

Artifact lifecycle is normally implicit: a training script leaves a checkpoint
on disk and a serving script loads it. Papercrane makes the lifecycle explicit
and inspectable, so that a fleet of small artifacts can be:

1. **hatched** from a configuration (`VariantFactory`), not hand-assembled;
2. **flown** for inference/training while a state machine guards concurrent
   phases (`LifecycleManager`, which `MetaCrane` uses as an admission gate);
3. **folded** to fit a smaller device (`MorphEngine`, `Quantizer`);
4. **pooled** onto a fixed PCU/memory budget (`PapercranePoolScheduler`,
   `MemoryPool`, `PCUBinder`);
5. **evolved** under selection pressure (`Evolver`);
6. **discovered and dispatched** by capability (`PapercraneRegistry`);
7. **recycled and revived** without re-allocation (`LifecycleState.RECYCLED →
   READY`).

The same policy stack is modelled a second time in Verilog under
`papercrane/sim/` (PCU mesh, NoC routers, phase gate, eMRAM controller), which is
why the Python side talks in PCUs, nanosecond latency estimates and power
numbers.

## Lifecycle state machine

```
                      hatch()                 fly()
   CREATED ──► INITIALIZING ──► READY ──────────────► FLYING
      │             │             │  ▲                   │
      │             ▼             │  └────── land() ─────┘
      │           ERROR ◄─────────┘  ▲
      │             │   ▲            │  fold()      rest()
      │             │   └────────────┘  ▼            ▼
      │             │                FOLDING      RESTING
      │             │                   │            │
      │             │            unfold()│     wake() │
      │             │                   └──► READY ◄─┘
      ▼             ▼                        ▲
   RECYCLED ◄───────┴────────────────────────┘
      │
      └── revive() ──► READY
```

`recycle()` is legal from **every** state and always lands in `RECYCLED`;
`revive()` is the only exit from `RECYCLED`. Illegal transitions return `False`
instead of raising, and every accepted transition appends a `LifecycleEvent`
(`timestamp`, `from_state`, `to_state`, `detail`) to `history`.

| From | Allowed targets |
|---|---|
| `CREATED` | `INITIALIZING`, `RECYCLED` |
| `INITIALIZING` | `READY`, `ERROR` |
| `READY` | `FLYING`, `FOLDING`, `RESTING`, `RECYCLED` |
| `FLYING` | `READY`, `ERROR`, `RECYCLED` |
| `FOLDING` | `READY`, `RECYCLED` |
| `RESTING` | `READY`, `RECYCLED` |
| `RECYCLED` | `READY` |
| `ERROR` | `READY`, `RECYCLED` |

`MetaCrane` refuses inference unless the lifecycle is `READY` or `FLYING`
(`method='lifecycle_blocked'`), and wraps each `infer()` in `fly()` / `land()`.

## Feature list

**Lifecycle**
- 8-state `IntEnum` machine with an explicit transition table.
- Event history with monotonic timestamps and human-readable detail strings.
- Per-state hooks (`on(state, callback)`), fired after a transition.
- Convenience verbs: `hatch`, `fly`, `land`, `fold`, `unfold`, `rest`, `wake`,
  `recycle`, `revive`, `error`, `uptime`, `summary`.

**Morph / evolution**
- `fold(strategy)` for `QUANTIZE`/`PRUNE`/`DISTILL`/`COMPRESS` (only `QUANTIZE`
  mutates weights today), `unfold()` to clear the flag.
- `split(n)` — replicate the embedding across `n` children with reduced
  `n_layers`; `merge(cranes, alpha)` — weighted parameter interpolation;
  `mirror()` — zero-copy shared embedding; `hatch()` — factory-backed creation.
- `Evolver.step(population, fitness_fn)` — top-`population//5` selection,
  average-crossover, Gaussian mutation followed by row re-normalisation.

**Scheduling and pools**
- `PapercranePoolScheduler(total_pcu, strategy)` — contiguous first-fit PCU
  ranges, release/coalesce-on-release, utilisation accounting.
- `ScheduleStrategy` (`ROUND_ROBIN`, `LOAD_AWARE`, `ENERGY_AWARE`,
  `LATENCY_AWARE`, `MOE_ROUTED`) and `PoolTask`/`PoolAllocation` records.
- `MemoryPool(total_mb)` — first-fit byte allocator with free-segment list.
- `PCUBinder` — crane→PCU affinity with power/temperature bookkeeping.
- `TopologyManager` — 256-PCU→cluster partitioning and latency/power estimates.
- `MoERouter` — entropy-gated expert/precision/partition selection.

**Quantisation and deployment**
- Affine INT8 quantisation with `scale`/`zero_point`, dequantisation, and an
  in-place `compress_crane()` path.
- `EdgeDeployer` — memory/PCU admission checks, auto-fold on deploy, latency and
  throughput profiling.
- `Distiller` — embedding and soft-label (KL + MSE) distillation.
- `Ensemble` — weighted prediction fusion and loss-driven weight updates.
- `Profiler` — inference/training/memory timing helpers.

**Registry and orchestration**
- `PapercraneRegistry` — register/unregister, capability+group+status discovery,
  load-ordered dispatch with busy marking, heartbeat timeout cleanup, stats.
- `ThousandCraneCoordinator` — 1024-crane (32×32) mesh with entanglement groups,
  SYNC/SHARE/MIGRATE/HEARTBEAT/FAILOVER opcodes, load balancing and failover.
- `CraneOrchestrator` — pipeline/parallel/vote/cascade/ensemble helpers over a
  registry (see *Limitations* for the parts that are stubs).

**Collective intelligence**
- `MetaCrane` — Kuramoto-style order parameter over sub-crane phases with
  `ISLAND → EMERGENCE → CONVERGENCE → TRANSITION` phase machine, emergent
  property extraction, consensus distillation, failure tolerance.
- `SmartPapercrane` — the model core plus hierarchical memory, chain-of-thought,
  reflexion, adaptive policy selection, swarm intelligence and hardware bridge.

**Unified subsystem (`papercrane/unified/`)**
- Git-like repo store (`.pc/` objects, commits, log), file/image registry,
  three-way merge, cross-process queues, HMAC-authenticated quantum channels and
  an NT-like security kernel with audit log.
- Bytes-exact NIST ACVP known-answer verification for ML-KEM (FIPS 203) and
  ML-DSA (FIPS 204), with 5 conformance vector files (4.9 MB) under
  `papercrane/unified/vectors/acvp/`.

**RTL / simulation (`papercrane/sim/`)**
- 28 Verilog modules and testbenches: `weave_top`, PCU mesh tiles/collector/
  dispatcher, NoC v2/v3 routers, phase-gate unit, eMRAM v2 controller, MoE
  router v2, three-layer cognitive router.
- 15 XDC/SDC constraint files for `arty_a7`, `basys3`, `nexys_a7` and the
  internal blocks; Yosys/Vivado build scripts and a `Makefile` (`sim`, `synth`,
  `vivado`, `program`).

## API map

Everything below is importable from the package root unless noted.

| Module | Public symbols |
|---|---|
| `papercrane.config` | `PapercraneConfig`, `CraneVariant`, `FoldStrategy`, `AgentCapability` |
| `papercrane.papercrane` | `Papercrane`, `AgentMemory`, `InferencePolicy` |
| `papercrane.lifecycle` | `LifecycleManager`, `LifecycleState`, `LifecycleEvent`, `VALID_TRANSITIONS` |
| `papercrane.morph` | `MorphEngine` |
| `papercrane.evolve` | `Evolver` |
| `papercrane.variants` | `VariantFactory` |
| `papercrane.registry` | `PapercraneRegistry`, `CraneEntry` |
| `papercrane.scheduler` | `PapercranePoolScheduler`, `PoolTask`, `PoolAllocation`, `ScheduleStrategy` |
| `papercrane.memory_pool` | `MemoryPool` |
| `papercrane.quantize` | `Quantizer` |
| `papercrane.deploy` | `EdgeDeployer`, `EdgeProfile` |
| `papercrane.distill` | `Distiller` |
| `papercrane.ensemble` | `Ensemble` |
| `papercrane.pcu_bind` | `PCUBinder`, `PCUAffinity` |
| `papercrane.topology` | `TopologyManager` |
| `papercrane.profile` | `Profiler`, `CraneProfile` |
| `papercrane.moe_router` | `MoERouter`, `ExpertSpec` |
| `papercrane.orchestrator` | `CraneOrchestrator` |
| `papercrane.tools` | `AgentTool`, `ToolRegistry`, `DefaultAgentTools` |
| `papercrane.thousand_crane` | `ThousandCraneCoordinator`, `CraneNode`, `EntanglementGroup`, `CoopOpcode` |
| `papercrane.meta_crane` | `MetaCrane`, `MetaPhase`, `MetaCraneState`, `EmergentProperty`, `AdaptiveCouplingK`, `make_meta_crane` |
| `papercrane.serialize` | `save`, `load`, `save_npz`, `load_npz`, `checkpoint` |
| `papercrane.wave_embedding` | `WaveEmbedding` |
| `papercrane.layers` | `WATT`, `MoE`, `SSMCell`, `ManifoldResidual`, `AttnResidual`, `WaveGRUCell` |
| `papercrane.loss` | `CompositeLoss`, `ContrastiveLoss`, `compute_ppl` |
| `papercrane.adamw` / `wave_optimizer` | `AdamW`, `WaveAdam`, `SphereAdam`, `OrthoAdam`, `FreqAdam`, `HybridAdam` |
| `papercrane.intelligence` | `SmartPapercrane`, `HierarchicalMemory`, `ChainOfThought`, `ReflexionEngine`, `AdaptivePolicy`, `SwarmIntelligence`, `CricketBridge`, … |
| `papercrane.qis_compiler` | `PapercraneQisCompiler`, `Qis2Builder`, `QisRuntimeClient`, `PapercraneQisRunner` |
| `papercrane.unified` | `Manager`, `Repo`, `FS`, `ImageRegistry`, `Mirror`, `QuantumChannel`, `SecKernel`, `merge_text`, `merge_trees` |
| `papercrane.quantum_bridge` | `QuantumBridgeConfig`, `QuantumSQLBridge`, `TxBridge`, `QuantumVCBridge`, `ContainerBridge`, `ProtocolBridge` (requires the sibling `quantum_comm` package) |

`Papercrane` itself (the artifact) exposes:

```python
predict(ctx_tokens) -> np.ndarray      # forward pass
train_step(ctx_tokens, target) -> float
eval_ppl(tokens, max_eval=500) -> float
memorize(key, value) / recall(key)     # agent memory
reflect(ctx) -> str                    # memory similarity probe
fold(strategy) / unfold()              # morph in place
clone(new_id="") / merge(other, alpha=0.5)
summary() -> str
```

## Quick start

```bash
python verify.py                 # provenance + compile + README-link check
python -m pytest -q              # 29 unit tests, no network
```

Minimal artifact lifecycle (runs as-is; prints UTF-8 block characters, so on a
legacy GBK console set `PYTHONIOENCODING=utf-8` first):

```python
from papercrane import (LifecycleManager, VariantFactory, CraneVariant,
                        FoldStrategy, MorphEngine, PapercranePoolScheduler,
                        MemoryPool, Quantizer, PapercraneRegistry, AgentCapability)

lc = LifecycleManager("crane-1")
lc.hatch(); lc.fly(); lc.land(); lc.fold(); lc.unfold()
print(lc.summary(), lc.history[-1])

crane = VariantFactory.create(CraneVariant.V3_GRU_COMPOSITE, dim=16)
crane.emb.init_vocab(list("abcdefgh"), strategy="hash")

morph = MorphEngine()
morph.fold(crane, FoldStrategy.QUANTIZE)
children = morph.split(crane, num_splits=2)
merged = morph.merge(children, alpha=0.5)

pool = PapercranePoolScheduler(total_pcu=64)
alloc = pool.allocate("crane-1", 16)          # PCU 0..15
pool.release("crane-1")

mem = MemoryPool(total_mb=8.0)
mem.allocate("crane-1:emb", 64 * 1024)

reg = PapercraneRegistry()
reg.register("crane-1", group="edge", capabilities=[AgentCapability.INFER], pcu_count=16)
print(reg.dispatch(AgentCapability.INFER, group="edge"))
print(reg.stats())
```

Quantise in place and measure the error:

```python
import numpy as np
from papercrane import Quantizer, VariantFactory, CraneVariant

c = VariantFactory.create(CraneVariant.FINAL_CHAR, dim=32)
c.emb.init_vocab(list("abcdefghijklmnop"), strategy="random")
before = c.emb.matrix.copy()
Quantizer.compress_crane(c)
print("max abs error:", float(np.max(np.abs(before - c.emb.matrix))))
```

## Tests

```bash
python -m pytest -q              # configured testpaths: papercrane/tests
python -m pytest papercrane/tests -q
python -m pytest -q --collect-only
```

| Suite | Tests | Status | Notes |
|---|---:|---|---|
| `papercrane/tests/test_meta_crane.py` | 29 | pass | self-contained; needs only `numpy` + `pytest` |
| `papercrane/unified/tests/` | 28 | 20 pass / 8 fail | 8 need the native `pc_kernel` shared library (`vecbuild`), which is not built in this export |
| root-level `test_*.py` + `quantum_bridge/test_quantum_bridge.py` | n/a | not collected | 7 integration modules that import sibling monorepo packages (`wave_domain`, `quantum_comm`); excluded from this repository's CI |

The 29-test suite covers meta-crane construction, order-parameter evolution,
phase transitions and callbacks, emergent properties, failure tolerance,
lifecycle integration, interface compatibility and two performance budgets
(<50 ms/tick for 8 cranes, <100 ms/infer).

CI runs `python verify.py` plus the 29-test suite on Python 3.11 and 3.13.

## Applications

- **Edge model fleets** — hatch many small variants, fold and deploy them within a
  fixed PCU/memory envelope (`VariantFactory` + `EdgeDeployer` + pools).
- **Artifact lifecycle services** — expose `LifecycleManager` transitions and
  `PapercraneRegistry` discovery as the API of a model-serving control plane.
- **Evolutionary architecture search** — use `Evolver` over `Papercrane`
  populations with a task-specific fitness function.
- **Collective inference research** — `MetaCrane` couples sub-cranes through a
  Kuramoto order parameter and switches between island voting and consensus
  fusion as the collective synchronises.
- **Hardware/software co-design** — the `sim/` RTL models the same PCU mesh,
  NoC and phase-gate concepts, so scheduling policies can be prototyped in
  Python and then mirrored in Verilog.
- **Post-quantum conformance testing** — the `unified` subsystem ships NIST ACVP
  KAT vectors for ML-KEM/ML-DSA and byte-exact checkers.

## Limitations

These are measured properties of the exported code, not hypotheticals; see
[docs/REVIEW.md](docs/REVIEW.md) for the evidence.

- **Folding is destructive.** `Papercrane.fold()` snaps weights to a 127-level
  grid and `unfold()` only flips flags; the round-trip loses information
  (measured: ~1.1 % max relative error at `dim=16`).
- **`.pcr` load is write-only.** `serialize.load()` unpacks the header but drops
  the tensor block, returning metadata instead of weights. Use
  `save_npz`/`load_npz` for a working round-trip, or `load(path, factory)` (which
  returns the factory unchanged).
- **`CraneOrchestrator.dispatch()` returns `None`** by construction; it
  dispatches in the registry but discards the id. `run_pipeline()` returns zero
  vectors.
- **`ScheduleStrategy` is inert.** `PapercranePoolScheduler` accepts the strategy
  but always performs contiguous first-fit.
- **Pool release is per-crane-id.** Allocating twice for the same `crane_id`
  overwrites the bookkeeping and leaks the first range; releasing once freed 24
  of 32 PCUs in the probe (8 leaked).
- **Hook failures are silent.** `LifecycleManager._fire_hooks` swallows every
  exception, so a broken callback leaves no trace.
- **`summary()` uses Unicode block glyphs** (`█`/`░`) and raises
  `UnicodeEncodeError` on a GBK console unless `PYTHONIOENCODING=utf-8` is set.
- **`MemoryPool.free()` does not coalesce** adjacent segments, so a
  long-running pool can fragment even with enough total bytes free.
- **Optional subsystems fail soft.** `papercrane/intelligence/__init__.py` and
  `papercrane/__init__.py` print import failures to stdout and set symbols to
  `None`; `cpbl_scheduler.py`, `quantum_bridge/` and the root-level integration
  tests need sibling monorepo packages that are not part of this export.
- **The 8 failing `unified` tests** need a compiled native kernel
  (`pc_kernel`), which requires a toolchain and is out of scope for this
  dependency-light checkout.

## Repository layout

```
.
├── README.md            this document
├── verify.py            self-check: provenance, compile, README links
├── Makefile             make verify | test | check
├── pyproject.toml       packaging + pytest rootdir + testpaths
├── PROVENANCE.json      316 file hashes (source path, source hash, export hash)
├── docs/
│   ├── ARCHITECTURE.md  state machine, data model, schedulers, extension points
│   ├── REVIEW.md        review findings with reproduction evidence
│   └── LAYOUT.md        annotated file tree and where to add code
├── papercrane/          the package (204 Python files, ~56k lines)
└── .github/workflows/   CI: verify + unit tests on Python 3.11/3.13
```

See [docs/LAYOUT.md](docs/LAYOUT.md) for the full annotated tree.

## Provenance

Every one of the 316 exported files is recorded in
[PROVENANCE.json](PROVENANCE.json) with its source path, source SHA-256 and
export SHA-256. `python verify.py` re-hashes the tree, compiles every Python
file and resolves this README's relative links; the `provenance`, `python-compile`
and `readme-links` checks all pass.

- Source: WeaveSummer monorepo, commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`
- Extracted: 2026-11-25
- Files: 316 (7,951,356 bytes)
- This review adds only documentation, `pyproject.toml`, `Makefile` and CI; no
  file listed in `PROVENANCE.json` was modified.

## License

MIT. See [LICENSE](LICENSE).
