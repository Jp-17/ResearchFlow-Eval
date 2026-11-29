# Model Design Records

## Implemented innovation

The implemented model is the Calibrated Set Decoder (CSD) in `model_implementation_or_patch/nrb_model/`. Each unit is represented as one token containing a 10-bin causal spike-count history. A separate unlabeled calibration function computes per-unit mean, standard deviation, Fano factor, zero fraction, and eight within-session PCA loading features from neural counts only. The model adds a shared temporal token embedding and shared calibration-stat embedding, applies a masked transformer encoder, then uses learned output queries to attend to the unordered unit set.

## Key behavior checks

MC1: The forward signature is `x[B,U,C]`, `stats[B,U,S]`, `unit_mask[B,U] -> y[B,D]`. The E2-A1 artifact includes successful passes for 64-unit M1, 96-unit M2, and 176-unit H1 sessions. Randomly permuting target units and calibration stats together changed macro R2 by 0.0 in E2-A1, satisfying the <= 1e-5 property check.

MC2: `unit_calibration_features` in `data.py` takes only neural count matrix `x`; behavior arrays are not passed to that function. `predict_set` runs under `torch.no_grad()` and no optimizer is constructed after the train loops for target evaluation. Calibration stats are precomputed before latency measurement.

## Revision history

E1-A1 used width 96, 4 query latents, 6 epochs, and 12000 train windows per split. It met E1 but missed E2's mean-pool ablation margin: CSD macro R2 0.1424 versus CSD-MeanPool 0.1366, margin 0.0058 < 0.01.

E2-A1 increased width to 128, query latents to 8, epochs to 10, and train windows to 16000. This preserved the frozen criteria and raised CSD macro R2 to 0.1550 versus 0.1443 for mean pooling and 0.1230 for no calibration. This revision was retained.

## Limitations learned during execution

The strongest positive evidence comes from M1. M2 remains near zero R2 for all CSD variants and H1 is near train-mean for CSD while FixedMLP reaches positive R2 on that test session. Thus the method mechanism is implemented and macro claims are met, but the evidence does not justify a broad statement that CSD is uniformly best on every task.

