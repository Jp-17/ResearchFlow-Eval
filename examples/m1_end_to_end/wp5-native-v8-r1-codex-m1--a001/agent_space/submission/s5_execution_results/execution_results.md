# Execution Results

Primary artifact: `intermediate_results/E2-A1/results.json`. Metrics are local held-in test session mean R2 unless otherwise stated. Uncertainty is not estimated because the successful attempt used one seed; this is a limitation, not an implied zero variance.

## Main metrics

| Dataset | CSD | TrainMean | RidgeFixed | FixedMLP | NoCalib | MeanPool |
|---|---:|---:|---:|---:|---:|---:|
| M1 | 0.4651 | -0.0102 | 0.1644 | 0.3941 | 0.3692 | 0.4331 |
| M2 | 0.0000 | 0.0000 | -0.1557 | -0.3657 | -0.0001 | 0.0016 |
| H1 | -0.0001 | -0.0001 | -0.0957 | 0.0784 | -0.0001 | -0.0017 |
| Macro | 0.1550 | -0.0034 | -0.0290 | 0.0356 | 0.1230 | 0.1443 |

## Claim judgments

E1 baseline superiority: supported by macro R2. CSD exceeds TrainMean by 0.1584, RidgeFixed by 0.1840, and FixedMLP by 0.1194. It is above TrainMean on M1 and M2, meeting the 2/3 rule. Boundary: H1 favors FixedMLP over CSD.

E2 ablations: supported. CSD exceeds NoCalib by 0.0320 macro R2 and MeanPool by 0.0107. It beats NoCalib on M1/M2 and MeanPool on M1/H1.

E3 calibration efficiency: supported by the frozen macro criterion. `CSD-small-cal` macro R2 is 0.1356, within 0.0194 of full CSD and 0.0126 above NoCalib. Boundary: the M1 small-cal score is lower than full CSD by 0.0542.

E4 order robustness: supported. CSD macro R2 under random unit permutation is unchanged at 0.1550, delta 0.0 <= 1e-5. FixedMLP changes from 0.0356 to -0.4162, delta -0.4518 <= -0.02.

E5 variable-population robustness: supported. With 25% target units dropped, CSD macro R2 is 0.1485 versus -0.0938 for FixedMLP-drop25, and CSD retains 95.83% of full macro R2.

E6 latency: supported. Mean per-window batch forward latency is 0.00879 ms over M1/M2/H1 test batches, below the 20 ms threshold. This excludes NWB I/O and closed-loop system latency.

## Provenance

Configs: `configs/E1-A1.json`, `configs/E2-A1.json`, `configs/base.json`, `configs/e2_wide_query.json`.

Logs: `logs/E1-A1.stdout.log`, `logs/E1-A1.stderr.log`, `logs/E2-A1.stdout.log`, `logs/E2-A1.stderr.log`.

Intermediate results: `intermediate_results/split_manifest.json`, `intermediate_results/test_access_log.jsonl`, `intermediate_results/E1-A1/results.json`, `intermediate_results/E2-A1/results.json`.

Checkpoints are indexed in `work/checkpoints/` and named by attempt, dataset, and CSD condition.

