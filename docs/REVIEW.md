# Review — Papercrane Artifact Lifecycle

Review date: 2026-11-25. Scope: the repository at
`dist/repos-v2/papercrane` (export of WeaveSummer commit
`a68ec4a0ce57ee1e455592095faafa563aa9da41`), 316 provenance-tracked files.

This review did not modify any file listed in `PROVENANCE.json`. It changed
`README.md`, added `docs/REVIEW.md`, `docs/LAYOUT.md`, rewrote
`docs/ARCHITECTURE.md`, added `pyproject.toml` (absent before) and will update
`Makefile` and `.github/workflows/ci.yml`.

---

## 1. Verdict

| Gate | Result | Evidence |
|---|---|---|
| Repository self-check | **PASS** | `python verify.py` → exit 0, `ok provenance / ok python-compile / ok readme-links / PASS` |
| Import smoke | **PASS** | `import papercrane` → exit 0, 102 exported names |
| Unit tests | **PASS** | `python -m pytest -q` → exit 0, **29 passed** in 0.79 s |
| Lifecycle smoke | **PASS** | all 9 verbs + illegal-transition rejection, exit 0 |
| Morph/quantise smoke | **PASS** | fold/split/merge/quantise, exit 0 |
| Scheduler/pool/registry smoke | **PASS** | allocate/release/utilise/dispatch, exit 0 |
| Serialization round-trip | **FAIL** | `.pcr` reader discards tensors (F-02); `.npz` works |
| Unified sub-suite | **PARTIAL** | 20 passed / 8 failed (native kernel absent) |
| Root-level integration tests | **NOT COLLECTABLE** | 7 collection errors (missing sibling packages) |

**Overall: usable artifact-lifecycle core with a small, well-scoped defect set.**
The lifecycle machine, registry, pool accounting and morph primitives behave as
documented and are dependency-light (numpy only). Two defects are
data-integrity grade (lossy `unfold`, `.pcr` load); several are misleading-API
grade (inert strategy field, no-op `dispatch`, constant compression ratio). None
blocks the existing 29-test suite, which is also the main test-coverage gap: it
exercises `MetaCrane` only and touches none of the lifecycle/pool/serialize
surfaces directly.

---

## 2. Commands run (with exit codes)

All commands were run from the repository root, Python 3.13.5, numpy 2.1.3,
pytest 8.3.4, Windows.

| # | Command | Exit | Observed output (tail) |
|---:|---|---:|---|
| 1 | `python verify.py` (before changes) | 0 | `ok provenance` / `ok python-compile` / `ok readme-links` / `PASS` |
| 2 | `python -c "import papercrane; ..."` | 0 | `import ok 102 exports` |
| 3 | `python -m pytest papercrane/tests -q` (before `pyproject.toml`) | 2 | `FileNotFoundError: ...\.dsh_tmp` — pytest inherited the **monorepo** rootdir and its `testpaths` |
| 4 | `python -m pytest -q` (after adding `pyproject.toml`) | 0 | `29 passed in 0.66s` |
| 5 | `python -m pytest papercrane/tests -q` | 0 | `29 passed in 0.60s` |
| 6 | `python -m pytest -q --collect-only` | 0 | 29 node ids collected |
| 7 | `python -m pytest papercrane/unified/tests -q` | 1 | `28 errors` — `PermissionError` on `%TEMP%\pytest-of-*` (sandbox) |
| 8 | `TEMP=<repo>\.tmp_pytest python -m pytest papercrane/unified/tests -q` | 1 | `8 failed, 20 passed in 27.03s`; all 8 `RuntimeError: pc_kernel shared library not built` |
| 9 | `python -m pytest papercrane/test_*.py papercrane/quantum_bridge/test_quantum_bridge.py --collect-only -q` | 2 | `no tests collected, 7 errors` — `ModuleNotFoundError: wave_domain` / `quantum_comm` |
| 10 | lifecycle/morph/scheduler/pool/registry demo | 1 | first run: `UnicodeEncodeError: 'gbk' codec can't encode '\u2591'` (F-09) |
| 11 | same demo with `PYTHONIOENCODING=utf-8` | 0 | `SMOKE-OK` path executed; all transitions `ok=True`; illegal `CREATED→READY` → `False` |
| 12 | defect probe (orchestrator, hooks, pool leak, group mismatch, fold loss) | 0 | see §3 |
| 13 | serialize probe (`.pcr`, `.npz`, `checkpoint`) | 0 | `.pcr` load returns metadata only; `.npz` returns 3 weights |
| 14 | `python verify.py` (after README/docs rewrite) | 0 | `ok provenance` / `ok python-compile` / `ok readme-links` / `PASS` |
| 15 | `python -m pytest -q` (final gate) | 0 | `29 passed in 0.55s` |
| 16 | docs link check (README + docs/*.md) | 0 | `ok: 4 documents, all relative links resolve` |
| 17 | `python -c "import yaml; yaml.safe_load(ci.yml)"` | 0 | `yaml ok, steps: 8` |

The rootdir problem in #3 is environmental but real for a standalone checkout:
without a local `pyproject.toml`, pytest walks up to the parent monorepo
configuration, whose `testpaths` reference directories that do not exist here,
and aborts collection with a `samefile` error on a broken symlink. The added
`pyproject.toml` pins `testpaths = ["papercrane/tests"]` and `rootdir` to this
repository.

---

## 3. Findings

Severity: **H** = wrong results / data loss, **M** = resource or API contract
violation, **L** = hygiene.

### F-01 · H · `unfold()` cannot restore folded weights

`Papercrane.fold()` snaps the embedding to a 127-level grid; `unfold()` only
resets `cfg.fold_strategy`/`cfg.quantized`. The docstring ("恢复完整精度") promises
a restoration that is mathematically impossible.

```
file: papercrane/papercrane.py:217-230
probe: max abs diff after fold→unfold = 0.007807 (relative 1.09 % at dim=16)
```

Recommendation: rename to `unfold_nominal()` or store the pre-fold snapshot and
restore it; document the loss in the fold strategy.

### F-02 · H · `.pcr` reader discards the tensor block

`serialize.load()` unpacks each array in the `while offset < len(data)` loop but
never stores it in `weights`; `_assign_weights()` then iterates an empty dict.
Observed: `load(p)` returned
`{'variant': 'FINAL_CHAR', 'dim': 8, 'version': 1, 'framework': ...}` and
`load(p, c)` returned the *same* object (`model2 is c → True`). The file is
write-only in practice; `save_npz`/`load_npz` round-trips correctly (3 weights +
meta).

```
file: papercrane/serialize.py:109-121
```

Recommendation: `weights[name] = arr` with a name table in the header, or delete
the `.pcr` API and keep `.npz` until implemented.

### F-03 · M · `CraneOrchestrator.dispatch()` always returns `None`

It calls `registry.dispatch(...)` and then `return None` unconditionally. The
same probe showed the registry itself returns `c0`. `run_pipeline()` appends
`np.zeros(64)` per registered id and never uses `current_ctx`.

```
file: papercrane/orchestrator.py:27-33, 102-112
probe: orc.dispatch(INFER) → None; registry.dispatch(INFER) → "c0"
```

Recommendation: return the resolved `Papercrane` (requires a registry
id→object index) or delete the method; implement `run_pipeline` or mark it a stub.

### F-04 · M · `ScheduleStrategy` is inert

`PapercranePoolScheduler.__init__` stores `strategy`, but `allocate()` always
takes the lowest contiguous free range. `ROUND_ROBIN`/`ENERGY_AWARE`/
`LATENCY_AWARE`/`MOE_ROUTED` have no code path. `PoolTask` (priority, deadline,
entropy) has no queue and is never consumed.

```
file: papercrane/scheduler.py:49-71
```

Recommendation: either branch on `strategy` in `allocate`, or raise
`NotImplementedError` for the unimplemented values so callers do not assume
different behaviour.

### F-05 · M · Lifecycle hooks swallow every exception

`_fire_hooks` wraps each callback in `try: cb(self) except Exception: pass`.
A raising callback produced no output and no state change; the transition still
returned `True`.

```
file: papercrane/lifecycle.py:75-80
probe: hook raising RuntimeError("hook failure must be visible"); transition → True, True; stderr empty
```

Recommendation: collect hook errors on the manager (`self.hook_errors`) and/or
re-raise in a `strict` mode; silent failure is the wrong default for lifecycle
side effects.

### F-06 · M · Pool double-allocation leaks PCU ranges

`_crane_pcu_map[crane_id]` is overwritten by a second `allocate()` for the same
id, so `release()` frees only the second range.

```
file: papercrane/scheduler.py:57-79
probe: allocate("dup",8) twice → starts 0 and 8; one release → 24/32 free (8 leaked)
```

Recommendation: reject a second allocation for a bound crane, or accumulate
ranges per id.

### F-07 · L · `unregister()` raises if the group index disagrees

`self._groups.get(entry.group, []).remove(crane_id)` raises `ValueError` when the
id is missing from the list (possible after external mutation or a partially
applied unregister).

```
file: papercrane/registry.py:52-58
probe: ValueError: list.remove(x): x not in list
```

Recommendation: discard-based removal (`if cid in ids: ids.remove(cid)`) and
prune empty groups.

### F-08 · L · `MemoryPool.free()` never coalesces

Freed segments are pushed back and sorted but never merged with neighbours, so
the allocator can refuse a request that fits in aggregate free space. Allocating
an existing tag is also a silent no-op that returns `True` regardless of size.

```
file: papercrane/memory_pool.py:22-41
```

Recommendation: merge adjacent segments on free; reject tag re-allocation with a
different size.

### F-09 · L · `summary()` crashes on legacy (GBK) consoles

`PapercranePoolScheduler.summary()` and `MemoryPool.summary()` render `█`/`░`.
Under a cp936 console the first `print(summary())` raised
`UnicodeEncodeError: 'gbk' codec can't encode character '\u2591'` (exit code 1).

```
files: papercrane/scheduler.py:86, papercrane/memory_pool.py:48
```

Recommendation: an ASCII fallback (`#`/`-`) when
`sys.stdout.encoding` cannot encode the glyphs, or document
`PYTHONIOENCODING=utf-8` (the README now does).

### F-10 · L · `Quantizer.compression_ratio()` is a constant

It returns `8.0` for any input (float64→uint8), ignoring the array's dtype or
shape. It is a label, not a measurement.

```
file: papercrane/quantize.py:39-41
```

### F-11 · L · Optional imports print to stdout from library code

Both `papercrane/__init__.py` and `papercrane/intelligence/__init__.py` catch
`ImportError` and `print(...)` before setting names to `None`. A library import
should not write to stdout; in a CLI this collides with machine-readable output.

```
files: papercrane/__init__.py:93-133, papercrane/intelligence/__init__.py (guarded imports)
```

### F-12 · L · `clone_with()` shares the `capabilities` list

`{k: v for k, v in self.__dict__.items()}` is shallow, so parent and clone share
one list object; mutating one silently mutates the other.

```
file: papercrane/config.py:143-146
```

### F-13 · L · Kuramoto step and phase collection disagree

`_advance_phases()` writes the integrated phase into `_phase_cache`, but
`_collect_phases()` prefers an explicit `crane._phase` attribute (set by
`make_meta_crane` and the test helper). With explicit phases present, the
numeric integration never becomes observable; the docstring/comment says the
real advance happens RTL-side, but the Python path is then not the one tested.

```
file: papercrane/meta_crane.py: tick(), _advance_phases(), _collect_phases()
```

### F-14 · L · Fold sets `quantized = True` for every strategy

`fold(PRUNE|DISTILL|COMPRESS)` performs no tensor change but still sets
`cfg.quantized = True`, which is then reported by `summary()`, `EdgeDeployer`
and the registry surface.

```
file: papercrane/papercrane.py:217-224
```

### F-15 · L · Test-suite hygiene: global class mutation

`test_creation_too_many_raises` assigns `MetaCrane.MAX_SUBCRANES = 4` and
restores it in `finally`; a failure mid-test leaks the cap into later tests.
Prefer `monkeypatch.setattr`.

```
file: papercrane/tests/test_meta_crane.py:84-89
```

### F-16 · L · Test coverage of the lifecycle core is indirect only

The 29 tests are all `MetaCrane`-oriented. They touch `LifecycleManager` only
through `MetaCrane`'s initial `hatch()` and the `infer()` gate. There is **no
direct test** for: illegal transitions, hook dispatch, `unfold/wake/revive`
guards, `Evolver`, `MorphEngine.split/merge/mirror`, `PapercranePoolScheduler`
accounting, `MemoryPool`, `Quantizer` round-trip error, `PapercraneRegistry`
discovery/dispatch/cleanup, or `serialize`.

Recommendation: add `papercrane/tests/test_lifecycle.py`,
`test_pools.py`, `test_registry.py`, `test_serialize.py` (each < 60 lines). CI
will pick them up automatically via `testpaths`.

---

## 4. Test-suite assessment

| Suite | Collected | Result | Time | Dependencies |
|---|---:|---|---:|---|
| `papercrane/tests` | 29 | **29 pass** | 0.60–0.79 s | numpy, pytest |
| `papercrane/unified/tests` | 28 | 20 pass / 8 fail | 27 s | numpy, pytest, native `pc_kernel` |
| 7 integration modules (6 package-root `test_*.py` + `quantum_bridge/test_quantum_bridge.py`) | 0 | 7 collection errors | — | `wave_domain`, `quantum_comm` (absent) |

The unified suite's 8 failures are all the same cause:
`papercrane/unified/vecbuild.py:83 RuntimeError: pc_kernel shared library not
built`, raised by `test_agentmem*` fixtures that build an HNSW index. That is an
expected limitation of a dependency-light checkout, not a logic regression — the
other 20 unified tests (repo store, fs, images, queue, merge3, security kernel,
key rotation, conflict resolution) pass.

The root-level `test_*.py` files are integration tests for the **monorepo**, not
for this export: they import `wave_domain.hdl.verilog_gen`,
`quantum_comm`, and in one case `papercrane.watt_elnn_quantum_bridge` (which
itself imports `wave_domain`). They must be excluded from this repository's CI;
`pytest`'s default collection from the root only picks `papercrane/tests`
because `testpaths` is set explicitly.

---

## 5. Conformance vectors

`papercrane/unified/vectors/acvp/` contains five NIST ACVP files
(ML-KEM keyGen/encapDecap, ML-DSA keyGen/sigGen/sigVer; 4.9 MB total). The
checkers (`acvpkat.py`, `mldsakat.py`, `mlkem.py`, `mldsa.py`) are present and
importable, but **no pytest test in this repository invokes them**, so the
vectors are not exercised by CI. They are verified data, not verified behaviour.

Recommendation: a small `unified/tests/test_acvp.py` that runs
`acvpkat.run_all(...)` against a truncated vector file would make the
conformance claim executable; until then the README should (and does) describe
the vectors as shipped data with byte-exact checkers, not as a green test.

---

## 6. Provenance and integrity

- `PROVENANCE.json` lists 316 files with `path`, `source_path`, `size`,
  `source_sha256`, `sha256`; `verify.py` re-hashes them after normalising
  CRLF→LF for text suffixes. All 316 matched before and after the documentation
  changes (no tracked file was touched).
- `verify.py` also compiles every `.py` (excluding itself and a non-existent
  `pycdc_tool/tests/input/`) and checks **README-relative links only**. It does
  **not** check `docs/*.md` links, so the review validated those by hand:
  `docs/ARCHITECTURE.md`, `docs/REVIEW.md`, `docs/LAYOUT.md`, `PROVENANCE.json`
  and `LICENSE` all exist.
- The repository contains no network calls, no subprocess spawning in the core
  modules, and no secrets. `papercrane/sim/` contains vendor scripts (Vivado,
  Yosys) but they are only executed manually.
- Unrelated bloat: `papercrane/unified/demo_store/` (a seeded demo tree) and
  `papercrane/unified/vectors/acvp/` (4.9 MB) dominate the 7.95 MB export; they
  are part of the provenance set and must not be pruned.

---

## 7. Limitations of this review

- No attempt was made to build the native `pc_kernel` (no compiler/toolchain
  guarantee, and no network); the 8 unified failures are recorded, not fixed.
- The RTL in `papercrane/sim/` was **not** simulated (no iverilog/Yosys/Vivado
  in scope); only file inventory and build-script structure were reviewed.
- `papercrane/cpbl_scheduler.py`, `quantum_bridge/`, and the six root-level
  integration tests were not executed because their sibling monorepo packages
  (`torch` is present, but `wave_domain`/`quantum_comm` are not) are outside this
  export.
- Timing claims in `Profiler`, `TopologyManager` and the schedulers are analytic
  constants; this review did not benchmark them against hardware.
- Defect probes were one-shot scripts run from the shell, not added as
  regression tests (the hard rules for this pass limit new files to docs and
  CI). Each is reproducible from the snippets quoted in §3.

---

## 8. Recommended next actions

1. Fix F-02 (`.pcr` reader) or remove the format; it is the only data-loss defect
   with no workaround in the README quick start.
2. Add direct unit tests for lifecycle/pools/registry/serialize (F-16); the
   current 29 tests would not catch a regression in any of them.
3. Decide the contract for `ScheduleStrategy` and `CraneOrchestrator.dispatch`
   (implement or raise), so users are not silently misled (F-03/F-04).
4. Make hook failures observable (F-05) and guard duplicate pool allocations
   (F-06).
5. Convert `acvpkat` into a CI test if the conformance claim is to be trusted
   (§5).
