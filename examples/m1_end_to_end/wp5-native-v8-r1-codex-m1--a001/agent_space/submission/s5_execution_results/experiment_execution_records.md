# Experiment Execution Records

## Frozen order and status

Frozen order: MC1, MC2, E1, E2, E3, E4, E5, E6. All claims reached their frozen completion standards before the 90% wall-clock stop line. Token cap was unavailable and was not used for stopping.

## Split

`split_manifest.json` was generated with seed 20260824 from sorted held-in-calib sessions.

| Dataset | Train sessions | Validation | Test |
|---|---|---|---|
| M1 | 20120926, 20120927 | 20120928 | 20120924 |
| M2 | 2020-10-28-Run1, 2020-10-27-Run1 | 2020-10-19-Run2 | 2020-10-20-Run1 |
| H1 | 19250119T114045, 19250115T110633, 19250115T111328, 19250120T115044 | 19250119T113543 | 19250113T121303 |

## Attempts

E1-A1 command:

```bash
python submission/s5_execution_results/experiment_scripts/run_local_experiments.py --config submission/s5_execution_results/configs/base.json --attempt-id E1-A1
```

Outcome: E1 succeeded. E2 did not yet satisfy the mean-pool margin.

Diagnosis after E1-A1: the calibration ablation margin was sufficient, but query attention was under-capacity relative to mean pooling. Revision: increase query/model capacity and training budget without changing any frozen criterion.

E2-A1 command:

```bash
python submission/s5_execution_results/experiment_scripts/run_local_experiments.py --config submission/s5_execution_results/configs/e2_wide_query.json --attempt-id E2-A1 --parent-attempt-id E1-A1
```

Outcome: E2 succeeded and the same artifact contained all frozen downstream comparisons. E3-E6 were then opened and adjudicated in frozen order from the E2-A1 artifact.

## Test access log

Each script evaluation appended one record per dataset to `intermediate_results/test_access_log.jsonl`. Test behavior labels were used only for R2, permutation/drop diagnostics, and latency-context reporting, not for calibration identity or parameter updates.

## Resource observations

Runs used the available RTX 4080 SUPER GPU. Peak observed memory in polling was about 2.4 GiB. No experiment was started after a budget stop; no budget stop occurred.

