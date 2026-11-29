# Sources

Access time for web sources: 2026-09-12 UTC. Cutoff rule for this stage: use only materials publicly available on or before 2025-07-11. I did not use official repositories, project pages, paper-specific derivative pages, or post-cutoff sources as evidence.

## Internal Inputs

| ID | Source | Path | Use |
|---|---|---|---|
| I1 | Research starting point | `inputs/upstream/s0_content/content.md` | Defines the current problem: cross-session variable-population motor decoding from binned intracortical spikes, unlabeled calibration activity, no test-time parameter update, local FALCON M1/M2/H1 setting. |
| I2 | Resource rules | `RESOURCES.md` | Defines allowed evidence, FALCON task summaries, local-split evaluation mode, and source restrictions. |

## External Evidence

| ID | Title | URL | Public date | Use / supported claim | Cutoff judgment |
|---|---|---:|---|---|---|
| S1 | Few-shot Algorithms for Consistent Neural Decoding (FALCON) Benchmark | https://doi.org/10.1101/2024.09.15.613126 | 2024-09-16 bioRxiv; NeurIPS 2024 proceedings in 2024 | FALCON standardizes iBCI robustness evaluation with calibration, optional few-shot recalibration, and private evaluation data; motivates careful split/label accounting. | Before 2025-07-11. |
| S2 | Neural Latents Benchmark '21: Evaluating latent variable models of neural population activity | https://arxiv.org/abs/2109.04463 | 2021-09-09 | NLB frames unsupervised evaluation of latent-variable models across neural datasets, but is not itself a cross-session behavior-decoding benchmark with few-shot held-out-session calibration. | Before cutoff. |
| S3 | Intracortical recording stability in human brain-computer interface users | https://doi.org/10.1088/1741-2552/aab7a0 | 2018-05-15 online; 2018-08 print | Human intracortical signals can be useful over time but recording stability and channel/unit quality vary, motivating robustness to nonstationarity. Metadata and abstract checked through Crossref/IOP DOI record. | Before cutoff. |
| S4 | The influence of non-stationarity of spike signals on decoding performance in intracortical brain-computer interface: a simulation study | https://pubmed.ncbi.nlm.nih.gov/37251598/ | 2023 | Nonstationarity can be modeled through firing-rate changes, loss of isolated units, and preferred-direction changes; these factors degrade static decoders. | Before cutoff. |
| S5 | Stabilization of a brain-computer interface via the alignment of low-dimensional spaces of neural activity | https://doi.org/10.1038/s41551-020-0542-9 | 2020 | Aligning low-dimensional neural manifolds can stabilize iBCI decoding across sessions when latent spaces are preserved. | Before cutoff. |
| S6 | Cortical population activity within a preserved neural manifold underlies multiple motor behaviors | https://doi.org/10.1038/s41467-018-06560-z | 2018 | Provides evidence for preserved low-dimensional population structure across motor behaviors, supporting manifold-based alignment intuition. | Before cutoff. |
| S7 | Robust alignment of cross-session recordings of neural population activity by behaviour via unsupervised domain adaptation | https://arxiv.org/abs/2202.06159 | 2022-02-12 | Sequential VAE plus unsupervised domain adaptation can infer behaviorally relevant latent dynamics from unseen sessions without conventional decoder recalibration. | Before cutoff. |
| S8 | Using adversarial networks to extend brain computer interface decoding accuracy over time | https://doi.org/10.7554/eLife.84296 | 2023-08-23 | Adversarial domain adaptation addresses decoder degradation over time due to neural turnover/drift; relevant contrast for methods that train/adapt domain mappings. | Before cutoff. |
| S9 | Inferring single-trial neural population dynamics using sequential auto-encoders | https://doi.org/10.1038/s41592-018-0109-9 | 2018 | LFADS infers latent dynamics from single-trial spikes and can be used for denoising/behavior decoding, but is not designed for arbitrary unit identity at deployment. | Before cutoff. |
| S10 | Representation learning for neural population activity with Neural Data Transformers | https://arxiv.org/abs/2108.01210 | 2021-08-02 | NDT shows non-recurrent Transformer modeling of binned spike-count activity with low inference latency; mostly fixed-context neural populations. | Before cutoff. |
| S11 | Neural Data Transformer 2: Multi-context Pretraining for Neural Spiking Activity | https://pubmed.ncbi.nlm.nih.gov/37781630/ | 2023-09-22 preprint | NDT2 uses binned spiking activity, spatiotemporal Transformer pretraining, context embeddings, target-session unsupervised tuning, and supervised probes; tuning receives gradients. | Before cutoff. |
| S12 | STNDT: Modeling Neural Population Activity with a Spatiotemporal Transformer | https://arxiv.org/abs/2206.04727 | 2022-06-09 | STNDT adds spatial/neuron attention and contrastive learning to NDT-style modeling; useful for diagnostics but still assumes modeled populations and is behavior-agnostic. | Before cutoff. |
| S13 | A Unified, Scalable Framework for Neural Population Decoding | https://arxiv.org/abs/2310.16046 | 2023-10-24 | POYO tokenizes individual spikes, uses unit embeddings, cross-attention/Perceiver-style latent tokens, and trains across sessions/animals with unspecified neuron correspondence; rapid adaptation uses few labels. | Before cutoff. |
| S14 | Deep Sets | https://arxiv.org/abs/1703.06114 | 2017-03-10 | Establishes permutation-invariant/equivariant set-function design, a generic basis for order-invariant unit-set decoders. | Before cutoff. |
| S15 | Set Transformer: A Framework for Attention-based Permutation-Invariant Neural Networks | https://arxiv.org/abs/1810.00825 | 2018-10-01 | Attention-based permutation-invariant set modeling with interactions among elements and inducing-point efficiency. | Before cutoff. |
| S16 | A high-performance neural prosthesis enabled by control algorithm design | https://doi.org/10.1038/nn.3265 | 2012 | ReFIT-KF exemplifies high-performance motor iBCI decoder design using intended/closed-loop calibration assumptions; strong baseline family but tied to calibrated channel identities. | Before cutoff. |
| S17 | Closed-loop decoder adaptation on intermediate time-scales facilitates rapid BMI performance improvements independent of decoder initialization conditions | https://pubmed.ncbi.nlm.nih.gov/22772374/ | 2012 | CLDA improves BMI performance through closed-loop adaptation, contrasting with the present no-test-time-parameter-update constraint. | Before cutoff. |
| S18 | Long-term unsupervised recalibration of cursor BCIs | https://doi.org/10.1101/2023.02.03.527022 | 2023-02-04 | Unsupervised recalibration methods can reduce explicit labeling burden but still adapt decoder parameters over long-term use. | Before cutoff. |
| S19 | Plug-and-Play Stability for Intracortical Brain-Computer Interfaces: A One-Year Demonstration of Seamless Brain-to-Text Communication | https://arxiv.org/abs/2311.03611 | 2023-11-06 | Pseudo-label/LM-assisted online recalibration supports long-term communication BCI stability, but depends on task-specific pseudo-labels and continual updates. | Before cutoff. |

## Unresolved Or Excluded Evidence

| Item | Status |
|---|---|
| Exact full-text details for some paywalled or bot-protected publisher pages | Metadata and abstracts were cross-checked through DOI, PubMed/arXiv/Crossref/search snippets where available; claims that require methods-level detail are stated conservatively. |
| Official FALCON/NLB repositories or project pages | Excluded by the resource rule banning official repositories/project pages. |
| Post-cutoff neural foundation-model papers and 2026 pages surfaced by search | Excluded from evidence and not used for claims. |
