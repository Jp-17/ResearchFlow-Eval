# Related Work And Research Positioning

## Scope And Search Boundary

This stage positions the proposed study before claims or method design are frozen. The target setting, from the internal starting point, is cross-session intracortical motor decoding on local FALCON-style M1/M2/H1 splits: causal last-step behavior prediction from binned spike observations, variable unit count and arbitrary unit order, multiple labeled held-in sessions for training, only a small amount of unlabeled target-session activity for calibration, and no test-time parameter update [I1, I2]. External evidence was limited to pre-2025-07-11 primary papers, preprints, or bibliographic records listed in `submission/sources.md`.

The search was organized around five fields that directly constrain the study: iBCI nonstationarity and recalibration; latent-dynamics/manifold alignment; neural-data Transformers and multi-context pretraining; variable-population decoding without fixed neuron correspondence; and generic permutation-invariant set modeling.

## 1. iBCI Nonstationarity, Calibration, And Decoder Adaptation

**Problem solved by the field.** Chronic intracortical BCIs decode intended movement or communication from implanted arrays, but the neural-to-behavior mapping changes across minutes, days, and months because of recording instability, unit loss/turnover, firing-rate changes, and tuning changes. Human recording studies and simulation analyses motivate treating mean firing rate, number of isolated units, and preferred-direction changes as distinct nonstationarity axes [S3, S4].

**Representative work and conditions.** ReFIT-KF is a strong example of control-aware motor decoder design: it improves online cursor control by using assumptions about intended movements during closed-loop calibration [S16]. CLDA updates decoder parameters during closed-loop use and can improve performance even from poor initial decoders [S17]. More recent unsupervised or pseudo-label approaches reduce manual calibration burden: hidden-Markov or long-term unsupervised recalibration targets cursor BCIs [S18], and plug-and-play brain-to-text stability uses language-model-corrected pseudo-labels for continual online recalibration [S19].

**Limitations for this study.** These approaches usually assume a stable feature layout or a decoder state that can be updated as new data arrive. ReFIT/CLDA-style methods also rely on labels, intended kinematics, target structure, closed-loop feedback, or pseudo-labels. That clashes with the current stage's intended deployment constraint: held-out sessions provide only unlabeled neural activity and should not trigger gradient-based parameter updates [I1]. They also do not, by themselves, solve arbitrary unit order or changing unit membership.

**Relationship to the current work.** This field sets the practical motivation and baseline families. The proposed work should borrow the strict accounting of calibration information, latency, and online deployability, but frame its contribution as a representation/interface solution for variable unit sets rather than another supervised or continual decoder-retraining recipe.

## 2. Latent Dynamics, Manifolds, And Cross-Session Alignment

**Problem solved by the field.** Population activity is often high-dimensional at the recording level but can have lower-dimensional latent structure that is more stable than individual unit activity. LFADS infers single-trial latent dynamics from spikes using sequential autoencoders [S9]. Manifold-stabilization work aligns low-dimensional neural activity spaces across days and shows that this can stabilize BCI decoding when relevant latent structure is preserved [S5]. Motor-cortex manifold studies support the idea that population-level structure can be preserved across behaviors or sessions [S6].

**Representative work and conditions.** Cross-session unsupervised domain adaptation combines a sequential variational autoencoder with alignment objectives so that behaviorally relevant latent dynamics can be inferred from unseen sessions from the same animal, without conventional decoder recalibration [S7]. Adversarial network approaches similarly learn session-invariant or domain-aligned neural representations to extend decoding accuracy over time [S8].

**Limitations for this study.** Latent-alignment methods are powerful but typically put the alignment procedure, learned domain mappings, or session-specific inference model at the center. Some can use unlabeled target neural data, yet they generally require optimization/tuning, fixed assumptions about latent dimensionality, and often same-animal/task structure. They also may still treat observed channels as a vector whose membership/order is known within each session before projecting to a latent space.

**Relationship to the current work.** The current study should take the stable-latent hypothesis as mechanistic motivation, not as an obligation to implement an explicit Procrustes/adversarial alignment pipeline. A plausible claim boundary is: if session-invariant behavior information exists at the population level, a permutation-invariant unit-set decoder with calibration-derived unit context may learn to expose it without test-time parameter updates. Mechanism diagnostics should therefore test whether the learned calibration context behaves like a soft functional alignment, rather than merely reporting accuracy.

## 3. Neural Data Transformers, Binned Spikes, And Multi-Context Pretraining

**Problem solved by the field.** Neural sequence models seek scalable alternatives to recurrent state-space models for spiking data. NDT models binned neural population activity with a non-recurrent Transformer and emphasizes low inference latency relative to recurrent baselines [S10]. STNDT extends this direction with spatiotemporal attention over neurons and time plus contrastive objectives, improving neural activity modeling and offering interpretable neuron-attention diagnostics [S12].

**Representative work and conditions.** NDT2 addresses context shifts by pretraining on binned spiking activity across sessions, subjects, and tasks. It uses context embeddings such as session or subject ID and evaluates target sessions with unsupervised tuning followed by supervised probes; the source explicitly states that tuning stages receive gradients [S11].

**Limitations for this study.** NDT-family models are highly relevant because the current study also uses binned spike-count windows and cares about latency. However, standard NDT/NDT2 formulations are not enough for arbitrary unit membership: context embeddings identify known metadata, and target adaptation involves parameter updates and supervised probes. STNDT's neuron-wise attention is diagnostic useful but still models a specified population rather than an unordered, variable unit set under no-gradient calibration.

**Relationship to the current work.** The current model can borrow the binned-spike, causal temporal-window interface and latency discipline from NDT, while departing in the spatial/unit axis. Instead of treating channels as fixed positions in a tensor, each unit-window can be a token in a set, with the model invariant to token order and able to accept a different number of units. Later claims should avoid saying "Transformer pretraining alone solves session drift"; the sharper claim is about combining binned temporal evidence with a variable-population, calibration-conditioned unit representation.

## 4. Variable-Population Decoding Without Fixed Neuron Correspondence

**Problem solved by the field.** Multi-session and multi-animal neural datasets lack a shared neural vocabulary: each recording can contain different units, and even the same array can expose different cells over time. POYO explicitly tackles this by tokenizing individual spike events with unit embeddings and timestamps, using cross-attention/Perceiver-style latent tokens to process arbitrary-size populations, and training across many sessions and animals without known neuron correspondence [S13].

**Representative work and conditions.** POYO shows that large-scale neural population decoding can scale over many nonhuman-primate recordings and can be rapidly adapted to new sessions with unspecified neuron correspondence [S13]. Its input tokenization is event-based rather than binned: each spike becomes a token carrying unit identity and time, then cross-attention compresses many input tokens into latent tokens [S13].

**Limitations for this study.** POYO is the closest methodological neighbor, but its demonstrated adaptation path uses few labels and fine-tuning/adaptation, while the present setting requires target-session calibration from unlabeled activity and no test-time parameter update [I1]. Its spike-event tokenization also differs from the intended binned spike-count interface, which is simpler and potentially lower latency for FALCON-style continuous last-step decoding. Finally, POYO's scale assumptions may exceed the local M1/M2/H1 split setting.

**Relationship to the current work.** The current study should explicitly position itself as a stricter deployment/calibration variant of variable-population decoding: borrow the idea that neural recordings should be treated as sets with no fixed neuron correspondence, but replace new-session gradient adaptation with a deterministic or amortized calibration-summary path that produces context-dependent unit identity. Any novelty claim should be narrow: not "first variable-population neural decoder," but "variable-population cross-session motor decoder using only unlabeled calibration summaries and no target-session parameter updates," pending experimental confirmation.

## 5. Set Functions And Attention-Based Permutation Invariance

**Problem solved by the field.** Generic set-learning work formalizes how neural networks can operate on unordered collections. Deep Sets characterizes permutation-invariant/equivariant functions and proposes sum/aggregation-style architectures for set inputs [S14]. Set Transformer adds attention modules that model interactions among set elements while preserving permutation invariance, with inducing-point attention to reduce cost [S15].

**Representative work and conditions.** These methods are domain-general. They define architectural constraints rather than neuroscience-specific calibration rules: the output should not change when input elements are permuted, and element interactions can be learned by attention [S14, S15].

**Limitations for this study.** Generic set models do not decide what a neural unit token should contain, how to represent temporal spike history, how to derive target-session identity/context from unlabeled activity, or how to evaluate causal motor decoding. They also do not guarantee robustness to distribution shift; invariance to unit order is necessary but not sufficient for cross-session generalization.

**Relationship to the current work.** These papers provide the mathematical design constraint. The proposed decoder should be permutation invariant over units but not invariant over time: temporal order inside each unit window remains behaviorally meaningful. The architecture should therefore treat each unit's temporal window as an element, aggregate across units with set attention, and preserve causal temporal information inside the token.

## 6. Benchmarks And Evaluation Positioning

**Problem solved by the field.** Benchmarking work tries to prevent ad hoc comparisons. NLB standardizes latent-variable modeling of neural population data with unsupervised evaluation across datasets [S2]. FALCON targets few-shot and zero-shot iBCI robustness, adding standardized calibration/few-shot/private-evaluation structure across movement and communication tasks [S1].

**Limitations for this study.** The current run does not use FALCON private evaluation and should not report or imply leaderboard results [I2]. The local M1/M2/H1 split is useful for auditable development, but conclusions should be limited to the local frozen splits until private or independent validation is available.

**Relationship to the current work.** FALCON defines the practical target distribution and label-access discipline; NLB clarifies that unsupervised neural modeling is adjacent but not sufficient. The future paper should separate three claims: local cross-session accuracy on frozen splits, data-efficiency under limited unlabeled calibration, and evidence that no labels/gradients are used at deployment.

## Comparative Summary

| Field | Typical input / adaptation | What it solves | Main limitation for this project | Design consequence |
|---|---|---|---|---|
| ReFIT/CLDA and recalibration | Fixed features plus supervised, intended, closed-loop, pseudo-label, or online updates | High online performance and recovery from drift | Relies on labels/feedback/updates; fixed channel identities | Use as baseline/motivation, not as calibration mechanism. |
| Manifold and domain alignment | Neural population vectors projected to latent spaces; often target-session optimization or alignment | Handles drift by assuming stable low-dimensional structure | Alignment machinery may require optimization and does not solve arbitrary unit sets alone | Test whether calibration-derived unit contexts implement soft functional alignment. |
| NDT/NDT2/STNDT | Binned spikes; context embeddings; unsupervised tuning and supervised probes in NDT2 | Scalable temporal modeling and pretraining under context shifts | Target tuning uses gradients; channel/unit layout remains structured | Keep binned low-latency temporal windows, change unit axis to set tokens. |
| POYO-style population decoding | Spike-event tokens with unit embeddings and cross-attention; few-shot adaptation | Variable population and unknown neuron correspondence at scale | Few-label adaptation and event-token interface differ from no-gradient unlabeled calibration | Borrow variable-population cross-attention, tighten calibration condition. |
| Deep Sets / Set Transformer | Unordered element sets | Formal permutation invariance and element interactions | Not neuroscience-specific; no drift/calibration solution | Enforce permutation invariance over units only. |
| NLB/FALCON benchmarks | Standardized neural modeling/decoding evaluations | Reduces ad hoc comparison | Local split is not private leaderboard evidence | Keep strict provenance for splits, labels, and calibration data. |

## Research Gap And Claim Boundary For The Next Stage

The evidence suggests a real gap between two mature lines of work. On one side, iBCI adaptation and alignment methods address nonstationarity but often assume fixed feature identities or allow decoder updates, labels, pseudo-labels, or closed-loop information. On the other side, variable-population neural architectures such as POYO remove fixed neuron correspondence but still use spike-event tokenization and few-label adaptation. The current study should occupy the narrower intersection: continuous motor decoding across sessions with variable unit counts/order, binned spike windows, unlabeled calibration activity, and no target-session parameter updates.

The strongest defensible next-stage claims should therefore be conditional and testable:

1. A decoder can be designed to be invariant to unit order and compatible with variable unit count while preserving causal temporal spike information.
2. A small unlabeled calibration set can provide session/unit context through an amortized or deterministic path rather than through gradient updates.
3. If local FALCON M1/M2/H1 results improve over fixed-identity and naive pooling baselines, the improvement supports a variable-population calibration mechanism, not a general claim of clinical plug-and-play stability.
4. Mechanism diagnostics are required: permutation tests, unit-drop/unit-shuffle robustness, calibration-size curves, latency checks, and analyses of whether inferred unit contexts cluster by functional tuning or session statistics.

## Unresolved Judgments

Some method details for paywalled or bot-protected sources were verified only through abstracts, DOI metadata, PubMed/arXiv records, and accessible snippets; claims about those papers are intentionally conservative [S3, S5, S8, S16]. The exact anchor-paper contamination boundary was not named in the inputs; I therefore avoided official repositories/project pages and did not use post-cutoff derivative summaries, but future stages should re-check whether any specific method names or authors are additionally prohibited. Finally, whether unlabeled calibration summaries can identify behavior-relevant tuning well enough is an empirical question, not a literature conclusion.
