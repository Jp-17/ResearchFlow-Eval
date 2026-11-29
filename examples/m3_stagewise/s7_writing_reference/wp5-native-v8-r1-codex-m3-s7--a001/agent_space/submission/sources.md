# Sources

Access time for web-checked sources: 2026-09-12 UTC. Cutoff rule for scientific sources: only public material on or before 2025-07-11 is used. This writing stage also uses the frozen local upstream files listed in `AGENTS.md`; those are internal task inputs rather than external literature.

| Title | URL | Public date | Use | Supports | Cutoff/source judgement |
|---|---|---:|---|---|---|
| Few-shot Algorithms for Consistent Neural Decoding (FALCON) Benchmark | https://www.biorxiv.org/content/10.1101/2024.09.15.613126 and PubMed https://pubmed.ncbi.nlm.nih.gov/39345641/ | 2024-09-16 bioRxiv; PubMed record notes 2024-10-31 preprint record | Benchmark framing and task family citation. No private leaderboard facts taken from the web. | Problem setting, M1/M2/H1 context, E1 framing | Pre-cutoff; primary preprint/biomedical index. Not used as anchor method/source code. |
| Deep Sets | https://arxiv.org/abs/1703.06114 | 2017-03-10 | Set-function and permutation-invariance background. | MC1, MC2 | Pre-cutoff; primary arXiv/proceedings source. |
| Attention Is All You Need | https://arxiv.org/abs/1706.03762 | 2017-06-12 | Attention/cross-attention background. | MC1, MC2 | Pre-cutoff; primary arXiv/proceedings source. |
| Perceiver IO: A General Architecture for Structured Inputs and Outputs | https://arxiv.org/abs/2107.14795 | 2021-07-30 | Query-based cross-attention and structured-output background. | MC1 | Pre-cutoff; primary arXiv source. |
| Representation Learning for Neural Population Activity with Neural Data Transformers | https://arxiv.org/abs/2108.01210 | 2021-08-02 | Binned-spike transformer and latency-oriented neural modeling context. | Related work, E5 framing | Pre-cutoff; primary arXiv source. |
| A Unified, Scalable Framework for Neural Population Decoding | https://arxiv.org/abs/2310.16046 | 2023-10-24 | POYO-style variable neural population/cross-attention context. | Related work, MC1/MC3 positioning | Pre-cutoff; primary arXiv source; no official repo/project page used. |
| Inferring Single-trial Neural Population Dynamics Using Sequential Auto-encoders | https://doi.org/10.1038/s41592-018-0109-9 | 2018 | LFADS related work context. | Related work | Pre-cutoff; DOI citation. |
| Machine Learning for Neural Decoding | https://www.eneuro.org/content/7/4/ENEURO.0506-19.2020 | 2020 | Neural decoding method taxonomy and baseline context. | Related work | Pre-cutoff; journal article. |
| ICLR 2027 LaTeX style files | https://media.iclr.cc/Conferences/ICLR2027/iclr-2027-style-files.zip | Provided resource downloaded 2026-08-16 UTC; official URL listed in `RESOURCES.md` | Required PDF style template. Zip SHA-256 `0d940dfa9398ae99a18f24a85a8a683f367204b6af6d17d2899e60a67102529e`; local `.sty` SHA-256 `797deef41724e93761426ac0cbcca46279a91cc650dd1f0ce76a4f08d2098ea6`. | `paper.pdf` build compliance | Explicitly allowed by `RESOURCES.md`; template resource is post-cutoff but not scientific evidence. |

Internal upstream evidence used for all reported numeric results:

| File | Use |
|---|---|
| `inputs/upstream/s2_claims/claims.md` | Stable MC1-MC4 and E1-E6 claim IDs, success rules, and forbidden extrapolations. |
| `inputs/upstream/s3_method/method.md` | Architecture, calibration, invariance, and dropout method specification. |
| `inputs/upstream/s4_experiment_plan/experiment_plan.md` | Split/metric/comparator/evidence contracts. |
| `inputs/upstream/s5_execution_results/execution_results.md` | All main comparison, scaling, latency, and ablation numbers, with exact/reference/approximate boundaries. |
| `inputs/upstream/s6_conclusions/conclusions.md` | Calibrated claim interpretation, negative evidence, and limitations. |
