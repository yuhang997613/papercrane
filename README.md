# Papercrane Artifact Lifecycle

Papercrane artifact management: lifecycle state machine, evolver/morph, scheduler, pools, quantisation, registry and conformance vectors.

> One repository, one subproject. Part of a fine-grained portfolio extracted
> from the WeaveSummer monorepo (source commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`).

## What is in here

| Component | Files | Size |
|---|---:|---:|
| `papercrane` | 316 | 7765 KiB |

316 files, 7.6 MiB.

## Quick start

```bash
git clone https://github.com/yuhang997613/papercrane.git
cd papercrane
python verify.py
```

## Verification

`python verify.py` checks every file hash in `PROVENANCE.json`, compiles the
Python sources and resolves README links. CI runs the same check.

## Provenance

Extracted from the WeaveSummer monorepo at commit `a68ec4a0ce57ee1e455592095faafa563aa9da41`. Every file's
source path, source hash and export hash is recorded in `PROVENANCE.json`.

## License

MIT.
