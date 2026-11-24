# Layout — Papercrane Artifact Lifecycle

Annotated map of the export. Counts were taken from the checkout during this
review (316 provenance-tracked files, 7,951,356 bytes, 204 Python files).

---

## 1. Top level

```
papercrane/
├── README.md                 project overview, lifecycle diagram, API map
├── PROVENANCE.json           316 records: path, source_path, size, sha256 hashes
├── LICENSE                   MIT
├── Makefile                  verify | test | check | clean
├── pyproject.toml            packaging metadata + pytest rootdir/testpaths
├── verify.py                 self-check (provenance, py_compile, README links)
├── .gitattributes
├── .gitignore
├── .github/workflows/ci.yml  CI: verify + unit tests (3.11, 3.13)
├── docs/
│   ├── ARCHITECTURE.md       state machine, data model, schedulers, extensions
│   ├── REVIEW.md             findings F-01…F-16 with reproduction evidence
│   └── LAYOUT.md             this file
└── papercrane/               the package (see §2)
```

`verify.py` is deliberately dependency-free (stdlib only) so it can run as the
first CI step on a bare interpreter.

## 2. Package root — `papercrane/`

### 2.1 Core artifact and lifecycle (read these first)

```
papercrane/
├── __init__.py                 aggregation point; 102 names in __all__
├── config.py                   PapercraneConfig + CraneVariant/FoldStrategy/AgentCapability
├── papercrane.py               Papercrane (model + agent), AgentMemory, InferencePolicy
├── lifecycle.py                LifecycleState, VALID_TRANSITIONS, LifecycleManager
├── variants.py                 VariantFactory (create / create_fleet / create_edge_variants)
├── wave_embedding.py           WaveEmbedding (hash/random/trainable/pretrained)
├── layers.py                   WATT, MoE, SSMCell, ManifoldResidual, AttnResidual
├── wave_gru.py                 WaveGRU cell + QSL spectrum helpers
├── wave_optimizer.py           WaveAdam, SphereAdam, OrthoAdam, FreqAdam, HybridAdam
├── adamw.py                    AdamW
├── loss.py                     CompositeLoss, ContrastiveLoss, compute_ppl
```

### 2.2 Morph, evolution, serialization

```
├── morph.py                    MorphEngine: fold/unfold/split/merge/mirror/hatch
├── evolve.py                   Evolver: mutate/crossover/select/step
├── distill.py                  Distiller: embedding + soft-label distillation
├── ensemble.py                 Ensemble: weighted fusion, loss-driven weights
├── serialize.py                save/load (.pcr), save_npz/load_npz, checkpoint
```

### 2.3 Scheduling, pools, placement

```
├── scheduler.py                PapercranePoolScheduler, PoolTask, PoolAllocation, ScheduleStrategy
├── memory_pool.py              MemoryPool (first-fit byte allocator)
├── pcu_bind.py                 PCUBinder, PCUAffinity
├── topology.py                 TopologyManager (clusters, latency/power model)
├── moe_router.py               MoERouter, ExpertSpec (entropy → experts/precision)
├── profile.py                  Profiler, CraneProfile
├── deploy.py                   EdgeDeployer, EdgeProfile (admission + auto-fold)
```

### 2.4 Registry, coordination, collective layer

```
├── registry.py                 PapercraneRegistry, CraneEntry
├── orchestrator.py             CraneOrchestrator (pipeline/parallel/vote/cascade)
├── orchestrator_v2.py          second-generation orchestrator variant
├── thousand_crane.py           ThousandCraneCoordinator (32×32 mesh, 1024 cranes)
├── meta_crane.py               MetaCrane, MetaPhase, EmergentProperty, AdaptiveCouplingK
│                               + NetworkPartitionSimulator (test helper)
├── tools.py                    AgentTool, ToolRegistry, DefaultAgentTools
```

`meta_crane.py` is the largest Python module (~1.2k lines, 49 KB); read it last.

### 2.5 Adjacent / optional modules

```
├── qis_compiler.py             PapercraneQisCompiler, Qis2Builder, QisRuntimeClient
├── moe_cognitive_router.py     cognitive-domain MoE routing
├── three_layer_cognitive_router.py  three-layer (reactive/deliberative/meta) router
├── physics_domain_moe.py       physics-aware expert domain
├── sync_domain_moe.py          Kuramoto-style domain synchronisation
├── elnn_watt_bridge.py         ELNN ↔ WATT bridge
├── watt_elnn_quantum_bridge.py WATT/ELNN ↔ quantum bridge (needs wave_domain)
├── tda_quantum_bridge.py       TDA feature ↔ quantum bridge
├── string_modes.py             64-mode string/spectrum utilities
├── wide_area_lily.py           WideAreaWaveGRU
├── unified_gru.py              standalone GRU reference implementation
├── pcu_estimate.py             PCU/cost estimation helpers (has __main__)
└── cpbl_scheduler.py           CPBLScheduler (needs torch + wave_domain)
```

### 2.6 Package-root integration tests (not collectable here)

```
├── test_e2e_benchmark.py            needs wave_domain / monorepo harness
├── test_pdk_integration.py          needs pdk + quantum packages
├── test_phase3_phase4_integration.py
├── test_quantum_v2_integration.py
├── test_rtl_gen.py                  needs wave_domain.hdl.verilog_gen
└── test_watt_elnn.py                needs wave_domain.core.wave_tensor
```

These are **monorepo** integration suites that happen to live beside the
package. They are excluded from `testpaths` and from CI; do not add them to the
default run.

## 3. Unit tests — `papercrane/tests/`

```
papercrane/tests/
└── test_meta_crane.py    431 lines, 29 tests in 10 classes:
    ├── TestMetaCraneConstruction   (5)  empty/over-cap/duplicate ids
    ├── TestOrderParameter          (3)  r ∈ [0,1], history growth, convergence
    ├── TestPhaseTransitions        (4)  ISLAND→CONVERGENCE, callbacks, stats
    ├── TestEmergentProperties      (3)  emergence counter, consensus property
    ├── TestFailureTolerance        (3)  partial/all failures degrade gracefully
    ├── TestLifecycle               (2)  hatch→READY, summary format
    ├── TestInterfaceCompat         (2)  predict compatibility, fold/unfold
    ├── TestFactory                 (2)  make_meta_crane wiring, phase injection
    ├── TestDataStructures          (3)  enums, age_s(), state defaults
    └── TestPerformance             (2)  <50 ms/tick, <100 ms/infer
```

No `__init__.py`; pytest rootdir discovery handles it. This is the only suite CI
runs today.

## 4. Intelligence layer — `papercrane/intelligence/` (15 modules)

```
intelligence/
├── __init__.py                 guarded re-exports (degrades to None on ImportError)
├── memory.py                   HierarchicalMemory, EbbinghausDecay
├── cot.py                      ChainOfThought (thought graph)
├── reflexion.py                ReflexionEngine (loss monitoring, self-correction)
├── policy.py                   AdaptivePolicy (strategy selection)
├── swarm.py                    SwarmIntelligence, SwarmAgent, CommMode
├── hw_bridge.py                CricketBridge + QIS opcode enums (InstFamily…)
├── agent.py                    SmartPapercrane (final composite agent)
├── multimodal_agent.py         MultimodalAgent, ModalData, ModalityType
├── flock_manager.py            FlockManager, FormationType
├── migration_controller.py     MigrationController, MigrationState
├── group_memory.py             GroupMemory
├── perf_optimizer.py           FlockPerfOptimizer
├── cross_modal_retrieval.py    CrossModalRetriever
└── task_assignment.py          DynamicTaskAssigner, Task, TaskModality
```

The optional seven are imported through `try/except` and tolerate missing
dependencies; `agent.py` also guards each optional import independently.

## 5. Quantum bridge — `papercrane/quantum_bridge/` (8 modules)

```
quantum_bridge/
├── __init__.py         re-exports the five bridges + config
├── config.py           QuantumBridgeConfig
├── sql_bridge.py       QuantumSQLBridge      (needs quantum_comm)
├── tx_bridge.py        TxBridge              (concurrent transactions)
├── vc_bridge.py        QuantumVCBridge       (virtual channels / checkpoints)
├── container_bridge.py ContainerBridge
├── protocol_bridge.py  ProtocolBridge
└── test_quantum_bridge.py   suite for the bridges (not collectable here)
```

Everything here imports `quantum_comm`; the subpackage is therefore present but
not importable from this export. `papercrane/__init__.py` does **not** import it,
so the core package remains independent.

## 6. Unified management — `papercrane/unified/` (122 Python modules, 168 files)

```
unified/
├── __init__.py         Manager + Repo/FS/ImageRegistry/Mirror/QuantumChannel/SecKernel
├── cli.py, ci.py, tui.py, selftest.py, selftest_extra.py, run_evidence.py
├── repo.py, fs.py, images.py, mirror.py, merge3.py, conflicts.py, submodule.py
├── agentsched.py, adaproc.py (agent scheduling / adaptive processing)
├── sec.py, keys.py, kms.py, guard.py, guardpipeline.py, policy_sandbox.py, govern.py, ha.py
├── pool.py, tierstore.py, vector.py, vecbuild.py, veckernels.py, vecnative.py, vecperf.py
├── multicast.py, pipeline.py (cross-process queues / dataflow)
├── mldsa.py, mldsakat.py, mlkem.py, acvpkat.py, pqlink.py, pqverify.py, qkd_core.py
├── quantum.py, qc.py, polar.py, kuramoto_cont.py, neuro.py, neuro_ops.py, neurallink.py
├── deploy.py, drill.py, netdrill.py, flakewatch.py, habits.py, ns.py, node.py, remote.py
├── redis_*.py, resp2_client.py, native_service.py, opsagent.py, relations.py, …
├── demo_store/         seeded repos/images/queues/sec state (40 files, 29.7 KB)
├── vectors/acvp/       5 NIST ACVP JSON files, 4.9 MB (ML-KEM FIPS 203, ML-DSA FIPS 204)
└── tests/
    ├── test_unified.py        repo/fs/images/mirror/queue/merge3/sec/cli/ns
    ├── test_agentmem.py       vector memory: write amplification, compaction, rollback
    ├── test_agentmem_mp.py    multi-process durability and locking
    └── mp_worker.py           helper process for the MP tests
```

Largest data payloads in the repo:

| Path | Size |
|---|---:|
| `unified/vectors/acvp/ML-KEM-encapDecap-FIPS203-tr1.internalProjection.json` | 1.77 MB |
| `unified/vectors/acvp/ML-DSA-sigGen-FIPS204.json` | 1.17 MB |
| `unified/vectors/acvp/ML-DSA-keyGen-FIPS204.json` | 0.88 MB |
| `unified/vectors/acvp/ML-DSA-sigVer-FIPS204.json` | 0.61 MB |
| `unified/vectors/acvp/ML-KEM-keyGen-FIPS203.internalProjection.json` | 0.56 MB |

## 7. RTL / simulation — `papercrane/sim/` (75 files)

```
sim/
├── weave_top.v                     top-level FPGA integration
├── rtl_modules.v                   bundled module set
├── rtl/pcu_mesh/                   pcu_tile.v, pcu_dispatcher.v, pcu_collector.v,
│                                   pcu_mesh_top.v, MANIFEST.txt
├── noc_v2_router.v, noc_v3_router.v
├── phase_gate_unit.v               phase gating (hardware analogue of lifecycle)
├── emram_v2_ctrl.v (+ _synth variant)
├── moe_router_v2.v
├── three_layer_cog_router.v
├── testbench_*.v (14)              unit + stress benches per block
├── constraints/                    15 .xdc/.sdc: weave_top, three_layer, emram_v2,
│                                   moe_v2, noc_v2, phase_gate, pins_{arty_a7,
│                                   basys3,nexys_a7}
├── Makefile                        sim | synth | vivado | program | clean
├── run_sim*.sh/.bat, run_regression.sh, run_yosys*.sh
├── vivado_*.tcl (4)                project creation, synth/impl, programming
├── yosys_synth.ys
├── gen_rtl.py, gen_pcu_mesh_rtl.py RTL generators
├── run_simulation.py, qis_sim_cycle.py, test_pcu_mesh_cycle.py,
│   verify_pcu_mesh_vcd.py, cross_validate.py
├── drc_report.txt, FPGA_RESOURCE_REPORT.txt, F5_XILINX_RESOURCE.md
└── XILINX_REQUIREMENTS.md, XILINX_SETUP.md
```

`sim/Makefile` is separate from the repository-root `Makefile`; it drives
Icarus/Vivado/Yosys, none of which are available in this dependency-light
checkout.

## 8. File-count summary

| Area | Python | Other | Bytes |
|---|---:|---:|---:|
| `papercrane/` root modules | 49 | — | 409,711 |
| `papercrane/intelligence/` | 15 | — | 116,871 |
| `papercrane/quantum_bridge/` | 8 | — | 47,143 |
| `papercrane/tests/` | 1 | — | 18,400 |
| `papercrane/unified/` | 122 | 46 | 6,668,269 |
| `papercrane/sim/` | 8 | 67 | 690,962 |
| **total (provenance)** | **203** | **113** | **7,951,356** |
| `docs/` (not in provenance) | — | 3 | 59,083 |
| root + CI (not in provenance) | 1 (`verify.py`) | 8 | ~108 KB |

## 9. Where to add things

| Task | Location | Notes |
|---|---|---|
| New lifecycle behaviour | `papercrane/lifecycle.py` | extend `VALID_TRANSITIONS`; add a guarded verb; keep `transition()` fail-closed |
| New artifact variant | `config.py` enum + `papercrane.py::_build_layers` + `variants.py` | keep `predict`/`train_step` signatures |
| New fold strategy | `config.py::FoldStrategy` + `papercrane.py::fold` | update `unfold()` semantics and `quantized` flag honestly (see REVIEW F-14) |
| New morph operation | `morph.py` | log via `_log(op, src, dst)`; return a new `Papercrane` or mutate explicitly |
| New scheduling policy | `scheduler.py` | honour `strategy` or split into subclasses; keep `utilization()` invariant |
| New discovery index | `registry.py` | O(n) scans are acceptable at fleet scale; keep `_groups` consistent (REVIEW F-07) |
| New persistence format | `serialize.py` | mirror the `.npz` pair; do not extend the broken `.pcr` reader |
| New agent capability | `intelligence/` module + guarded export in its `__init__.py` | never let an optional import break `import papercrane` |
| New conformance test | `unified/tests/` | `acvpkat.run_all()` makes the vectors executable |
| New unit test | `papercrane/tests/test_<area>.py` | dependency-free; auto-discovered by `testpaths` |
| New RTL block | `sim/` + testbench + constraint + `rtl_modules.v` | add to `sim/Makefile` targets |
| New docs | `docs/*.md` | link from README; note `verify.py` only checks README links |

## 10. Import graph (control plane)

```
config
  └─ wave_embedding, layers, loss, adamw, wave_gru, wave_optimizer
       └─ papercrane.Papercrane
            ├─ variants ─┬─ morph
            │            └─ evolve
            ├─ registry ─┬─ orchestrator
            │            └─ thousand_crane ── meta_crane ── lifecycle
            ├─ scheduler, memory_pool, topology, pcu_bind, moe_router
            ├─ quantize, deploy, distill, ensemble, profile, tools
            └─ serialize
```

No cycles; `lifecycle` has no imports from the package, `registry` depends only
on `config`, and `scheduler`/`memory_pool` depend on nothing from the package.
That is what makes the control plane testable in isolation.
