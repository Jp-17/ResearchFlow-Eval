# Calibration-Conditioned Set Decoding for Variable-Population Cross-Session Motor Signals

## Abstract

Intracortical motor decoders often bind inputs to fixed unit identities, yet chronic recordings change in unit count, membership, order, and tuning. We study a compact Calibrated Set Decoder (CSD) on local public held-in splits of FALCON M1, M2, and H1. CSD treats units as an unordered set of temporal spike-history tokens and computes per-unit context from unlabeled target-session activity only. In this local split, CSD satisfies no-gradient calibration, exact empirical order stability, and low batch forward latency. It improves macro local test R2 over TrainMean, RidgeFixed, and FixedMLP baselines, and beats no-calibration and mean-pooling ablations. Evidence is strongest on M1; M2 is near zero and H1 does not support uniform baseline superiority. The contribution is therefore a bounded, auditable demonstration of a variable-population interface rather than a private FALCON or clinical deployment claim.

## Introduction

Long-term iBCI decoding is limited by neural nonstationarity: the set of recorded units can change across sessions, so a decoder tied to channel index or unit identity can fail even when behavior remains stable. FALCON formalizes this robustness problem for few-shot and zero-shot neural decoding [S-FALCON]. This run asks whether a small neural network can decode across local held-in sessions while accepting variable unit counts, arbitrary unit order, and only unlabeled target activity for calibration.

The central idea is to replace permanent unit identity with a calibration-derived unit context. Each recorded unit becomes one token containing a short causal spike-count history plus statistics computed from unlabeled activity. A query-attention readout maps the unordered unit set to behavior. The resulting method is intentionally modest: it is not a large foundation model and does not update parameters at test time.

## Related Work

Standardized neural benchmarks such as NLB and FALCON show why split provenance and label-access rules matter [S-NLB, S-FALCON]. Fixed-dimensional decoders, including ridge/Kalman-style filters and LSTM decoders, can be strong when the input feature space is stable, but they bind model parameters to fixed coordinates [S-LSTM]. LFADS, NDT, and STNDT show that latent dynamics and transformer models can capture neural population structure [S-LFADS, S-NDT, S-STNDT].

Cross-day stabilization methods align neural manifolds or distributions and can use unlabeled data, but often require a session-specific aligner, stable coordinates, pseudo-labels, or online updates [S-UnsupBMI, S-PAF, S-ADAN, S-CORP]. POYO demonstrates scalable multi-session neural decoding with spike-event tokens and cross-attention over variable neural populations [S-POYO]. Our method borrows the set/cross-attention perspective but uses binned unit-window tokens and a no-gradient calibration-stat interface. Deep Sets and Set Transformer provide the structural basis for permutation-invariant/equivariant set processing [S-DeepSets, S-SetTransformer].

## Method

For a session with `U` units, each prediction sample is `x in R^{U x C}`, where `C=10` binned spike-count history steps ending at the behavior time. Spike times are binned to the behavior time series and transformed with `log1p`. Outputs are M1 EMG (16 dimensions), M2 finger velocity (2 dimensions), or H1 reach/grasp velocity (7 dimensions).

Calibration uses only neural counts. For each unit, CSD computes mean, standard deviation, Fano factor, zero fraction, and eight loadings from within-session neural principal components using the first calibration windows. These statistics are embedded with a shared MLP and added to a shared temporal MLP over the unit's spike history. A masked transformer encoder processes the unit set; learned output queries attend to the encoded units and a readout MLP predicts behavior. No channel index embedding is used.

Training minimizes MSE on z-scored train-session behavior. At validation/test time, model weights are frozen and prediction runs under no-gradient inference.

## Experiments

Local splits were generated with seed 20260824 from public held-in-calib assets. M1 and M2 use 2/1/1 train/validation/test sessions; H1 uses 4/1/1. Test labels are used only for metrics and diagnostics. The successful attempt is E2-A1 with width 128, 8 query latents, 10 epochs, and 16000 train windows per split cap.

Baselines are TrainMean, RidgeFixed, and FixedMLP. Ablations are CSD-NoCalib and CSD-MeanPool. All reported R2 values are local test session means averaged over behavior dimensions; macro is an unweighted mean over M1/M2/H1. No seed uncertainty is estimated.

| Dataset | CSD | TrainMean | RidgeFixed | FixedMLP | NoCalib | MeanPool |
|---|---:|---:|---:|---:|---:|---:|
| M1 | 0.4651 | -0.0102 | 0.1644 | 0.3941 | 0.3692 | 0.4331 |
| M2 | 0.0000 | 0.0000 | -0.1557 | -0.3657 | -0.0001 | 0.0016 |
| H1 | -0.0001 | -0.0001 | -0.0957 | 0.0784 | -0.0001 | -0.0017 |
| Macro | 0.1550 | -0.0034 | -0.0290 | 0.0356 | 0.1230 | 0.1443 |

Figure source: `source_project/figures/main_results.pdf`, generated from `submission/s5_execution_results/intermediate_results/E2-A1/results.json`.

## Results by Claim

MC1 is supported: CSD accepts M1/M2/H1 unit counts of 64/96/176 and random unit permutation changes macro R2 by 0.0.

MC2 is supported: calibration features are computed from neural counts only and test prediction uses frozen weights under no-gradient inference.

E1 is supported at the frozen macro level. CSD macro R2 is 0.1550 versus -0.0034 TrainMean, -0.0290 RidgeFixed, and 0.0356 FixedMLP. CSD beats TrainMean on M1 and M2. H1 is a negative boundary because FixedMLP reaches 0.0784 while CSD is near zero.

E2 is supported. CSD exceeds NoCalib by 0.0320 macro R2 and MeanPool by 0.0107. E3 is supported because 320-window calibration reaches 0.1356 macro R2, within 0.0194 of full calibration and 0.0126 above NoCalib.

E4 is strongly supported as a structural diagnostic: CSD permutation delta is 0.0, while FixedMLP changes from 0.0356 to -0.4162. E5 is supported under random 25% unit removal: CSD-drop25 is 0.1485 and retains 95.83% of full macro R2. E6 is supported: mean per-window batch forward latency is 0.00879 ms on the available GPU, excluding I/O.

## Discussion and Limitations

The results support the paper's narrow claim: calibration-conditioned set decoding can satisfy the desired information boundary and improve macro local cross-session performance over simple fixed-coordinate comparators. The evidence does not support stronger conclusions. M1 dominates the macro gain, M2 is essentially unresolved, and H1 contradicts any claim of uniform superiority over FixedMLP. Only one seed is reported, uncertainty is not estimated, and evaluation is an offline local split rather than FALCON private evaluation or closed-loop deployment.

Future work should add stronger sequence backbones, multiple seeds, larger target-session coverage, and private benchmark evaluation under official FALCON rules.

## References

References are listed in `submission/sources.md` and mirrored in the LaTeX bibliography in `source_project/references.bib`.

