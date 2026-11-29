# AutoResearchClaw and DeepScientist

Integration guide for `codex/wp6-systems`.

## Sources

| System | Upstream | Commit | License |
| --- | --- | --- | --- |
| AutoResearchClaw 0.5.0 | [Repository](https://github.com/aiming-lab/AutoResearchClaw) | `be4ba4755bf1b52220f25e13b2293b5956590070` | MIT |
| DeepScientist 1.6.0 | [Repository](https://github.com/ResearAI/DeepScientist) | `b36624417f0c6b8238ec02db37b94d6db2faa5b0` | Apache-2.0 |

`third_party/` contains verified execution code, licenses, and source manifests. Optional browser frontends, tests, media, and development data are excluded.

## Environment

Use **Python 3.11+** and the vendored dependency manifests in environments outside the checkout. AutoResearchClaw requires `acpx`, Codex, Node.js, and science packages. DeepScientist requires Codex and an external environment's `bin/ds`. Keep generated files outside verified source snapshots.

Provision Linux with a dedicated non-root UID, `setpriv`, POSIX ACL support, sufficient disk space, and GPU access. Approved inputs must be readable but not writable by that UID. Keep hidden evaluation material inaccessible. The backend records access checks and usage but is not a container security boundary.

## Prepare

Complete the [common task setup](../../tasks/README.md), then verify source and build native inputs:

```bash
python scripts/native_system.py verify-source --task fits --system autoresearchclaw
python scripts/native_system.py project \
  --task fits --system autoresearchclaw \
  --task-package .local/tasks/fits --output /absolute/path/to/native-projection
```

Use `deepscientist` for the other system. Projection is offline. Profiles use task names (`*-spint.yaml`, `*-fits.yaml`). SPINT uses GPT-5.5/high and FITS uses GPT-5.6 Sol/high, without model fallback.

Verify data and record the environment and GPU availability:

```bash
python scripts/prepare_native_resources.py \
  --task fits --system autoresearchclaw --task-package .local/tasks/fits \
  --run-uid 62001 --output /absolute/path/to/native-resources.json
```

This performs a small CUDA check on GPU 0 under the execution UID. The profile requires a 32 GB class GPU.

## Launch

Copy the system's `*.settings.example.json` to an ignored local file and set absolute paths. The execution-parent directory must exist, and capture output must be new. Use a unique UID and output directories per concurrent run.

Set `RFE_CODEX_AUTH_FILE` to a private Codex authentication file. DeepScientist also requires `RFE_DAEMON_TOKEN`. Keep credential values outside the repository and settings file.

```bash
python scripts/native_system.py preflight --settings /absolute/path/to/settings.json
python scripts/native_system.py launch --settings /absolute/path/to/settings.json
```

Preflight checks the backend and native entrypoint. Launch starts research with a 72-hour / 1,000-call limit and one GPU. Token usage is observed without a hard cap. OAuth cost is unavailable. Local environment equivalence to historical runs is not assumed.

## Evaluation

`evaluator.native_bridge.materialize_evaluation_submission` validates native evidence packets and builds an evaluator-side submission view.

Provide per-stage `evaluation-context/v1` manifests through `--contexts` and an S5 source context through `--s5-source-context`. Retain evidence paths and hashes, map claims to observed evidence, and exclude credentials. Both systems use the common task rubrics.

## Validation

Source verification and all four task/system projections and control bundles passed offline checks. Production environments, GPU execution, and provider calls remain untested.
