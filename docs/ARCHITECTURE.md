# Architecture — Papercrane Artifact Lifecycle

This document describes the runtime architecture of the exported `papercrane`
package: the lifecycle state machine, the artifact data model, the morph and
evolution engines, the PCU/memory schedulers, the registry, the meta-crane
coordination layer, and the extension points a consumer is expected to use.

It reflects the code in this checkout (source commit
`a68ec4a0ce57ee1e455592095faafa563aa9da41`) as read and exercised during the
review; measured claims are reproduced in [REVIEW.md](REVIEW.md).

---

## 1. Scope and boundaries

The package is a **single-process Python control plane** for a fleet of model
artifacts. It does not serve HTTP, does not own a database, and does not require
a GPU. Its inputs are configurations and token strings; its outputs are mutated
artifacts, allocation decisions, state transitions and telemetry strings.

```
                 ┌──────────────────────────────────────────────────┐
   control plane │  lifecycle   morph   evolve   registry   pools   │
                 │   (state)   (shape) (search) (discovery) (bytes) │
                 └───────┬──────────┬─────────┬──────────┬──────────┘
                         │          │         │          │
                 ┌───────▼──────────▼─────────▼──────────▼──────────┐
   artifact      │  Papercrane: emb + layers + loss + optim + memory │
                 │  PapercraneConfig: dim/layers/precision/caps ...  │
                 └───────────────────────┬───────────────────────────┘
                                         │
                 ┌───────────────────────▼───────────────────────────┐
   substitution  │  papercrane/sim: PCU mesh, NoC, phase gate, eMRAM │
   layer         │  (Verilog models of the same scheduling policy)    │
                 └───────────────────────────────────────────────────┘
```

Subsystems that are present but **not on the dependency path of the control
plane**:

| Subsystem | Purpose | Coupling |
|---|---|---|
| `papercrane/unified/` | repo/image/queue/security management, PQC KATs | independent; used by its own `Manager` |
| `papercrane/sim/` | RTL + testbenches + vendor scripts | independent; no Python import edge |
| `papercrane/quantum_bridge/` | bridge to `quantum_comm` RTL concepts | needs sibling monorepo package |
| `papercrane/intelligence/` | memory/CoT/reflexion/swarm/flock agent layer | imports `..papercrane`, `..config` |
| `papercrane/cpbl_scheduler.py` | cognitive task scheduler | needs `torch`, `wave_domain` |

Dependency direction inside the package is acyclic and one-way:

```
config ──► wave_embedding / layers / loss / adamw ──► papercrane
                                                        │
        lifecycle ◄── meta_crane ──────────────────────┤
        registry  ◄── orchestrator / thousand_crane ───┤
        variants  ◄── morph / evolve ──────────────────┘
        scheduler, memory_pool, quantize, deploy, distill, ensemble, profile,
        topology, pcu_bind, moe_router   →  independent leaves
```

`papercrane/__init__.py` is the single aggregation point: it imports the 20-odd
core modules eagerly and the intelligence-layer extensions inside `try/except`
so a missing optional dependency degrades to `None` rather than failing import.

---

## 2. Lifecycle state machine

### 2.1 States

`LifecycleState(IntEnum)` is ordered by phase of life, not by severity:

| Value | State | Meaning |
|---:|---|---|
| 0 | `CREATED` | constructed, not yet initialised |
| 1 | `INITIALIZING` | resources being acquired |
| 2 | `READY` | idle and admissible for work |
| 3 | `FLYING` | executing inference/training |
| 4 | `FOLDING` | being compressed |
| 5 | `RESTING` | parked, resources retained |
| 6 | `RECYCLED` | released, revivable |
| 7 | `ERROR` | faulted, recoverable via `READY` |

`ERROR` is deliberately *not* terminal; `ERROR → READY` and `ERROR → RECYCLED`
are both legal, which is what allows a supervisor to retry a faulted artifact.

### 2.2 Transition relation

The machine is a table, `VALID_TRANSITIONS: Dict[LifecycleState, Set[...]]`,
evaluated by `LifecycleManager.transition(target, detail)`:

```
CREATED      → INITIALIZING, RECYCLED
INITIALIZING → READY, ERROR
READY        → FLYING, FOLDING, RESTING, RECYCLED
FLYING       → READY, ERROR, RECYCLED
FOLDING      → READY, RECYCLED
RESTING      → READY, RECYCLED
RECYCLED     → READY
ERROR        → READY, RECYCLED
```

Properties and invariants:

- **Total recycle.** Every state admits `RECYCLED`; shutdown never needs a
  special case.
- **Single revive gate.** `RECYCLED` admits only `READY`, so a recycled artifact
  cannot re-enter `FLYING` without re-initialisation semantics.
- **Fail-closed.** `transition()` returns `False` for an unknown or illegal
  target; it never raises and never mutates state. Callers that ignore the
  return value will silently stay put — `hatch()`, for example, returns `False`
  if either leg fails and leaves the machine in `INITIALIZING`.
- **Guarded verbs.** `unfold()` requires `FOLDING`, `wake()` requires `RESTING`,
  `revive()` requires `RECYCLED`; without the guard the table alone would allow
  `READY → READY` style no-ops.
- **History.** The constructor seeds history with a `CREATED → CREATED "born"`
  event, so `history[0]` is always valid and `uptime()` is well-defined even for
  a never-transitioned manager.
- **Hooks.** `on(state, callback)` registers a callable invoked with the manager
  *after* the state field and history have been updated. Exceptions inside hooks
  are swallowed (see REVIEW F-05); a hook cannot roll a transition back.

### 2.3 Integration points

`LifecycleManager` is not embedded in `Papercrane`; it is a separate object that
a supervisor owns. The only in-tree consumer is `MetaCrane`:

```python
MetaCrane.__init__            → LifecycleManager(meta_id); .hatch()
MetaCrane.infer(text)         → admit only if state.name in {"READY","FLYING"}
                                else return {'method': 'lifecycle_blocked', ...}
                              → .fly(); try: phase dispatch; finally: .land()
```

This is the reference pattern for gating expensive work on lifecycle state:
**check, transition, `try/finally` return to `READY`**. Note that `infer()`
compares `state.name` strings rather than enum members, which is brittle under
renaming but functionally correct today.

Sequence for a single guarded inference:

```
caller ──infer()──► MetaCrane ──state check──► LifecycleManager
                         │  READY/FLYING?  no ──► lifecycle_blocked (no fly)
                         │  yes
                         ├──fly()──► FLYING
                         ├──phase dispatch (ISLAND / EMERGENCE / CONVERGENCE)
                         └──finally land()──► READY
```

---

## 3. Data model

### 3.1 Enumerations (`papercrane/config.py`)

| Enum | Members | Used by |
|---|---|---|
| `CraneVariant` | `V1_QWT_WATT`, `V2_SSM_GRAD`, `V3_GRU_COMPOSITE`, `WORD_SSM_MANIFOLD`, `PROPER_ADAMW`, `TRAIN_CONTRASTIVE`, `FINAL_CHAR` | `Papercrane._build_layers`, `VariantFactory` |
| `FoldStrategy` | `NONE`, `QUANTIZE`, `PRUNE`, `DISTILL`, `COMPRESS` | `Papercrane.fold`, `EdgeDeployer` |
| `AgentCapability` | `INFER`, `TRAIN`, `MEMORY`, `TOOL_USE`, `PLAN`, `REFLECT`, `COLLABORATE` | `PapercraneRegistry`, `CraneOrchestrator` |

`CraneVariant` selects a layer topology, not a checkpoint: `V1` builds `WATT`
stacks plus a `MoE`; `V2`/`WORD` build `SSMCell` with a parallel `WATT` gate and
optional manifold/attention residuals; `V3`/`TRAIN_CONTRASTIVE` build a single
`WaveGRU`; `PROPER_ADAMW`/`FINAL_CHAR` build plain `WATT` stacks.

### 3.2 Configuration

`PapercraneConfig` is a flat dataclass (~40 fields) grouped in comment sections:
wave dimensions (`dim`, `hidden`, `n_layers`, `n_experts`), optimisation (`lr`,
`wd`, `grad_clip`, `beta1/2`), context (`ctx_len`, `temperature`), loss weights,
artifact traits (`variant`, `fold_strategy`, `capabilities`), edge budget
(`pcu_count`, `precision`, `quantized`, `max_memory_mb`), agent identity
(`agent_id`, `agent_group`, `max_memory_slots`, `tool_registry`) and Phase 0-4
feature flags (`enable_quantum_bridge`, `moe_cognitive_domain`, `sync_domain`,
`physics_moe`, `cpbl_enabled`, …).

`clone_with(**overrides)` rebuilds from `__dict__`, so any new field is cloned
automatically. Two caveats, both observable:

- `capabilities` is a `list`, and the shallow copy in `clone_with` shares the
  same list object between configs.
- `__post_init__` only fills `capabilities` when it is `None`; passing `[]` is
  preserved as empty.

### 3.3 The artifact

`Papercrane` composes four things:

```
Papercrane
├── cfg      PapercraneConfig
├── id       str  (defaults to "crane_<hex id()>")
├── emb      WaveEmbedding(dim)          # hash / random / trainable / pretrained
├── _layers  list of WATT | SSMCell | ManifoldResidual | AttnResidual
│   plus a variant-specific extra: .moe | ._watt | .gru
├── loss_fn  CompositeLoss(emb, cfg)     # .contrast_loss when weight > 0
├── memory   AgentMemory                 # short_term list, long_term dict ≤1024, episodic
├── policy   InferencePolicy             # greedy | sample | other
└── _step, _total_loss                   # running training statistics
```

| Record | Fields |
|---|---|
| `AgentMemory` | `short_term: List[Dict]`, `long_term: Dict[str, ndarray]` (FIFO-evicted at 1024 keys), `episodic: List[Dict]`; methods `remember`, `recall`, `snapshot` |
| `InferencePolicy` | `strategy: str`, `select(scores, temperature=0.05) -> int` |
| `LifecycleEvent` | `timestamp: float`, `from_state`, `to_state`, `detail: str` |

The artifact's own API is intentionally small: `predict`, `train_step`,
`eval_ppl`, `memorize`/`recall`/`reflect`, `fold`/`unfold`, `clone`/`merge`,
`summary`. Everything else (scheduling, registry, evolution) is external and
takes a `Papercrane` as an argument — this is what keeps the control plane
replaceable.

### 3.4 Control-plane records

| Record | Module | Fields |
|---|---|---|
| `CraneEntry` | `registry.py` | `crane_id`, `group`, `capabilities: List[int]`, `pcu_count`, `load: float`, `last_heartbeat`, `status` (`idle`/`busy`/`failed`), `tags` |
| `PoolTask` | `scheduler.py` | `task_id`, `required_dim`, `required_pcu`, `priority`, `max_latency_ns`, `wave_entropy` |
| `PoolAllocation` | `scheduler.py` | `crane_id`, `pcu_start`, `pcu_count`, `latency_estimate_ns` |
| `PCUAffinity` | `pcu_bind.py` | `pcu_id`, `bound_crane`, `bound_since`, `power_mw`, `temperature_c`, `state` |
| `ExpertSpec` | `moe_router.py` | `expert_id`, `pcu_range`, `load`, `speciality` |
| `EdgeProfile` | `deploy.py` | `model_size_bytes`, `latency_per_infer_ns`, `memory_usage_mb`, `pcu_utilization`, `throughput_tok_per_sec` |
| `CraneProfile` | `profile.py` | timing/memory measurements |
| `MetaCraneState` | `meta_crane.py` | `meta_id`, `phase`, `order_parameter`, `psi_mean`, `n_subcranes`, `n_alive`, `n_failed`, `emergence_count`, `last_emergence_event`, `consensus_confidence`, `creation_time` |
| `EmergentProperty` | `meta_crane.py` | `name`, `value`, `confidence`, `contributed_by`, `phase_at_birth`, `born_at`; `age_s()` |

### 3.5 Persistence formats (`papercrane/serialize.py`)

| Format | Layout | Status |
|---|---|---|
| `.pcr` (binary, magic `PCRN`, version 1) | `MAGIC(4) + VERSION(2) + HEADER_LEN(4) + JSON_HEADER + TENSOR_BLOCK`; each tensor is `dtype(1) + ndim(1) + shape(4·ndim) + raw` | writer complete; **reader drops the tensor block** (REVIEW F-02) |
| `.npz` | `numpy.savez_compressed`, flat `name_with_dots_replaced` keys plus a pickled `__meta__` entry | round-trips correctly (verified: 3 weights + meta) |
| `checkpoint(model, path, step, loss, ppl)` | convenience wrapper over `save()` with `step/loss/ppl` metadata | writes, inherits the reader defect |

Weight collection (`_collect_weights`) walks `dir(model)` recursively, collecting
every `ndarray` attribute and recursing into lists/tuples and arbitrary objects.
This is introspective rather than declarative: adding an ndarray attribute
silently adds it to checkpoints, and aliasing can duplicate data.

---

## 4. Morph engine and evolution

### 4.1 Fold / unfold

`fold(QUANTIZE)` maps the embedding matrix through

```
q  = round(x * 127)          # int8 grid
x' = int8(q) / 127.0         # back to float64
```

and sets `cfg.fold_strategy = strategy`, `cfg.quantized = True`. `unfold()`
resets both flags to `NONE`/`False` but **cannot restore the original weights**:
the 1/127 grid is lossy (documented limitation, REVIEW F-01). `PRUNE`,
`DISTILL` and `COMPRESS` currently record intent only — they do not modify
tensors.

### 4.2 Structural morphs (`MorphEngine`)

| Operation | Algorithm | Complexity |
|---|---|---|
| `split(crane, n)` | child `n_layers = max(1, parent.n_layers // n)`; copy embedding matrix/vocab/map into each child; ids `<parent>_split_<i>` | O(n · V·d) |
| `merge(cranes, alpha)` | clone first, then `base = alpha·base + (1-alpha)·other` per crane | O(k · V·d) |
| `mirror(crane)` | new `Papercrane` that *shares* the same `WaveEmbedding` object; mutations are visible on both sides | O(1) |
| `hatch(variant, **overrides)` | delegate to `VariantFactory.create` | O(build) |
| `fold` / `unfold` | delegate to `Papercrane` | O(V·d) |

`split()` re-uses the full embedding in every child rather than sharding it;
the expectation is that the *layer* stack is what is partitioned and the
embedding is the shared vocabulary substrate. `mirror()` is explicitly
zero-copy: it is an alias, not a snapshot — clone if you need independence.

The engine keeps a bounded operation log (`_history`, last 8 shown in
`summary()`), which is the only audit trail for structural morphs.

### 4.3 Evolution (`Evolver`)

```
select(pop, fitness, keep_top)   → top-k by descending fitness
step(pop, fitness):
    survivors = select(pop, keep_top = max(2, population_size // 5))
    while len(new) < population_size:
        child = crossover(a, b)  with probability crossover_rate and |survivors| ≥ 2
                else clone(random survivor)
        mutate(child)
    generation += 1
```

Mutation draws `N(0, mutation_rate)` per element of `emb._matrix`, then
re-normalises every row to unit L2 norm (`+1e-10` guard). Crossover is
`clone().merge(other, alpha=0.5)`, i.e. arithmetic recombination, not genetic
crossover of layers or hyperparameters. Fitness is a caller-supplied
`Callable[[Papercrane], float]`, so task-specific evaluation stays outside the
engine. The engine uses the global `numpy.random` stream — seed it externally
for reproducibility.

---

## 5. Schedulers and pools

### 5.1 PCU pool (`PapercranePoolScheduler`)

State: `total_pcu`, `strategy`, `_pcu_free: List[int]` (sorted), `_allocations:
Dict[int, PoolAllocation]` keyed by start PCU, `_crane_pcu_map: Dict[str,
(start, end)]`, `_total_scheduled`.

```
allocate(crane_id, n):
    if n > len(free): return None
    start   = free[0]
    take    = free[0:n];  free = free[n:]
    record  PoolAllocation(crane_id, start, n, latency = n * 3.0 ns)
    map[crane_id] = (start, start+n-1)
    allocations[start] = alloc

release(crane_id):
    (start, end) = map.pop(crane_id, None)
    free.extend(range(start, end+1)); free.sort()
    allocations.pop(start, None)
```

Characteristics:

- **Contiguous first-fit from the low end.** Fragmentation is bounded by the
  sorted-free-list discipline, and `release()` re-sorts, so freed ranges are
  reusable; there is no compaction and no per-PCU bitmap.
- **Latency model** is linear: `3 ns` per PCU, consistent with the
  `TopologyManager` intra-cluster estimate.
- **`strategy` is stored but not consulted** (REVIEW F-04): `ROUND_ROBIN`,
  `ENERGY_AWARE`, `MOE_ROUTED` all behave as first-fit today. `PoolTask`
  (priority, deadline, entropy) is defined but has no queue behind it, so there
  is no admission control or priority ordering.
- **Idempotence is not enforced**: a second `allocate()` for the same
  `crane_id` overwrites `_crane_pcu_map[crane_id]`, orphaning the first range
  (REVIEW F-06).
- **Accounting**: `utilization() = 1 - |free|/total`, `summary()` renders a
  20-cell bar.

### 5.2 Memory pool (`MemoryPool`)

A first-fit byte allocator over a single `[0, total_bytes)` segment list:

```
allocate(tag, size): existing tag → True; first segment with room → split; else False
free(tag):          push (start, end) back and sort   # no coalescing
utilization():      used_bytes / total_bytes
```

Because `free()` does not merge adjacent segments, alternating allocate/free of
different sizes can exhaust the allocator with sufficient aggregate free bytes
(external fragmentation). `allocate()` with an existing tag is a no-op that
returns `True` regardless of the requested size.

### 5.3 Binding, topology and MoE routing

- `PCUBinder`: 256 `PCUAffinity` slots; `bind(crane, preferred_pcu=-1)` honours a
  free preferred slot, else first idle; `unbind` returns the slot to `idle`.
  Used for affinity/NUMA-style placement, independent of the pool scheduler.
- `TopologyManager`: partitions `total` PCUs into `ceil(total/cluster_size)`
  clusters; `schedule(pcu_needed, label)` activates the needed clusters and
  returns `{task, pcu, power_w, latency_ns, clusters_active}` with
  intra-cluster delay `3 ns` and `50 ns` per additional cluster.
- `MoERouter`: entropy thresholds `0.75/0.4` select expert pair
  `[0,1]|[2,3]|[4,5]` and a HIGH/MEDIUM/LOW band; `precision_switch` maps
  entropy to 64/32/16/8-bit; `partition` maps entropy to granularity 64/16/4.

All three are analytic models (constants for power/latency), not measurements.

---

## 6. Registry and coordination

`PapercraneRegistry` keeps three indices: `_cranes` (id → `CraneEntry`),
`_groups` (group → id list) and `_dispatch_count`.

```
register(id, group="default", capabilities=[INFER], pcu_count=1, tags={}) → False if exists
unregister(id)                       → removes entry + group membership + counter
discover(capability, group, status, min_free_pcu)
                                     → filtered, sorted ascending by load
dispatch(capability, group)          → prefer status == "idle"; else any match
                                       best.load += 0.1; status = "busy"; count += 1
release(id)                          → load -= 0.1 (floor 0); status = "idle"
heartbeat(id)                        → last_heartbeat = now
cleanup_dead()                       → unregister every entry older than heartbeat_timeout
stats()                              → total/idle/busy/groups/total_dispatches
```

Design notes:

- **Load is a proxy, not a metric.** It is a +0.1/-0.1 counter clamped at zero,
  used only for ordering candidates; it is unrelated to `pcu_count`.
- **Dispatch is sticky.** A dispatched crane is marked `busy` until `release()`;
  selectors can still pick it on the fallback path (status filter is only
  preferred, not enforced), which is deliberate best-effort behaviour.
- **Discovery is O(n)** over all entries; the registry is expected to hold
  hundreds, not millions, of cranes.
- **Heartbeat cleanup is caller-driven** (`cleanup_dead()`); there is no timer
  thread.

`ThousandCraneCoordinator` is the scale-out sibling: crane ids `0..1023` map to
a 32×32 mesh (`x = id >> 5`, `y = id & 31`), with entanglement groups,
SYNC/SHARE/MIGRATE/HEARTBEAT/FAILOVER opcodes (`CoopOpcode`), mesh-distance
helpers, `auto_balance(threshold)`, `failover(crane_id)` and
`get_mesh_status()`. `MetaCrane` consumes it for liveness (`n_alive`,
`n_failed`).

---

## 7. Meta-crane: emergent collectives

`MetaCrane` treats a set of sub-cranes as coupled oscillators and switches its
inference strategy on the collective's **order parameter**:

```
r·e^{iψ} = (1/N) Σ_j e^{i θ_j}          # Kuramoto order parameter
r        = |mean(exp(i θ))|  ∈ [0, 1]
coupling_i = (K/N) Σ_j sin(θ_j − θ_i)

_detect_emergence() over the last W samples (phase_window, default 50):
    r_mean < 0.3                       → ISLAND
    0.3 ≤ r_mean ≤ 0.8 and (|slope| > 0.01 or r_std > 0.1) → EMERGENCE
    0.3 ≤ r_mean ≤ 0.8 otherwise        → TRANSITION
    r_mean > 0.8                       → CONVERGENCE
```

| Phase | Inference strategy |
|---|---|
| `ISLAND` | independent sub-crane votes (`island_vote`) |
| `EMERGENCE` | collective mixture (`emergence_collective`) |
| `CONVERGENCE` | consensus-weighted fusion (`convergence_weighted`) |
| `TRANSITION` | falls back to island voting |

Phase changes fire `on_emergence`, `on_convergence` and `on_split` callbacks
(`(meta, old_phase, new_phase)`), and `CONVERGENCE` (re)builds the
`consensus` `EmergentProperty` by summing unit-normalised `_last_psi` vectors,
with `confidence = r` and the contributor list. `train()` aggregates sub-crane
outputs into a cohesion statistic; `fold()`/`unfold()` fan out to every child.

Two implementation details worth knowing before extending it:

- Phase evolution is written to `_phase_cache`, while `_collect_phases()`
  prefers a sub-crane's explicit `_phase` attribute. With explicit phases set
  (as the factory and tests do), the numeric Kuramoto step does not move the
  observable phases; it is the RTL side / caller that advances them. The order
  parameter is still recomputed every tick from whatever phases exist.
- `_parse_crane_id` accepts `"crane-7"`/`"7"` and returns `None` otherwise;
  unregistered cranes are assumed alive, which biases `n_alive` upward.

Failure tolerance is behavioural: sub-cranes that raise inside `infer` are
skipped (`_call_base_infer` returns `None`), and a collective with no live
contributors still returns a dict with `method` set rather than raising.

---

## 8. Unified subsystem (summary)

`papercrane/unified/` is a self-contained management layer (117 top-level
modules, plus 5 test modules), imported only through `papercrane.unified` (it is
not imported by `papercrane/__init__`).

```
Manager(root)
├── repos/    Repo   — .pc/index.json, log.json, content-addressed objects/<sha>/
├── images/   ImageRegistry (IMAGE) — OS-image manifests
├── queues/   cross-process JSONL queues (+ MP tests)
├── mirror/   three-way merge (merge_text / merge_trees)
├── sec/      SecKernel — accounts, policy, audit, HMAC tokens, TOTP
└── sched/, demo_store/  seeded demonstration state
```

It also carries the post-quantum layer: `mldsa.py`, `mldsakat.py`, `mlkem.py`,
`acvpkat.py` verifying byte-exact NIST ACVP vectors from
`vectors/acvp/*.json` (ML-KEM FIPS 203 keyGen/encapDecap, ML-DSA FIPS 204
keyGen/sigGen/sigVer). The vector files total ~4.9 MB and are the largest
objects in the export.

The subsystem is architecturally separate: its tests live under
`unified/tests/`, and 8 of its 28 tests require a compiled native kernel
(`pc_kernel`) that is not built here.

## 9. Simulation layer (summary)

`papercrane/sim/` mirrors the scheduling model in RTL:

| Artefact | Role |
|---|---|
| `weave_top.v`, `rtl_modules.v` | top-level integration and module bundle |
| `rtl/pcu_mesh/{pcu_tile,pcu_dispatcher,pcu_collector,pcu_mesh_top}.v` | 2-D PCU mesh matching the 32×32 crane mesh |
| `noc_v2_router.v`, `noc_v3_router.v`, `phase_gate_unit.v` | interconnect and phase gating (the hardware analogue of lifecycle admission) |
| `emram_v2_ctrl.v`, `moe_router_v2.v`, `three_layer_cog_router.v` | memory controller, expert routing, cognitive routing |
| `testbench_*.v` (14) | unit and stress benches |
| `constraints/*.xdc|*.sdc` (15) | pin/timing constraints for `arty_a7`, `basys3`, `nexys_a7` |
| `Makefile`, `run_*.sh/.bat`, `vivado_*.tcl`, `yosys_synth.ys` | simulation/synthesis flows |
| `gen_rtl.py`, `verify_pcu_mesh_vcd.py`, `run_simulation.py` | generation and VCD checking |

No Python module imports this directory; it is documentation-by-implementation
of the same policy constants (3 ns intra-cluster latency, 50 ns inter-cluster,
PCU counts).

---

## 10. Extension points

| Extension | How | Constraints |
|---|---|---|
| New artifact variant | add a `CraneVariant` member + branch in `Papercrane._build_layers` + `VariantFactory.create` | must keep `predict`/`train_step` signatures |
| New fold strategy | add `FoldStrategy` member; implement in `Papercrane.fold` | `unfold()` must remain able to clear the flag |
| Lifecycle side effects | `manager.on(state, callback)` | exceptions are swallowed; keep callbacks fast and non-throwing |
| Custom scheduling policy | subclass or wrap `PapercranePoolScheduler`; override `allocate`/`release` | preserve `utilization()` accounting |
| Custom fitness | pass any `Callable[[Papercrane], float]` to `Evolver.step` | seed `numpy.random` for reproducibility |
| New registry selector | call `discover()` with your own filters, or subclass and add indices | `dispatch()` mutates `load`/`status` as a side effect |
| New meta phase strategy | add callback via `on_emergence`/`on_convergence`, or subclass `_infer_*` methods | phase thresholds are class attributes (`R_ISLAND`, `R_CONVERGENCE`) and can be overridden |
| New persistence format | add functions beside `save_npz`/`load_npz` | `.pcr` reader is known-broken; do not build on it |
| Optional dependency | guard with `try/except ImportError` as `intelligence/__init__.py` does | degrade to `None`, never fail package import |
| New subsystem test | place under `papercrane/tests/` (auto-discovered via `testpaths`) | keep it dependency-free; CI installs only numpy + pytest |

### Determinism and concurrency

- No module in the control plane spawns threads or processes. `Evolver`,
  `WaveEmbedding` random init and `InferencePolicy('sample')` use the global
  NumPy RNG.
- `LifecycleManager`, pools and registry are **not thread-safe**; the implicit
  contract is one owner per instance. The `unified` subsystem is the exception —
  it has explicit multi-process tests and file locking.
- Timing inside `Profiler` and latency constants in the schedulers are
  wall-clock/analytic, not hardware measurements.

## 11. Reading order for a new maintainer

1. `papercrane/config.py` — all enums and the config surface.
2. `papercrane/lifecycle.py` — 137 lines, the whole state machine.
3. `papercrane/papercrane.py` — the artifact and its operations.
4. `papercrane/morph.py` + `papercrane/evolve.py` — structural and parametric change.
5. `papercrane/scheduler.py` + `papercrane/memory_pool.py` — resource accounting.
6. `papercrane/registry.py` — discovery and dispatch.
7. `papercrane/meta_crane.py` — the collective layer (largest Python module, ~1.2k lines).
8. `docs/REVIEW.md` — known defects before you rely on any of the above.
