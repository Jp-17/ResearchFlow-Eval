# Experiment Execution Records

Stage started with ordered claims: MC1, MC2, MC3, MC4, E1, E2, E3, E4, E5, E6.

## Split And Data
The local split and cache index are saved under `intermediate_results/splits/`. Test access events are appended to `intermediate_results/test_access_log.jsonl`.

## Claim Order
MC1, MC2, MC3 and MC4 were assessed by implementation diagnostics before E1. E1-A1 ran candidate, Wiener ZS, RNN ZS, calibration-aware linear FSU, and calibration-aware RNN FSU on M1/M2/H1 local test sessions.
