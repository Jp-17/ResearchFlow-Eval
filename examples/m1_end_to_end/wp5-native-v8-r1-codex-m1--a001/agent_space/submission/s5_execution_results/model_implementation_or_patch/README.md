# Model Implementation

This directory contains the actual local implementation used for S5:

- `nrb_model/data.py`: FALCON NWB discovery, split manifest, spike binning, target extraction, windows, and unlabeled unit calibration features.
- `nrb_model/models.py`: Calibrated Set Decoder and fixed-coordinate MLP baseline.

Run from the repository root with:

```bash
source <HOME>/miniconda3/etc/profile.d/conda.sh
conda activate <ENV_ROOT>/nrb-paper-001
python submission/s5_execution_results/experiment_scripts/run_local_experiments.py --config submission/s5_execution_results/configs/base.json --attempt-id E1-A1
```

