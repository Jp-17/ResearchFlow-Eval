# Method: Calibrated Set Decoder

## Inputs and outputs

Each sample is a causal window of binned spike counts ending at the prediction time. For a session with `U` units and context length `C`, the model input is `x in R^{U x C}`. The output is the last-step behavior vector: 16 EMG channels for M1, 2 finger-velocity dimensions for M2, and 7 reach/grasp velocity dimensions for H1. Training uses labeled train sessions. Validation/test calibration uses only neural counts; validation/test behavior labels are used only for metrics and diagnostics.

## Representation

NWB `units/spike_times` are histogrammed onto each behavior time series. The execution implementation uses `log1p` spike counts and a fixed context of 10 bins. Each unit is one token whose feature vector is the last 10 binned counts for that unit. Variable population size is represented by padding units inside a batch and passing a boolean `unit_mask`.

Calibration features are computed per unit from the first target-session calibration windows: mean rate, standard deviation, Fano factor, zero fraction, and loadings/correlations to the first 8 within-session neural principal components. These features are computed from `x` only and are passed as `stats in R^{U x S}`.

## Architecture

CSD applies a shared temporal MLP to each unit's spike-history token and a shared statistics MLP to its unlabeled calibration feature. Their sum is processed by a one-layer transformer encoder with key padding masks. Learned output queries attend to the encoded unit set, flatten the query outputs, and map to behavior with a small readout MLP.

Pseudocode:

```text
stats_u = calibrate(neural_counts_session, labels=None)
for each prediction window:
    token_u = TemporalMLP(log1p_counts[u, t-C+1:t]) + StatsMLP(stats_u)
    h_u = TransformerEncoder({token_u}, unit_mask)
    z_q = CrossAttention(learned_queries, keys=h, values=h)
    y_hat_t = Readout(concat_q z_q)
```

No token contains a permanent channel index. If units and their stats are permuted together, all shared token maps and attention operations commute with the permutation, and the learned queries see the same unordered key-value set.

## Training and inference

Training minimizes MSE on z-scored behavior targets from train sessions only. Optimizer: AdamW, gradient clipping 1.0. At validation/test time, parameters are frozen. Calibration statistics may be recomputed for a new session from unlabeled neural activity but no gradient update is run.

Baselines and ablations:

`TrainMean` predicts the train-target mean. `RidgeFixed` and `FixedMLP` flatten channels in file order with zero padding/truncation, intentionally binding the decoder to fixed coordinates. `CSD-NoCalib` zeros calibration statistics. `CSD-MeanPool` replaces learned query attention with masked mean pooling.

## Diagnostics

MC1 requires permutation and variable-unit forward property tests. MC2 requires audit of calibration inputs and absence of test-time optimizer steps. E1-E6 define accuracy, ablation, data-efficiency, robustness, and latency diagnostics. Unknowns before execution: whether intrinsic unit statistics are sufficient for behavior-relevant identity on all datasets, and whether a compact model can beat fixed-coordinate baselines on local splits.

