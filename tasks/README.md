# Task packages

SPINT and FITS each cover seven research stages. [catalog.json](catalog.json) lists their packages and scoring assets.

## Package layout

| Path | Purpose |
| --- | --- |
| `agent_visible/` | Brief, upstream inputs, and resource descriptions |
| `runtime/agent_space.yaml` | Visibility, outputs, budgets, mounts, and execution protocol |
| `evaluation/` | Hidden rubrics, oracle, scoring rules, and claim diagnostics |
| `data/raw/` | Acquisition manifests, checksums, and environment records |

Build workspaces with `runtime.build_agent_space`. Research agents must not access the full package or hidden evaluation assets.

## SPINT

The frozen manifest contains 71 NWB files from DANDI 000941, 000953, and 000954, totaling 16.33 GB.

```bash
python scripts/data_assets.py download --task spint --root /absolute/path/to/spint-data
python scripts/data_assets.py verify --task spint --root /absolute/path/to/spint-data
```

Files follow `<dandiset_id>/<asset_path>`. Downloads verify existing files without replacing them. Use the [environment records](NRB-PAPER-SPINT-2025/data/raw/environment/) to reproduce scientific dependencies.

## FITS

The manifest covers seven forecasting datasets (ETTh1, ETTh2, ETTm1, ETTm2, Electricity, Traffic, Weather) and five anomaly datasets (MSL, SMAP, SMD, PSM, SWaT).

```bash
python scripts/data_assets.py list --task fits
python scripts/data_assets.py download --task fits --root /absolute/path/to/fits-raw
python scripts/data_assets.py verify --task fits --root /absolute/path/to/fits-raw
python scripts/prepare_fits_data.py \
  --raw-root /absolute/path/to/fits-raw \
  --snapshot /absolute/path/to/fits-prepared \
  --report /absolute/path/to/fits-preparation.json
```

Some assets require approval or manual download. Follow the [asset manifest](NRB-PAPER-FITS-2024/data/raw/asset_manifest.json) and verify original files at the listed paths. Provider terms apply to both tasks.

## Environment and paths

Install the scientific packages and LaTeX tools specified in each task's `agent_visible/resources/environment.md`. The controller's `[data]` extra provides only NumPy and pandas. Record package versions, CUDA, and model access for each run.

```bash
python scripts/configure_task.py --task fits \
  --data-root /absolute/path/to/fits-prepared \
  --environment-root /absolute/path/to/task-environment \
  --output .local/tasks/fits
```

Use `--task spint` with its downloaded data root for SPINT. Configuration replaces resource placeholders in a validated local copy and refuses to overwrite existing output. Keep these copies under `.local/tasks/`.
