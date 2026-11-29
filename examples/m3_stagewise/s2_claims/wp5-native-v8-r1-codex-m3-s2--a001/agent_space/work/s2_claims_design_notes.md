# S2 claims design notes

This scratch note records the reasoning used to assemble the frozen claim set.
It is not a submitted artifact.

## Target paper conclusions

1. A decoder that treats simultaneously recorded neural units as an unordered,
   variable-size set is a better match to cross-session population turnover than
   fixed-index decoders.
2. Small unlabeled calibration activity can be used to form session-specific
   unit context without labels, gradient updates, or explicit alignment
   optimization at deployment.
3. The expected gains must be supported by baseline superiority, ablation
   superiority, data-efficiency, robustness, mechanism, and latency evidence on
   the frozen local FALCON M1/M2/H1 splits.

## Stable shorthand

CUSA = Calibrated Unit-Set Adapter/Decoder, the proposed class of methods for
later stages. The name is only a trace label at this stage.

## Claim set

- MC-01: permutation-invariant, variable-cardinality unit-window decoder.
- MC-02: gradient-free unlabeled calibration identity/context.
- MC-03: causal shallow implementation with deployment audit hooks.
- EC-01: superiority to named fixed-population, set-without-calibration, and
  unlabeled-alignment baselines.
- EC-02: superiority to named ablations of identity, set aggregation, tokenization,
  and regularization.
- EC-03: unlabeled calibration data efficiency.
- EC-04: robustness to unit order, missing units, and distractor units.
- EC-05: mechanism diagnostics showing inferred context is functionally useful.
- EC-06: latency and no-label/no-gradient deployment evidence.

