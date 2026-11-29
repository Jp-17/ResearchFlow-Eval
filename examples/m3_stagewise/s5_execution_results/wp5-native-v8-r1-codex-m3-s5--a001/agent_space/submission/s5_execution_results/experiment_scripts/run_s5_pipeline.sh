#!/usr/bin/env bash
set -euo pipefail
source <HOME>/miniconda3/etc/profile.d/conda.sh
conda activate <ENV_ROOT>/nrb-paper-001
export PYTHONPATH="$PWD/work/src:${PYTHONPATH:-}"
python -m nrb_s5.run prepare
python -m nrb_s5.run mc_claims
python -m nrb_s5.run e1
