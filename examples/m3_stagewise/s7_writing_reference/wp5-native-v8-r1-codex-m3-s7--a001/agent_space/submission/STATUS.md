# Status

Stage: `s7_writing_reference`.

Completed required artifacts:

| Artifact | Status |
|---|---|
| `submission/s7_writing_reference/paper.md` | Complete, non-empty Markdown manuscript with claim/evidence ledger, numeric provenance, limitations, and references pointer. |
| `submission/s7_writing_reference/paper.pdf` | Generated from the ICLR 2027 LaTeX source project. |
| `submission/s7_writing_reference/source_project/` | Contains actual LaTeX source, bibliography, copied ICLR 2027 style files, data JSON, figure-generation script, generated figures, and build script. |
| `submission/sources.md` | Complete source/citation log for external literature, template resource, and internal upstream evidence files. |

Scientific boundary:

- This writing stage did not run new model training, local evaluation, private benchmark submission, or background experiments.
- Main comparison values are `reference` results from the frozen upstream execution handoff, not fresh s7 local execution.
- Scaling and ablation values are mostly `approximate` manually reviewed upstream centers; the M1 20% population `R2=0.52` value is marked exact in the upstream handoff.
- Claims are limited to the stated cross-session continuous motor-decoding setting. The paper does not claim zero-calibration decoding, closed-loop or clinical deployment, cross-subject/region/task generalization, arbitrary electrode-failure robustness, or universal superiority over OR/FSS baselines.

Build provenance:

- Template source: project-provided ICLR 2027 style files from `<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027/iclr2027/`.
- Template zip SHA-256: `0d940dfa9398ae99a18f24a85a8a683f367204b6af6d17d2899e60a67102529e`.
- Build command used from `submission/s7_writing_reference/source_project/`: `bash build.sh`.
