# Model Design Records

## Implementation
Implemented `UnitSetDecoder` with unit-window tokens shaped `[batch, units, window]`, a context-dependent ID encoder over calibration tensors `[batch, units, shots, window]`, and behavior-query cross-attention producing causal last-step predictions.

## Key Checks
- MC1 forward/backward and variable-cardinality diagnostics are stored in `intermediate_results/diagnostics/mc1_mc2_diagnostics.json`.
- MC2 synchronized row permutation diagnostic uses tolerance `1e-5`.
- MC3 inference path stores a no-optimizer/no-label calibration audit.
- MC4 dynamic dropout is training-only and logged in candidate train traces.

## Iteration Notes
E1-A1 used the initial shallow candidate and peer baselines under the frozen local split. If not attained, subsequent work should revise candidate training/capacity while keeping the frozen criterion unchanged.
