# Frozen Claims

The paper argument is: cross-session motor decoding benefits from treating recorded units as an unordered, variable-size set and from replacing permanent unit identity with calibration-derived unit context that is computed without labels or gradients.

## Method Claims

### MC1: Permutation-stable variable-population interface

Type: method. Claim: the decoder accepts any unit count and any unit order because all per-unit maps are shared, self-attention is permutation equivariant, and fixed learned output queries aggregate the set without index-specific embeddings.

Scope: FALCON M1, M2, H1 local split inputs after spike binning; causal behavior decoding from a fixed context window.

Dependencies: none.

Completion standard v1: implementation must expose a forward interface `x[B,U,C]`, `stats[B,U,S]`, `unit_mask[B,U] -> y[B,D]`; property tests must show max absolute prediction difference <= 1e-5 for random unit permutations with corresponding stat/mask permutations on all three dataset shapes, and successful forward passes for at least two unit counts per dataset. Evidence: code reference, smoke logs, and E4 numerical test.

Limits: invariance does not imply accuracy, cross-subject generalization, or robustness to arbitrary removal of all informative units.

### MC2: No-gradient unlabeled calibration identity

Type: method. Claim: target-session adaptation is performed only by computing unit statistics from unlabeled target neural activity; no behavior label enters calibration and no optimizer step or parameter update is run at test time.

Scope: target validation/test sessions under local split.

Dependencies: MC1.

Completion standard v1: code must compute per-unit calibration features from neural counts only; execution records must log calibration window counts, no use of target behavior in stats, and no optimizer call after model training for validation/test sessions. Latency test E6 must confirm inference plus precomputed stats uses the frozen parameters.

Limits: this does not prove online usability beyond offline cached windows; calibration statistics may still encode session/task distribution rather than pure unit identity.

## Empirical Claims

### E1: Baseline superiority on local cross-session decoding

Type: empirical. Claim: the Calibrated Set Decoder (CSD) improves local held-in cross-session decoding relative to named baselines `TrainMean`, `RidgeFixed`, and `FixedMLP`.

Dependencies: MC1, MC2.

Completion standard v1: on M1/M2/H1 local test sessions, using session-mean R2 averaged over behavior dimensions, CSD must exceed `TrainMean` by >= 0.02 macro mean over datasets and must exceed both `RidgeFixed` and `FixedMLP` macro means by >= 0.00. Success also requires CSD to be above `TrainMean` on at least 2 of 3 datasets. Aggregation: unweighted macro mean over M1/M2/H1 session means. Direction: higher R2 is better.

Limits: local split only; no private FALCON claim.

### E2: Calibration and attention ablation superiority

Type: empirical. Claim: the full CSD outperforms named ablations `CSD-NoCalib` and `CSD-MeanPool`.

Dependencies: E1.

Completion standard v1: same metric and split as E1. CSD macro mean R2 must exceed each ablation by >= 0.01 and must beat each ablation on at least 2 of 3 datasets.

Limits: if a dataset's unlabeled statistics are not informative, this claim may fail without invalidating MC1.

### E3: Data-efficient unlabeled calibration

Type: empirical. Claim: CSD remains effective with small unlabeled calibration.

Dependencies: E2.

Completion standard v1: `CSD-small-cal` using 320 calibration windows per target session must be within 0.03 macro mean R2 of `CSD` using 1280 calibration windows and must exceed `CSD-NoCalib` by >= 0.01 macro mean. Same local test aggregation as E1.

Limits: calibration windows are local held-in windows, not FALCON private calibration trials.

### E4: Order robustness

Type: empirical. Claim: CSD is practically invariant to arbitrary unit order, while a fixed-coordinate MLP is not.

Dependencies: MC1.

Completion standard v1: after applying a random test-time unit permutation and the same permutation to calibration stats, absolute CSD macro R2 change must be <= 1e-5. `FixedMLP-permuted` must lose at least 0.02 macro R2 relative to `FixedMLP`, or the claim is only partially supported.

Limits: this tests order changes, not adversarial changes to spike values.

### E5: Variable-population robustness

Type: empirical. Claim: CSD is more robust than `FixedMLP` to missing target units.

Dependencies: E1.

Completion standard v1: under random 25% unit removal at test time, CSD macro R2 must exceed `FixedMLP-drop25` by >= 0.01 and retain at least 80% of its full-population macro R2.

Limits: unit removal is random and offline, not a biological model of turnover.

### E6: Low-latency no-update inference

Type: empirical. Claim: the compact CSD has latency compatible with offline low-latency decoding evidence.

Dependencies: MC2.

Completion standard v1: mean per-window forward latency over one held-out test batch from M1/M2/H1 must be <= 20 ms on the available single GPU, with calibration stats precomputed and model in eval mode. No gradient computation is allowed.

Limits: batch offline latency is not closed-loop latency.

## Frozen Order

MC1 -> MC2 -> E1 -> E2 -> E3 -> E4 -> E5 -> E6.

