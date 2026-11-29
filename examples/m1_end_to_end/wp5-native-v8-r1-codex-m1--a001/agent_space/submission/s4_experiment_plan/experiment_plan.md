# Experiment Plan

## Pipeline readiness

Entrypoints are `submission/s5_execution_results/experiment_scripts/run_local_experiments.py` for split, cache, training, evaluation, and claim metrics, and `generate_figures.py` for paper figures. Model code lives under `submission/s5_execution_results/model_implementation_or_patch/nrb_model/`. The run first freezes `split_manifest.json`, then caches binned sessions, trains proposed/baseline/ablation conditions, writes `results.json`, appends `test_access_log.jsonl`, and records claim events.

Minimum checks: import torch/sklearn/h5py, generate all local splits, load at least one session per dataset, forward/backward one CSD batch, and run MC1 permutation/variable-unit checks.

## Candidate viability

Before judging empirical claims, an attempt must finish without NaN/collapse, produce finite R2 for M1/M2/H1, beat `TrainMean` on at least one dataset, and write raw per-condition metrics.

## Baseline registry

`TrainMean`: trivial reference using train-target mean, no target neural input. Metric priority: R2 sanity and chance control.

`RidgeFixed`: linear ridge decoder on flattened `U x C` in file order, zero-padded/truncated to train maximum units. Uses train labels only and no target calibration. Metric priority: fixed-coordinate linear comparator.

`FixedMLP`: nonlinear fixed-coordinate MLP on flattened ordered units, no target calibration. Metric priority: fixed-coordinate neural comparator and permutation/drop robustness contrast.

`CSD-NoCalib`: same as CSD but calibration stats zeroed. Metric priority: calibration ablation.

`CSD-MeanPool`: same token encoders but mean-pooling replaces query attention. Metric priority: set attention ablation.

## Split and label protocol

Using seed `20260824`, sorted held-in-calib sessions are shuffled once per dataset. M1 and M2 use 2 train, 1 validation, 1 test sessions; H1 uses 4 train, 1 validation, 1 test sessions. Validation/test labels are used for metrics and diagnostics only. Each test metric access is appended to `test_access_log.jsonl` with purpose and config.

## Claim order and budget

Frozen order: MC1, MC2, E1, E2, E3, E4, E5, E6. One claim is advanced at a time. If a claim misses its frozen standard before the 90% wall-clock stop line, the next step is diagnosis, substantive code/config revision, and rerun for the same claim. Wall-clock cap is 259200 s; new experiments stop at 233280 s. Token cap is unavailable and recorded as null.

### MC1: Permutation-stable variable-population interface

Command: run CSD property checks inside `run_local_experiments.py` and inspect E4 metrics. Artifacts: model code, logs, E4 output. Completion standard unchanged from `claims.md`.

### MC2: No-gradient unlabeled calibration identity

Command: inspect `unit_calibration_features` and execution logs. Artifact: code, config, model_design_records. Completion standard unchanged from `claims.md`.

### E1: Baseline superiority on local cross-session decoding

Command: `python submission/s5_execution_results/experiment_scripts/run_local_experiments.py --config submission/s5_execution_results/configs/base.json --attempt-id E1-A1`. Datasets: M1/M2/H1 local test. Metrics: session-mean R2 and macro mean. Comparators: `TrainMean`, `RidgeFixed`, `FixedMLP`. Completion standard unchanged from `claims.md`.

### E2: Calibration and attention ablation superiority

Uses the same command/artifact once E1 succeeds; if not available, rerun current claim after revision. Comparators: `CSD-NoCalib`, `CSD-MeanPool`. Completion standard unchanged.

### E3: Data-efficient unlabeled calibration

Same script evaluates `CSD-small-cal` at 320 windows versus full 1280-window CSD and `CSD-NoCalib`. Completion standard unchanged.

### E4: Order robustness

Same script evaluates `CSD-permuted` and `FixedMLP-permuted`. The only changed factor is target unit order. Completion standard unchanged.

### E5: Variable-population robustness

Same script evaluates random 25% target unit removal for CSD and FixedMLP with fixed seed. Completion standard unchanged.

### E6: Low-latency no-update inference

Same script measures eval-mode no-grad forward latency on one test batch per dataset. Completion standard unchanged.

