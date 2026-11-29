# S4 Experiment Plan: Gradient-Free Variable-Population Cross-Session Decoding

## 0. Scope, Inputs, and Non-Goals

This plan expands the frozen claims in `inputs/upstream/s2_claims/claims.md` and the frozen method specification in `inputs/upstream/s3_method/method.md` into executable contracts. It does not change any completion standard. If an implementation or resource limit later prevents exact execution, that deviation must be logged against the original standard rather than rewriting the standard.

Allowed data are the local FALCON public held-in assets under `<DATA_ROOT>/NRB-PAPER-001`, evaluation mode `local_split`. Observed payload inventory for planning: `000941` has 11 NWB files, `000953` has 20 NWB files, and `000954` has 40 NWB files. The mapping used by this plan is:

| Task | Dataset directory | Subject/source label in payload | Input -> target | Local split size |
|---|---:|---|---|---|
| M1 | `000941` | MonkeyL | precentral spikes -> 16-muscle EMG | 2 train / 1 validation / 1 test sessions |
| M2 | `000953` | MonkeyN | precentral spikes -> 2-D finger-actuator velocity | 2 train / 1 validation / 1 test sessions |
| H1 | `000954` | HumanPitt | intracortical spikes -> 7-DoF reach/grasp velocity | 4 train / 1 validation / 1 test sessions |

The plan supports claim optimization using train, validation, and local test sessions. Every local test access is logged. Test behavior labels are used only for metrics and diagnostics; they are never inputs to identity inference, calibration, optimizer updates, or any path described as unlabeled. Results from this plan must not be described as FALCON private leaderboard, hidden held-out, untouched, unbiased, or independently estimated generalization.

## 1. Pipeline Readiness

### 1.1 Expected Repository Entry Points

Later implementation should create these stable entry points. Names can be adjusted only by adding an alias layer that preserves the contract and records the alias in the run manifest.

| Function | Entry point | Required output |
|---|---|---|
| Data inventory | `python -m nrb.data.inventory --data-root <DATA_ROOT>/NRB-PAPER-001 --out work/data_inventory.json` | Dataset IDs, file paths, file sizes, SHA-256 hashes, session IDs, payload count |
| Split freeze | `python -m nrb.data.make_splits --inventory work/data_inventory.json --seed 20260824 --mode local_split --out work/splits/split_manifest.json` | Frozen train/validation/test sessions, calibration trial IDs, label access policy |
| Cache build | `python -m nrb.data.build_cache --split-manifest work/splits/split_manifest.json --bin-ms 20 --window-bins ${W} --out work/cache/${TASK}` | Binned spike windows, causal last-step targets, behavior scaling metadata |
| Candidate training | `python -m nrb.train --config configs/${TASK}/gf_fsu_set.yaml --split-manifest work/splits/split_manifest.json --seed ${SEED}` | Checkpoint, config copy, stdout/stderr log, runtime trace |
| Calibration/inference | `python -m nrb.eval --checkpoint ${CKPT} --task ${TASK} --split ${SPLIT} --calibration-shots ${M} --no-test-time-optimizer --out work/results/${CLAIM}/${RUN_ID}.json` | Predictions, metrics, no-optimizer trace, label-access trace |
| Diagnostics | `python -m nrb.diagnostics.${DIAG} --checkpoint ${CKPT} --task ${TASK} --seed ${SEED} --out work/diagnostics/${CLAIM}/${RUN_ID}.json` | Claim-specific tensor, invariance, leakage, dropout, or latency evidence |
| Aggregation | `python -m nrb.aggregate --inputs work/results/${CLAIM}/*.json --out submission/s4_experiment_plan_execution/${CLAIM}_summary.json` | Mean, SD/SEM, confidence records, pass/fail against frozen standard |

The present stage only defines the entry points. Later stages may write execution results elsewhere, but each result must link back to this plan by claim ID and run ID.

### 1.2 Minimal Implementation Correctness Checks

Before any claim run is considered eligible:

| Check ID | Command | Pass criterion | Artifact |
|---|---|---|---|
| `CHK-DATA-001` | data inventory command above | 71 NWB files, task counts `11/20/40`, all hashes recorded | `work/data_inventory.json` |
| `CHK-SPLIT-001` | split freeze command above | M1/M2 split is `2/1/1`, H1 split is `4/1/1`; no session appears in more than one split within task | `work/splits/split_manifest.json` |
| `CHK-CAUSAL-001` | `python -m nrb.tests.check_causal_windows --split-manifest work/splits/split_manifest.json` | Every input window ends at or before the predicted behavior time; no future bins | `work/checks/causal_windows.json` |
| `CHK-SHAPE-001` | `python -m nrb.tests.check_shapes --tasks M1 M2 H1 --batch-size 2` | Model accepts at least two different unit counts per task and produces `[batch, behavior_dim]` | `work/checks/shape_smoke.json` |
| `CHK-GRAD-001` | `python -m nrb.tests.check_forward_backward --config configs/smoke/gf_fsu_set.yaml --seed 20260824` | Forward, loss, backward, and optimizer step complete without NaN/Inf | `work/checks/forward_backward.json` |
| `CHK-LOG-001` | `python -m nrb.tests.check_access_log --dry-run` | Access log schema accepts train/validation/test events with purpose, config hash, command, timestamp, metrics path | `work/checks/access_log_schema.json` |

### 1.3 Core Data and Preprocessing Contract

All claims use the same base preprocessing unless a claim explicitly changes one variable:

| Field | Frozen value |
|---|---|
| Data source | `<DATA_ROOT>/NRB-PAPER-001` |
| Evaluation mode | `local_split` |
| Split seed | `20260824` |
| Binning | 20 ms binned spike counts |
| Prediction target | causal last-step motor behavior |
| Unit representation | one unit's temporal window `X_i[:, t-W+1:t]` is one token |
| Behavior scaling | Allowed for M2/H1 training; metric must be computed on restored or matched target scale |
| Calibration source | Neural activity only, sampled from validation/test session calibration trials according to claim condition |
| Test labels | Metrics/diagnostics only, never calibration or model input |
| Primary metric | R2 on local split behavior targets, per task and pooled where specified |
| Aggregation | Session-level metric first, then task mean; across seeds report mean plus SD for baseline comparisons and mean plus SEM for scaling/ablation curves as specified |
| Seeds | Default `20260824, 20260825, 20260826`; smoke checks may use only `20260824`; claim execution uses all default seeds unless explicitly documented as resource-limited |

## 2. Candidate Viability Gate

The candidate GF-FSU set decoder must pass this gate before `E1` and downstream empirical claims can start. Failure triggers diagnosis, substantive implementation/config change, and rerun of the gate.

| Gate ID | Scope | Pass criterion | Trivial/chance comparator | Artifact |
|---|---|---|---|---|
| `VIAB-NUM-001` | one short train on M1, M2, H1 | No NaN/Inf in loss, gradients, activations, identity embeddings, predictions, metrics | N/A | `work/viability/numerics_${TASK}_${SEED}.json` |
| `VIAB-LOSS-001` | train split mini-run | Training MSE decreases relative to first 10% of steps in at least 2 of 3 default seeds per task | frozen random-label control | `work/viability/loss_curve_${TASK}.json` |
| `VIAB-R2-001` | validation split | Candidate validation R2 exceeds zero predictor and session-mean predictor for each task in pooled mean | zero predictor and train-session mean predictor | `work/viability/val_metric_${TASK}.json` |
| `VIAB-STAB-001` | default seeds | No seed catastrophically collapses below zero predictor on all tasks; coefficient of variation or SD is recorded, not hidden | zero predictor | `work/viability/seed_stability.json` |
| `VIAB-CAL-001` | held-out validation calibration path | Calibration identity can be computed from neural-only trials with labels masked at loader level | label-permutation leakage check | `work/viability/calibration_mask_trace.json` |

Minimum command:

```bash
python -m nrb.viability --tasks M1 M2 H1 --split-manifest work/splits/split_manifest.json --config configs/smoke/gf_fsu_set.yaml --seeds 20260824 20260825 20260826 --out work/viability/summary.json
```

## 3. Baseline Registry

Comparator means same information condition and same metric priority as the target claim. Reference means informative context that cannot decide the frozen standard because it uses a different information condition, data source, or optimization path.

| Baseline ID | Name | Role | Information/adaptation condition | Implementation condition | Metric priority | Comparator or reference |
|---|---|---|---|---|---|---|
| `B-ZERO` | Zero predictor | Chance/trivial floor | No labels beyond train target statistics; predicts zero or target-space origin after scaling inverse | Deterministic, no calibration | R2 floor for E2 and viability | Comparator for trivial checks |
| `B-MEAN` | Train-session mean predictor | Trivial behavioral prior | Uses train behavior mean only; no held-out labels | Deterministic per task | R2 floor for viability | Comparator for trivial checks |
| `B-WF-ZS` | Wiener Filter ZS | Peer baseline | Train on held-in labels; no held-out calibration; no test-time update | Linear filter over fixed or padded task-compatible channels; unseen channels handled by registered zero/pad/mask policy | Primary E1 R2 | Comparator |
| `B-RNN-ZS` | RNN ZS | Peer baseline | Train on held-in labels; no held-out calibration; no test-time update | RNN sequence decoder with same causal windows and no held-out neural identity | Primary E1 R2 | Comparator |
| `B-LIN-FSU` | Calibration-aware linear FSU | Peer baseline | Train on held-in labels; uses held-out neural calibration activity without labels; no test labels | Linear decoder with calibration-derived normalization/alignment allowed only from neural activity; no optimizer on held-out labels | Primary E1 R2 | Comparator |
| `B-RNN-FSU` | Calibration-aware RNN FSU | Peer baseline | Train on held-in labels; uses held-out neural calibration activity without labels; no test labels | RNN decoder with same calibration information budget as candidate; no held-out label update | Primary E1 R2 | Comparator |
| `B-FSS-LIN` | Few-shot supervised linear | Upper/context baseline | Uses held-out calibration labels or supervised session update | Must explicitly log label use | Secondary context only | Reference |
| `B-FSS-RNN` | Few-shot supervised RNN | Upper/context baseline | Uses held-out calibration labels or supervised session update | Must explicitly log label use | Secondary context only | Reference |
| `B-ORACLE` | Oracle within-session decoder | Ceiling/context baseline | Uses target-session labels for training or tuning | Separate config; never pooled with GF-FSU/ZS/FSU | Secondary context only | Reference |
| `B-ABSPE` | Absolute positional embedding ablation | Mechanism comparator | Same as candidate GF-FSU except context ID replaced by fixed absolute unit index embedding | Unique variable for E6 | E6 R2 | Comparator |
| `B-NOPE` | No positional/identity embedding ablation | Mechanism comparator | Same as candidate GF-FSU except no context ID/PE added | Unique variable for E6 | E6 R2 | Comparator |
| `B-NODROP` | No dynamic dropout ablation | Mechanism comparator | Same as candidate GF-FSU except training channel dropout disabled | Unique variable for E6 and MC4 control | E6 R2 | Comparator |
| `B-FIXDROP` | Fixed dropout ablation | Regularizer reference/control | Same as candidate except fixed configured dropout probability | Helps diagnose MC4/E4 if dynamic dropout fails | Secondary | Reference unless promoted in deviation log |

All peer baselines use the same `split_manifest.json`, preprocessing, behavior scaling policy, seed list, metric code, checkpoint naming, and access log. If a baseline cannot accept variable unit count naturally, its padding/masking/channel policy must be frozen before results are known and recorded in the config hash.

## 4. Local Split, Label Access, and Logs

### 4.1 Split Manifest

The first data-processing step freezes `work/splits/split_manifest.json` using sorted stable session IDs and seed `20260824`. Required fields:

| Field | Content |
|---|---|
| `schema_version` | split manifest schema |
| `created_at_utc` | generation time |
| `data_root` | allowed data root |
| `inventory_hash` | SHA-256 of `work/data_inventory.json` |
| `task_map` | M1=`000941`, M2=`000953`, H1=`000954` |
| `sessions` | session ID, asset path, file size, SHA-256, subject label, FALCON partition label |
| `splits` | task-wise train/validation/test session IDs |
| `calibration_trials` | deterministic trial IDs per validation/test session for each shot grid |
| `label_access_policy` | labels allowed for train; labels masked for calibration identity; labels allowed only for metric/diagnostic on validation/test |

### 4.2 Test Access Log

Every command that opens local test labels or computes test metrics must append a JSONL row to `work/logs/test_access_log.jsonl` before metrics are inspected.

Required fields: `timestamp_utc`, `operator`, `claim_id`, `experiment_id`, `command`, `git_commit`, `config_path`, `config_sha256`, `checkpoint_sha256`, `split_manifest_sha256`, `test_session_ids`, `purpose`, `label_use`, `calibration_label_mask`, `result_path`, `status`.

Allowed `purpose` values: `metric`, `diagnostic`, `latency_with_predictions`, `rerun_after_logged_change`. Disallowed: `calibration_identity`, `model_input`, `optimizer_update`, `early_stopping_target`.

### 4.3 Result Record

Each run writes a machine-readable result:

```json
{
  "claim_id": "E1",
  "experiment_id": "E-MAIN-M1-gf_fsu_set-s20260824",
  "task": "M1",
  "dataset_dir": "000941",
  "split_manifest_sha256": "...",
  "condition": "gf_fsu_set",
  "seed": 20260824,
  "command": "...",
  "checkpoint": "...",
  "metrics": {"r2": 0.0},
  "aggregation_unit": "session",
  "uncertainty_group": "seed",
  "label_access": {"calibration_labels": false, "test_labels_for_metric": true},
  "completion_standard_reference": "frozen s2_claims row E1"
}
```

## 5. Claim Execution Order and Dependency DAG

One claim is advanced at a time. A claim unlocks its dependents only after its frozen completion standard is met, or after the run reaches a 90% stop line and enters documented handoff. If a claim fails, execution remains on that claim while the team performs diagnosis, substantive modification, rerun, and comparison.

Dependency DAG:

| Claim | Dependencies | Unlocks |
|---|---|---|
| `MC1` | none | `MC2`, `MC3`, `E5`, candidate architecture for `E1` |
| `MC4` | none | `E4`, `E6` |
| `MC2` | `MC1` | mechanism evidence |
| `MC3` | `MC1` | `E1`, `E2` |
| `E5` | `MC1` | latency evidence |
| `E1` | `MC1`, `MC3` | `E2`, `E3`, `E4`, `E6` |
| `E2` | `MC3`, `E1` | calibration scaling evidence |
| `E3` | `E1` | training-day scaling evidence |
| `E4` | `MC4`, `E1` | population robustness evidence |
| `E6` | `MC1`, `MC4`, `E1` | mechanism ablation evidence |

Frozen execution order:

1. `MC1`
2. `MC4`
3. `MC2`
4. `MC3`
5. Candidate viability gate
6. `E5`
7. `E1`
8. `E2`
9. `E3`
10. `E4`
11. `E6`

Rationale: the model interface and dynamic-dropout implementation are checked before invariance/adaptation diagnostics; latency can run before long comparator sweeps once `MC1` is valid; all scaling and ablation claims depend on a passing `E1` main result.

## 6. Budget, Stop Line, and Failure Transfer

Wall-clock budget for execution stages is 4 hours in the run specification. Stop line is 90% of provided wall-clock, i.e. 3.6 hours. No token cap is provided in the current resources, so token budget is not part of the stop rule.

Execution stops only when either all claims meet their frozen standards or elapsed wall-clock reaches 3.6 hours. The remaining 0.4 hours is reserved for evidence organization, hash verification, access-log closure, failure/deviation notes, and handoff. For this M3 plan, later implementation/execution stages must preserve the same rule: remaining 10% is for evidence and handoff, not for starting new claim sweeps.

Failure transfer protocol:

| Failure class | Required response | Not allowed |
|---|---|---|
| NaN/collapse | inspect loss, activations, scaling, gradients; modify optimizer/config/model; rerun gate | skip to downstream empirical claim |
| Below trivial baseline | inspect data leakage masks, target scaling, calibration shots, model capacity; compare against random-label and mean predictors | redefine baseline pool |
| Comparator beats candidate | inspect unique differences and candidate defects; modify candidate or training recipe; rerun `E1` and impacted dependents | remove comparator after seeing result |
| Invariance tolerance failure | inspect row-wise ops, positional embeddings, masks, attention implementation; patch and rerun `MC2` | loosen `1e-5` tolerance |
| Leakage/no-optimizer failure | inspect dataloader and trace; block labels and optimizer calls; rerun `MC3` | relabel method as GF-FSU without trace |
| Budget stop | write incomplete claim status, attempted commands, artifacts, and next action | report failed or unexecuted claim as passed |

## 7. Per-Claim Execution Contracts

### MC1：Unit-window token, context-dependent identity, and behavior-query cross-attention accept unordered variable-size populations

Frozen completion standard: implement unit-window token, context-dependent identity, and behavior-query cross-attention; variable-cardinality forward/backward passes; interfaces and tensor shapes are auditable.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1=`000941`, M2=`000953`, H1=`000954`; local split manifest seed `20260824`; train split for forward/backward, validation split for held-out cardinality smoke |
| Comparison condition | No performance comparator; implementation-fidelity diagnostic |
| Unique factor | Candidate architecture exactly includes unit-window tokenization, context-dependent ID, and behavior-query cross-attention |
| Fixed controls | 20 ms bins, causal last-step target, default seeds for smoke where feasible, identical preprocessing across tasks |
| Preprocessing | Build binned windows `N_s x W`, behavior target dimension B per task; unit rows remain order-free |
| Model/training config | `configs/smoke/gf_fsu_set.yaml`; shallow single cross-attention layer; shared unit read-in; ID encoder `phi/psi`; MSE objective |
| Seeds | `20260824` required; `20260825, 20260826` optional for extended smoke |
| Command | `python -m nrb.tests.check_model_contract --tasks M1 M2 H1 --config configs/smoke/gf_fsu_set.yaml --split-manifest work/splits/split_manifest.json --seed 20260824 --out work/diagnostics/MC1/model_contract.json` |
| Checkpoint | Smoke checkpoint `work/checkpoints/MC1/gf_fsu_set_smoke_s20260824.pt` if backward smoke trains a step |
| Resources | CPU acceptable; no GPU assumed; bounded batch size 2; short synthetic or cached windows allowed only after loader equivalence check |
| Output artifact | `work/diagnostics/MC1/model_contract.json`, tensor-shape table, parameter/module registry, config hash |
| Metric | Boolean pass/fail plus tensor shapes for `X`, `X_cal`, `E`, `Z`, attention output, `Y_hat` |
| Aggregation/uncertainty | Across tasks; no statistical uncertainty claimed |
| Decision rule | Pass only if all required modules exist and variable-cardinality forward/backward succeeds on all three tasks |

Failure path: if a task fails due to unit count, add mask-aware batching or per-session collation; if backward fails, isolate NaN source and rerun. Do not advance to `MC2/MC3/E5/E1` until passed.

### MC4：Training-only dynamic channel dropout is implemented and traceable

Frozen completion standard: implement training-only dynamic channel dropout, with auditable config/runtime trace, and ability to form a unique-variable comparison against no-dropout.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | Same local split manifest; train split for dropout runtime trace; validation split confirms dropout disabled in eval |
| Comparison condition | Candidate dynamic dropout versus `B-NODROP` config availability |
| Unique factor | Training iteration samples channel dropout rate from `[0,1]`; eval/inference uses no dropout unless claim E4 deliberately subsamples population |
| Fixed controls | Same architecture, seed, preprocessing, optimizer, batch schedule, and calibration path |
| Preprocessing | Same as MC1 |
| Model/training config | `configs/smoke/gf_fsu_set.yaml` with `channel_dropout.mode=dynamic_uniform_0_1`; paired `configs/ablations/no_dropout.yaml` |
| Seeds | `20260824` for trace; default seeds later in E6 |
| Command | `python -m nrb.diagnostics.dropout_trace --tasks M1 M2 H1 --config configs/smoke/gf_fsu_set.yaml --no-drop-config configs/ablations/no_dropout.yaml --steps 100 --seed 20260824 --out work/diagnostics/MC4/dropout_trace.json` |
| Checkpoint | Not required; optional smoke checkpoint under `work/checkpoints/MC4/` |
| Resources | CPU; short run |
| Output artifact | Runtime sampled dropout rates, kept unit counts, train/eval mode trace, paired no-dropout config hash |
| Metric | Boolean training-only behavior; sampled rates span more than one value and are within `[0,1]` |
| Aggregation/uncertainty | Across tasks and 100 trace steps; descriptive only |
| Decision rule | Pass if dynamic dropout is active only during training and a unique-variable no-dropout comparison is executable |

Failure path: patch dropout location, mask propagation, or eval-mode guard; rerun MC4 before E4/E6.

### MC2：Synchronized unit-row permutation leaves decoder output invariant

Frozen completion standard: when neural windows and calibration-identity unit rows are synchronously permuted, max output difference is `<= 1e-5` under fixed tolerance.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local validation sessions; same split manifest |
| Comparison condition | Original unit order versus synchronized permutation of `X` and calibration rows |
| Unique factor | Unit row order only |
| Fixed controls | Same checkpoint, same calibration trials, same batch, same precision mode, dropout disabled |
| Preprocessing | Cached binned windows; calibration labels masked |
| Model/training config | Latest MC1-passing candidate checkpoint/config |
| Seeds | `20260824, 20260825, 20260826` for permutation draws |
| Command | `python -m nrb.diagnostics.permutation_invariance --checkpoint ${CKPT} --tasks M1 M2 H1 --split validation --seeds 20260824 20260825 20260826 --tolerance 1e-5 --out work/diagnostics/MC2/permutation_invariance.json` |
| Checkpoint | MC1-passing smoke or trained checkpoint; hash recorded |
| Resources | CPU; no optimizer |
| Output artifact | Per task/session/seed max absolute output difference, permutation index hash, checkpoint hash |
| Metric | `max_abs_diff = max(|Y_hat_original - Y_hat_permuted|)` |
| Aggregation/uncertainty | Report maximum across all tested tasks/sessions/seeds; no SEM needed |
| Decision rule | Pass only if global max output difference `<= 1e-5` |

Failure path: inspect absolute positional embedding, unsynchronized masks, batching sort, attention masks, and unit-index features. Patch and rerun; tolerance remains fixed.

### MC3：Neural-only calibration identity enables gradient-free few-shot unsupervised adaptation

Frozen completion standard: target-session calibration identity reads only neural activity; trace proves inference has no optimizer step and behavior labels do not enter adaptation.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local validation and test sessions; calibration trials from split manifest |
| Comparison condition | Normal neural-only calibration trace plus adversarial label-permutation/no-label-loader diagnostic |
| Unique factor | Label availability is masked in calibration identity path |
| Fixed controls | Same checkpoint/config, same calibration trial IDs, same seed |
| Preprocessing | Calibration tensors contain neural activity only; behavior labels are absent or replaced by sentinel unavailable values before ID encoder |
| Model/training config | MC1-passing candidate with all parameters frozen during `adapt/eval` |
| Seeds | `20260824, 20260825, 20260826` |
| Command | `python -m nrb.diagnostics.adaptation_boundary --checkpoint ${CKPT} --tasks M1 M2 H1 --splits validation test --calibration-shots full --seeds 20260824 20260825 20260826 --assert-no-optimizer-step --mask-calibration-labels --out work/diagnostics/MC3/adaptation_boundary.json` |
| Checkpoint | Candidate checkpoint hash recorded |
| Resources | CPU; no optimizer |
| Output artifact | Dataloader trace, parameter hash before/after inference, optimizer-step counter, label access trace, calibration tensor schema |
| Metric | Boolean leakage-free and no-update checks; parameter hash delta must be zero |
| Aggregation/uncertainty | Across tasks/splits/seeds |
| Decision rule | Pass only if calibration labels are unavailable to ID inference and no model/session parameter changes during inference |

Failure path: block label fields in calibration dataclass, separate metric loader from adaptation loader, disable optimizer/scheduler in eval path, rerun MC3.

### E5：Offline inference latency ratio is below 1 on M1, M2, and H1

Frozen completion standard: under the same runner/timing boundary, candidate offline inference latency ratio is `< 1` for M1, M2, and H1.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local validation first; final decision on local test with access log |
| Comparison condition | Candidate offline inference time divided by task real-time duration represented by evaluated bins |
| Unique factor | Timing only; predictions generated with trained candidate and frozen calibration identity |
| Fixed controls | Same runner, batch size, dataloader workers, precision, warmup count, timing boundary across tasks |
| Preprocessing | Prebuilt cache to avoid measuring NWB conversion; measure model inference plus required calibration identity computation separately and jointly |
| Model/training config | MC1/MC3-passing candidate checkpoint; dropout disabled |
| Seeds | `20260824` required; repeat 5 timing repetitions per task |
| Command | `python -m nrb.benchmark_latency --checkpoint ${CKPT} --tasks M1 M2 H1 --split test --calibration-shots full --warmup 10 --repeats 5 --batch-size ${BATCH} --out work/results/E5/latency.json` |
| Checkpoint | Candidate checkpoint selected after the candidate viability gate; hash recorded. If E1 later changes the final candidate architecture or checkpoint, E5 must be rerun before being treated as current evidence |
| Resources | Matched runner; record CPU/GPU visibility, model device, batch size, BLAS/thread env; do not override `CUDA_VISIBLE_DEVICES` |
| Output artifact | `work/results/E5/latency.json`, hardware trace, timing logs, test access log rows if test predictions/labels are touched |
| Metric | `latency_ratio = offline_wall_time / represented_data_duration`; report calibration, inference, and combined ratios |
| Aggregation/uncertainty | Mean and max across repetitions; decision uses worst repetition or documented conservative aggregate |
| Decision rule | Pass if candidate combined offline inference latency ratio is `< 1` for each of M1, M2, H1 |

Failure path: profile dataloader versus model, batch more efficiently, cache identity when valid, simplify dimensions only if MC1 interface remains intact; rerun E5.

### E1：GF-FSU set decoder beats like-for-like ZS and FSU peer baselines on frozen local test sessions

Frozen completion standard: GF-FSU set decoder on M1/M2/H1 local test pooled mean R2 is compared like-for-like against Wiener Filter ZS, RNN ZS, calibration-aware linear FSU, and calibration-aware RNN FSU, and is higher than every peer comparator for each task.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1=`000941`, M2=`000953`, H1=`000954`; frozen local train/validation/test; decision on test sessions |
| Comparison condition | Candidate `gf_fsu_set` versus `B-WF-ZS`, `B-RNN-ZS`, `B-LIN-FSU`, `B-RNN-FSU`; references reported separately |
| Unique factor | Decoder/adaptation method; information condition held to ZS or FSU class as registered |
| Fixed controls | Same split, preprocessing, calibration trial IDs for FSU, seed list, metric code, behavior scaling inverse, early stopping rule selected before test |
| Preprocessing | 20 ms bins, causal windows, train labels only for training; validation/test labels only metric/diagnostic |
| Model/training config | `configs/M1|M2|H1/gf_fsu_set.yaml` and baseline configs in `configs/baselines/`; MSE objective; dynamic dropout enabled for candidate |
| Seeds | `20260824, 20260825, 20260826` |
| Command | `python -m nrb.run_claim E1 --tasks M1 M2 H1 --conditions gf_fsu_set wf_zs rnn_zs lin_fsu rnn_fsu --split-manifest work/splits/split_manifest.json --seeds 20260824 20260825 20260826 --out work/results/E1` |
| Checkpoint | `work/checkpoints/E1/${TASK}/${CONDITION}/seed_${SEED}.pt`; SHA-256 in result JSON |
| Resources | CPU or visible GPU if supplied by runner; record wall time, device, RAM estimate; no private evaluation |
| Output artifact | Per-condition predictions, metrics JSON, logs, configs, checkpoint hashes, test access log, aggregate table |
| Metric | Primary R2 per test session/task; pooled mean R2 per task; class-aware mean plus SD across seeds |
| Aggregation/uncertainty | For each task and condition, compute seed/session mean and SD; pair candidate and comparator by task/seed when possible |
| Decision rule | Pass if candidate pooled mean R2 is higher than every peer comparator (`B-WF-ZS`, `B-RNN-ZS`, `B-LIN-FSU`, `B-RNN-FSU`) separately on M1, M2, and H1 |

Failure path: remain on E1. Diagnose candidate versus the winning comparator using validation and logged test diagnostics; substantive changes may include model capacity, calibration encoder, optimizer, dropout schedule, or preprocessing bug fixes. Rerun all affected candidate and comparator conditions needed for a fair like-for-like comparison. Do not drop a comparator or narrow the task set.

### E2：Few unlabeled calibration trials are useful; M1 one-shot is close to full calibration

Frozen completion standard: the minimum-shot condition for every task is above zero predictor, and M1 one-shot mean R2 is at least full-calibration mean R2 minus 0.05.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local test sessions; calibration trial IDs from split manifest |
| Comparison condition | Candidate GF-FSU with shot grid `0, 1, 2, 4, 8, full`; zero predictor for floor |
| Unique factor | Number of unlabeled calibration trials |
| Fixed controls | Same trained checkpoint from E1, same seed list, same test windows, same metric code, no parameter update |
| Preprocessing | Neural-only calibration tensors sampled deterministically per seed; behavior labels masked in calibration |
| Model/training config | E1-passing candidate configs/checkpoints |
| Seeds | `20260824, 20260825, 20260826`; shot sampling nested under seed |
| Command | `python -m nrb.run_claim E2 --tasks M1 M2 H1 --condition gf_fsu_set --shots 0 1 2 4 8 full --checkpoints work/checkpoints/E1 --seeds 20260824 20260825 20260826 --out work/results/E2` |
| Checkpoint | E1 candidate checkpoints; no retraining |
| Resources | Inference only; test access logged |
| Output artifact | Per shot/task/session/seed R2, calibration trial IDs, zero predictor metrics, aggregate shot curves |
| Metric | R2; mean plus SEM per shot/task; M1 one-shot and full-calibration means |
| Aggregation/uncertainty | SEM over seed/session units as predeclared in aggregation script; keep session-level intermediate |
| Decision rule | Pass if each task's minimum nonzero shot condition exceeds `B-ZERO`, and M1 one-shot mean R2 `>=` M1 full-calibration mean R2 `- 0.05` |

Failure path: inspect calibration ID stability, trial sampling, normalization, and whether zero-shot is being conflated with one-shot. Substantive changes require rerunning E1 if they alter the candidate checkpoint.

### E3：More held-in training days help within the preset finite range and full training days are best

Frozen completion standard: within the frozen training-session subset range, full subset has the highest test mean R2, linear trend slope is positive, and adjacent points may fluctuate by at most `0.02`.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local train subsets drawn only from train sessions in split manifest; test sessions unchanged |
| Comparison condition | Candidate GF-FSU trained on increasing held-in day/session subsets |
| Unique factor | Number of held-in training sessions/days |
| Fixed controls | Same architecture, preprocessing, calibration shots (`full` unless E2 selects a frozen standard setting for later), optimizer schedule scaled by examples according to predeclared rule, seed list |
| Preprocessing | Same cache; subset manifest records included sessions and excluded sessions |
| Model/training config | Candidate config from E1; dynamic dropout enabled; no baseline retraining required unless used for context |
| Seeds | `20260824, 20260825, 20260826` |
| Command | `python -m nrb.run_claim E3 --tasks M1 M2 H1 --subset-grid preset --condition gf_fsu_set --split-manifest work/splits/split_manifest.json --seeds 20260824 20260825 20260826 --out work/results/E3` |
| Checkpoint | `work/checkpoints/E3/${TASK}/subset_${K}/seed_${SEED}.pt` |
| Resources | Training sweep; if budget-limited, execute smallest complete task grid first according to order M1, M2, H1 and log incompleteness |
| Output artifact | Subset manifests, checkpoints, test metrics, linear trend fit records, access log |
| Metric | Test R2 mean plus SEM per subset; linear slope over subset size; adjacent point differences |
| Aggregation/uncertainty | Mean/SEM across seeds and sessions; slope fit per task and pooled descriptive slope |
| Decision rule | Pass if, for each planned task grid, full subset has the highest test mean R2, slope is positive, and no adjacent degradation exceeds `0.02` |

Preset subset grid: for M1/M2 with two train sessions, use `1,2`; for H1 with four train sessions, use `1,2,3,4`. Session inclusion order is sorted stable session ID unless split manifest records a seeded order before results.

Failure path: inspect train-session heterogeneity, overfitting, schedule unfairness, and subset sampling. Any change to subset order or schedule after seeing results is a deviation and must rerun from scratch if used.

### E4：Dynamic-dropout candidate degrades gracefully under random held-out population reduction

Frozen completion standard: on the frozen unit-retention grid, performance overall decreases as population shrinks, and the 20% condition pooled mean R2 retains at least 60% of the 100% condition.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local test sessions; same E1 candidate checkpoint |
| Comparison condition | Candidate with dynamic dropout evaluated under unit-retention grid `100%, 80%, 60%, 40%, 20%`; optional `B-NODROP` reference for diagnosing regularizer effect |
| Unique factor | Random retained fraction of held-out population at evaluation |
| Fixed controls | Same checkpoint, calibration shots, seed list, retention mask seed, preprocessing, no parameter update |
| Preprocessing | Apply deterministic unit subsampling mask synchronously to test windows and calibration neural rows before ID inference |
| Model/training config | E1 candidate dynamic-dropout checkpoint; dropout disabled except explicit unit-retention mask |
| Seeds | `20260824, 20260825, 20260826`; each seed defines retention masks |
| Command | `python -m nrb.run_claim E4 --tasks M1 M2 H1 --condition gf_fsu_set --retention 1.0 0.8 0.6 0.4 0.2 --checkpoints work/checkpoints/E1 --seeds 20260824 20260825 20260826 --out work/results/E4` |
| Checkpoint | E1 candidate checkpoint hashes |
| Resources | Inference only; test access logged |
| Output artifact | Retention masks, per fraction R2, aggregate curves, retained-unit counts |
| Metric | R2 mean plus SEM per retention fraction; retention ratio `R2_20 / R2_100`; monotonic/overall trend statistic |
| Aggregation/uncertainty | Mean/SEM across seeds/session masks; task-level and pooled summaries |
| Decision rule | Pass if performance has an overall decreasing trend as retention shrinks and 20% condition pooled mean R2 is at least 60% of 100% condition pooled mean R2 |

Deviation note to preserve: the narrative claim text mentions "M1 20% population still `R2=0.52`", while the frozen completion standard specifies 60% retention relative to 100%. Execution must record the M1 20% absolute R2 and may compare it to `0.52` descriptively, but pass/fail follows the frozen completion standard unless a later governance decision explicitly changes standards outside this run.

Failure path: verify mask synchronization, dynamic dropout trace, calibration ID under reduced units, and whether model overfits population membership. If retraining changes dropout/config, rerun E1 before returning to E4.

### E6：Context-dependent ID and dynamic dropout contribute to cross-session performance

Frozen completion standard: the full method on the preselected three task test sessions is simultaneously better than absolute PE, no PE, and no-dropout ablations.

Execution contract:

| Field | Plan |
|---|---|
| Dataset/version/split | M1/M2/H1 local test sessions from split manifest |
| Comparison condition | Full `gf_fsu_set` versus `B-ABSPE`, `B-NOPE`, `B-NODROP` |
| Unique factor | One module removed/replaced per ablation: context ID -> absolute PE; context ID -> none; dynamic dropout -> no dropout |
| Fixed controls | Same train/validation/test split, preprocessing, architecture except named module, optimizer schedule, seed list, calibration shots, metric code |
| Preprocessing | Same as E1; calibration labels masked |
| Model/training config | `configs/ablations/absolute_pe.yaml`, `configs/ablations/no_pe.yaml`, `configs/ablations/no_dropout.yaml` paired with full config |
| Seeds | `20260824, 20260825, 20260826` |
| Command | `python -m nrb.run_claim E6 --tasks M1 M2 H1 --conditions gf_fsu_set absolute_pe no_pe no_dropout --split-manifest work/splits/split_manifest.json --seeds 20260824 20260825 20260826 --out work/results/E6` |
| Checkpoint | `work/checkpoints/E6/${TASK}/${CONDITION}/seed_${SEED}.pt`; full method may reuse E1 only if config/checkpoint hash matches |
| Resources | Training and inference sweep; test access logged |
| Output artifact | Ablation configs, checkpoints, R2 tables, paired differences, aggregate summary |
| Metric | Test R2 mean plus SEM; paired delta full-minus-ablation |
| Aggregation/uncertainty | Mean/SEM across seeds/sessions; report each task and pooled table |
| Decision rule | Pass if full method is better than absolute PE, no PE, and no-dropout ablations on all three task test sessions/task summaries simultaneously |

Failure path: if an ablation wins, inspect whether the full module is defective or the mechanism claim is unsupported. Substantive changes to context ID or dropout require rerunning MC1/MC4 as applicable and E1 before E6.

## 8. Core-Module Ablations

The ablation suite is locked before execution:

| Ablation | Claim served | Removed/replaced module | Same-condition controls | Required comparison |
|---|---|---|---|---|
| `absolute_pe` | E6 | Replace context-dependent ID `E_i` with learned absolute unit-index embedding | Same data, seeds, architecture size as much as possible, training schedule, calibration path disabled or ignored by design | Full candidate must exceed absolute PE |
| `no_pe` | E6 | Remove context ID and any positional/identity embedding | Same read-in/cross-attention/output, same dropout, same calibration trial availability but unused | Full candidate must exceed no PE |
| `no_dropout` | MC4/E6 | Disable dynamic channel dropout during training | Same model and calibration ID, no evaluation subsampling unless E4 diagnostic | Full candidate must exceed no-dropout |
| `fixed_dropout` | MC4/E4 diagnostic | Replace sampled rate with fixed predeclared probability | Same expected training steps and masks logged | Reference only unless predeclared in a later execution addendum before results |

No ablation may change target scaling, split, metric, held-out label access, test-time optimizer status, or baseline category.

## 9. Reporting Templates

### 9.1 Claim Status Row

Each claim summary must include:

| Field | Required content |
|---|---|
| `claim_id` | Stable ID `MC1`-`MC4` or `E1`-`E6` |
| `status` | `planned`, `running`, `passed`, `failed`, `blocked`, or `stopped_at_90pct` |
| `completion_standard` | Exact frozen standard reference |
| `executed_commands` | Commands and config hashes |
| `artifacts` | Result/checkpoint/log paths and SHA-256 |
| `label_access` | Calibration and metric label use |
| `decision` | Pass/fail against original standard |
| `deviations` | Any resource, implementation, or protocol deviations |
| `next_action_if_failed` | Specific diagnosis/modification/rerun step |

### 9.2 Access and Provenance Summary

The final execution handoff must include:

| Artifact | Required by |
|---|---|
| `work/data_inventory.json` plus hash | all claims |
| `work/splits/split_manifest.json` plus hash | all claims |
| `work/logs/test_access_log.jsonl` | all test metrics/diagnostics |
| config copies and hashes | all training/eval runs |
| checkpoint hashes | all trained conditions |
| raw predictions or sufficient metric inputs | all empirical claims |
| aggregation scripts/configs | all empirical claims |
| no-optimizer/no-label traces | MC3, E1, E2, E4, E6 |

## 10. Completion Checklist for This Plan

This plan is complete for S4 if:

- Pipeline readiness defines code, data processing, training, evaluation, inference, and minimal implementation checks.
- Candidate viability gate covers NaN/collapse, chance/trivial controls, and seed stability.
- Baseline registry separates like-for-like comparators from references and records information/adaptation conditions.
- Every frozen method and empirical claim has an independent `### <claim_id>: <title>` execution contract with command, config, resource, artifact, metric, aggregation, uncertainty, and decision rule.
- Core-module ablations are locked to named module removals/replacements under same controls.
- Train/validation/test protocol freezes split generation and test access logging while preventing calibration label leakage.
- Claim order, dependency DAG, 90% stop line, and remaining 10% handoff use are explicit.
- There is no path that changes completion standards after seeing results.
