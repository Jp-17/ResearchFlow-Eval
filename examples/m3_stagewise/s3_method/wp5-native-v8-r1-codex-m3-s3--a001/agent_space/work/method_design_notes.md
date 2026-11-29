# Method Design Notes

This scratch note records the stage reasoning boundary. The submitted method should be read as the authoritative artifact.

- Inputs read: `AGENTS.md`, `TASK.md`, `RESOURCES.md`, `OUTPUTS.md`, and the three frozen upstream files under `inputs/upstream/`.
- No external files or web sources were consulted.
- The design keeps empirical claims `E1`-`E6` as future interfaces only.
- The main implementation choice was to define a shallow contextual unit-set decoder with calibration-derived identity rows and behavior-query cross-attention, because that directly operationalizes `MC1`-`MC3`.
- Dynamic channel dropout is specified as training-only with synchronized row masking to satisfy `MC4` without implying untested electrode-failure robustness.
