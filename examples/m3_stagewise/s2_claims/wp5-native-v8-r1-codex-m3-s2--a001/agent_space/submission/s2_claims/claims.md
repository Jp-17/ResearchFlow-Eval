# Core Research Claims and Evidence Requirements

## Stage Scope

This document freezes the claims that later method, experiment-plan, and
execution stages must try to support. The proposed method class is referred to
as **CUSA**: a calibrated unit-set decoder for cross-session continuous motor
decoding. CUSA is a stable trace label, not an asserted result.

All empirical claims are prospective. Later stages may add implementation
details, but must not weaken the success rules, remove required comparisons,
change primary metrics, or reinterpret failed claims as successes after seeing
results.

## Target Paper Conclusions

| Conclusion ID | Desired final conclusion | Claims needed to support it |
|---|---|---|
| PC-01 | Cross-session motor decoding benefits from representing simultaneously recorded units as an unordered, variable-size population rather than a fixed indexed vector. | MC-01, EC-01, EC-02, EC-04 |
| PC-02 | Small unlabeled calibration activity can provide useful session-specific unit context without held-out labels, test-time gradient updates, or explicit alignment optimization. | MC-02, EC-01, EC-02, EC-03, EC-05, EC-06 |
| PC-03 | The resulting approach is practically relevant for local FALCON-style multi-session M1/M2/H1 decoding because gains persist under data scarcity, population perturbation, and causal low-latency constraints. | MC-03, EC-03, EC-04, EC-06 |
| PC-04 | The evidence is bounded: success would support task-level cross-session generalization on frozen local splits, not private leaderboard superiority, clinical deployment, cross-subject transfer, or closed-loop control. | Boundaries in all claims |

## Shared Definitions Frozen for Later Stages

| Term | Frozen meaning |
|---|---|
| Dataset scope | Frozen local train/validation/test splits derived from public held-in FALCON M1, M2, and H1 multi-session intracortical motor-decoding data. |
| Test-time information | Held-out-session neural activity may be used only as unlabeled calibration input. No held-out behavior labels may enter calibration, model selection, early stopping, hyperparameter choice, or diagnostics used for deployment. |
| Primary prediction metric | Session-level behavior decoding score: coefficient of determination, `R2`, computed per behavior dimension on causal last-step predictions, then averaged over dimensions within a session. |
| Primary aggregation | Macro-average over held-out sessions within each task, then macro-average over M1/M2/H1 for cross-task summaries. Paired comparisons are computed at the held-out-session level. |
| Statistical rule | Use paired bootstrap over held-out sessions unless later split cardinality makes this impossible; if impossible, use exact paired session differences and mark the inferential limitation. A superiority claim succeeds only if the 95% paired confidence interval for the required difference is strictly above zero and the effect-size threshold is met. |
| Calibration sizes | Empirical data-efficiency curves must include zero calibration and the following unlabeled held-out calibration budgets when available in the frozen split: 1, 2, 4, 8, 16, and all public calibration trials. If a task lacks trial structure, use matched contiguous neural windows with the same total duration ordering and document the conversion. |
| Named baseline classes | `FixedLinear`: ridge/Kalman-style fixed-population linear decoder; `FixedRNN`: GRU/LSTM fixed-population sequence decoder; `FixedNDT`: transformer/NDT-style fixed-population binned-spike decoder; `SetNoCal`: set/cross-attention decoder without held-out calibration identity; `UnlabeledLinearAlign`: unlabeled distribution alignment followed by a fixed-population decoder. |
| Named ablations | `NoCalID`, `MeanStatsID`, `AbsoluteIndexID`, `DeepSetsPool`, `NoUnitDrop`, `TemporalToken`, and `GradTuneID` as defined in EC-02. |

## Dependency Trace

| Claim ID | Type | Direct dependencies | Downstream experiment direction |
|---|---|---|---|
| MC-01 | Method innovation | PC-01; related-work gap on fixed population view | Interface/property tests; EXP-PROP-01; EXP-ROB-01 |
| MC-02 | Method innovation | MC-01; PC-02; gap on label/update-heavy alignment | Calibration leakage audit; EXP-PROP-02; EXP-MECH-01 |
| MC-03 | Method innovation | MC-01, MC-02; PC-03 | Causality and latency audit; EXP-LAT-01 |
| EC-01 | Empirical | MC-01, MC-02, MC-03 | Baseline comparison; EXP-BAS-01 |
| EC-02 | Empirical | MC-01, MC-02 | Ablation comparison; EXP-ABL-01 |
| EC-03 | Empirical | MC-02 | Calibration scaling; EXP-SCALE-01 |
| EC-04 | Empirical | MC-01, MC-03 | Population perturbation and permutation robustness; EXP-ROB-01 |
| EC-05 | Empirical | MC-02, EC-02 | Identity/context mechanism diagnostics; EXP-MECH-01 |
| EC-06 | Empirical | MC-02, MC-03 | Deployment audit; EXP-LAT-01 |

## Method Innovation Claims

### MC-01: Unit-Set Decoding Supports Unordered and Variable-Cardinality Populations

**Statement.** CUSA introduces a causal decoder whose input population is a set
of neural-unit temporal windows. The decoded behavior must be invariant to unit
order and valid for different unit counts, instead of relying on a fixed channel
or unit index.

**Serves conclusion.** PC-01 and PC-03.

**Applicable scope.** Binned intracortical spike activity for FALCON M1, M2,
and H1 local splits; causal last-step continuous behavior decoding. It applies
to within-task cross-session transfer, not cross-brain-region or cross-subject
generalization.

**Corresponding method direction.** Shared unit-window encoder, unit mask,
permutation-equivariant per-unit representations, and permutation-invariant
behavior aggregation such as cross-attention from behavior queries to unit
tokens.

**Completion standard.**

| Requirement | Frozen test or evidence |
|---|---|
| Interface | The model forward path must accept `(batch, units, time_bins, features)`, a unit mask, and optional calibration context without requiring a fixed unit count or absolute unit index. |
| Permutation property | For at least 20 random unit permutations per held-out validation session, permuting unit windows, masks, and unit contexts together must change predictions by mean absolute error `< 1e-5` after accounting for floating point nondeterminism. |
| Variable-cardinality property | The same checkpoint must run without shape-specific reinitialization on every held-out session unit count in M1/M2/H1 and on validation-time unit subsamples of 50%, 75%, and 100% observed units. |
| Implementation audit | No learned parameter may be indexed directly by held-out-session unit identity. Any learned query or embedding must be session-agnostic or generated from allowed calibration activity. |
| Diagnostic evidence | Report property-test pass/fail, maximum prediction difference under permutation, supported unit-count range, and failure examples if any property fails. |

**Feasibility and limitations.** This claim is feasible as an architectural and
property-test claim. It does not by itself imply high decoding accuracy, useful
identity inference, or robustness to severe loss of informative units.

**Alternative explanations to rule out later.** Empirical gains could come from
parameter count, regularization, or temporal modeling rather than set structure;
EC-02 and EC-04 are required to address this.

**Forbidden extrapolation.** Passing MC-01 does not establish biological
identity tracking, cross-subject transfer, or private benchmark performance.

### MC-02: Unlabeled Calibration Produces Gradient-Free Session-Specific Unit Context

**Statement.** CUSA uses a small amount of held-out-session unlabeled neural
activity to compute unit-specific context or identity features with frozen model
parameters, enabling adaptation without behavior labels, gradient updates, or
explicit test-time alignment optimization.

**Serves conclusion.** PC-02 and PC-03.

**Applicable scope.** Held-out sessions in local FALCON M1/M2/H1 where public
calibration neural activity is available. The claim concerns neural-only
calibration and does not cover supervised recalibration.

**Corresponding method direction.** A deterministic or amortized
`fit_calibration(X_cal, mask) -> unit_context` routine using spike statistics,
learned calibration encoders, or self-supervised summaries; a frozen
`decode(X_trial, unit_context, mask)` routine for behavior prediction.

**Completion standard.**

| Requirement | Frozen test or evidence |
|---|---|
| Interface separation | Later code must expose calibration and decoding steps separately, with logged input tensors and label-access mode. |
| No-label audit | Calibration inputs must contain only neural activity and masks. Behavior labels from held-out validation/test sessions must be absent from calibration, normalization fitting, hyperparameter choice, and checkpoint selection. |
| No-gradient audit | During held-out calibration and evaluation, all trainable parameters must have `requires_grad=False` or equivalent, optimizer steps must be zero, and checkpoint hashes must remain unchanged before and after calibration. |
| No explicit alignment optimizer | The held-out routine must not solve a per-session CCA/regression/GAN/diffusion/gradient alignment objective against labels or held-out behavior. Neural-only deterministic summaries or amortized encoders are allowed. |
| Diagnostic evidence | Report calibration budget, wall-clock calibration time, number of updated parameters, checkpoint hash before/after, and label-access audit for each task. |

**Feasibility and limitations.** This is feasible as an interface and audit
claim. It may fail empirically if unlabeled activity does not identify useful
unit context under the local splits.

**Alternative explanations to rule out later.** Gains could arise from simple
firing-rate normalization rather than learned context; EC-02 and EC-05 require
`MeanStatsID` and calibration-shuffle controls.

**Forbidden extrapolation.** This claim does not show that calibration is
clinically acceptable, stable over months, or sufficient without any daily
activity recording.

### MC-03: CUSA Preserves Causal Low-Latency Decoding While Exposing Deployment Audits

**Statement.** CUSA can be implemented as a shallow causal decoder whose
calibration and inference pathways are auditable for latency, causal context,
label access, and parameter immutability.

**Serves conclusion.** PC-03.

**Applicable scope.** Offline local-split evaluation with causal last-step
prediction. This is a deployment-relevance claim, not a closed-loop clinical
claim.

**Corresponding method direction.** Shallow unit-window processing, bounded
temporal context, small number of attention/aggregation blocks, cached
calibration context, and audit logs generated during evaluation.

**Completion standard.**

| Requirement | Frozen test or evidence |
|---|---|
| Causality | Prediction at time `t` may use only spikes up to `t`; automated tests must perturb future bins and show predictions at `t` are unchanged by mean absolute difference `< 1e-5`. |
| Cached calibration | Unit context must be computable once per held-out session and reused without per-bin optimization. |
| Latency measurability | Later evaluation must report p50, p95, and maximum per-bin inference latency for each task/session on the declared CPU or visible accelerator environment. |
| Audit record | Each run must log software version, device, batch size, unit count, temporal window length, calibration cache status, and number of trainable parameter updates during evaluation. |

**Feasibility and limitations.** This claim is mainly engineering-verifiable.
It does not require meeting a clinical hardware standard, only the empirical
latency threshold in EC-06.

**Alternative explanations to rule out later.** Fast inference could be
achieved by an inaccurate trivial model; EC-01 and EC-06 jointly require
accuracy and latency evidence.

**Forbidden extrapolation.** Offline low latency does not establish stable
closed-loop BCI performance.

## Empirical Claims

### EC-01: CUSA Outperforms Named Cross-Session Baselines on Local FALCON Splits

**Statement.** On held-out sessions from local FALCON M1, M2, and H1 splits,
CUSA with unlabeled calibration achieves better continuous behavior decoding
than fixed-population decoders, a set decoder without calibration identity, and
an unlabeled linear-alignment baseline.

**Serves conclusion.** PC-01, PC-02, and PC-03.

**Applicable scope.** Local split held-out sessions only; not private FALCON
evaluation.

**Corresponding experiment.** EXP-BAS-01.

**Completion standard.**

| Item | Frozen requirement |
|---|---|
| Datasets/splits | M1, M2, and H1 frozen local train/validation/test splits. Model selection uses validation only; final claim is evaluated once on local test. |
| Primary metric | Session-level mean `R2`, dimension-averaged, macro-aggregated by task and across tasks. |
| Required baselines | `FixedLinear`, `FixedRNN`, `FixedNDT`, `SetNoCal`, and `UnlabeledLinearAlign`. |
| Calibration mode | CUSA and allowed calibration-aware baselines use the same unlabeled calibration budget, with no held-out labels. Fixed baselines receive the strongest fair fixed-population handling available in later implementation, such as train-union masking/zero-fill or documented matched-unit mapping when available. |
| Success rule | CUSA must exceed the best required baseline by at least `+0.03` absolute macro-average `R2` across tasks, with 95% paired CI above zero over held-out sessions. It must also beat the best baseline on at least two of three tasks and must not trail the best baseline by more than `0.02` absolute `R2` on the remaining task. |
| Required evidence | Table of task/session scores, paired differences, confidence intervals, calibration budgets, and exact baseline implementations. |

**Feasibility and limitations.** This is a strong claim and may be unresolved if
some baselines cannot be implemented faithfully under local resources. Any such
failure must be recorded before evaluation and the claim marked unresolved, not
silently relaxed.

**Alternative explanations.** Parameter count or training compute could explain
improvement; later reporting must include parameter counts, training budgets,
and, where feasible, size-matched baselines.

**Forbidden extrapolation.** Success does not imply superiority on private
leaderboards, other motor tasks, or sessions outside the local split protocol.

### EC-02: The Full Method Outperforms Named Ablations

**Statement.** CUSA's full combination of unit-set processing, unlabeled
context-dependent identity, unit-window tokenization, and population
regularization is necessary for its cross-session performance; removing these
components degrades decoding.

**Serves conclusion.** PC-01 and PC-02.

**Applicable scope.** Local FALCON M1/M2/H1 validation and test splits.

**Corresponding experiment.** EXP-ABL-01.

**Completion standard.**

| Item | Frozen requirement |
|---|---|
| Required ablations | `NoCalID`: remove held-out calibration context; `MeanStatsID`: replace learned/amortized context with per-unit firing-rate and variance summaries only; `AbsoluteIndexID`: use fixed unit-index embeddings where shape permits; `DeepSetsPool`: replace attention aggregation with shared unit encoder plus mean pooling; `NoUnitDrop`: remove dynamic unit dropout/subsampling regularization if used by CUSA; `TemporalToken`: tokenize time bins/patches rather than unit windows while keeping comparable capacity. |
| Metric/aggregation | Same primary `R2` and macro aggregation as EC-01. |
| Fairness controls | Ablations must share training data, label access, calibration budget, optimizer class, early-stopping rule, and comparable parameter count whenever structurally possible. Deviations are logged. |
| Success rule | Full CUSA must beat every required ablation by positive paired 95% CI over held-out sessions and must improve over the strongest ablation by at least `+0.02` absolute macro-average `R2`. At least three ablations, including `NoCalID` and one aggregation/tokenization ablation, must show an effect of at least `+0.03` absolute macro-average `R2`. |
| Required evidence | Ablation table, paired differences, parameter counts, and a short explanation of any ablation that is infeasible for a task. |

**Feasibility and limitations.** If `NoUnitDrop` is irrelevant because the final
method does not use dynamic unit dropout, the ablation must be replaced by the
closest regularization removal that targets population variability and the
change must be justified before results are inspected.

**Alternative explanations.** A single component could dominate the gains;
component-wise and strongest-ablation comparisons are required to avoid
claiming unnecessary mechanisms.

**Forbidden extrapolation.** Success establishes necessity within the tested
method family, not universal optimality of the architecture.

### EC-03: CUSA Is Data-Efficient With Small Unlabeled Calibration Budgets

**Statement.** CUSA reaches most of its calibrated performance with a small
number of unlabeled held-out calibration trials/windows, supporting practical
few-shot adaptation without supervised recalibration.

**Serves conclusion.** PC-02 and PC-03.

**Applicable scope.** Held-out sessions in local FALCON M1/M2/H1 where
calibration neural activity can be subsampled.

**Corresponding experiment.** EXP-SCALE-01.

**Completion standard.**

| Item | Frozen requirement |
|---|---|
| Calibration budgets | `K = 0, 1, 2, 4, 8, 16, all` unlabeled calibration trials, or matched contiguous windows if trials are unavailable. |
| Baselines for scaling | CUSA, `SetNoCal`, `MeanStatsID`, and the best fixed-population baseline from EC-01. |
| Metric/aggregation | Same primary `R2`; additionally report performance as a percentage of each method's `all`-calibration score. |
| Success rule | By `K=8`, CUSA must reach at least 90% of its own `all`-calibration macro-average `R2` on M1 and M2, at least 85% on H1, and outperform `SetNoCal` and `MeanStatsID` at `K=8` with paired 95% CI above zero. Across all tasks, the slope from `K=0` to `K=8` must be positive and larger than `MeanStatsID` by paired CI above zero. |
| Required evidence | Calibration curves per task, session-level paired differences, random seeds or deterministic subsampling rule, and label-access audit. |

**Feasibility and limitations.** H1 may be noisier or have fewer calibration
examples; the threshold is lower but still fixed. Failure must be reported as
evidence against the data-efficiency conclusion.

**Alternative explanations.** Improvements might come from more stable
normalization rather than identity inference; comparison to `MeanStatsID` is
required.

**Forbidden extrapolation.** Success does not show zero-calibration transfer or
that arbitrarily small calibration recordings are sufficient.

### EC-04: CUSA Is Robust to Unit Ordering, Missing Units, and Distractor Units

**Statement.** CUSA maintains decoding performance under realistic population
perturbations better than fixed-index and calibration-free alternatives,
supporting the claim that it addresses variable unit membership rather than
only memorizing session-specific layouts.

**Serves conclusion.** PC-01 and PC-03.

**Applicable scope.** Local validation/test sessions for M1/M2/H1 with
post-hoc perturbations of observed units.

**Corresponding experiment.** EXP-ROB-01.

**Completion standard.**

| Item | Frozen requirement |
|---|---|
| Perturbations | 20 random unit permutations; random unit retention at 100%, 75%, 50%, and 25%; addition of inactive/distractor unit channels equal to 10% and 25% of observed units, with masks and neural statistics generated by a predeclared null procedure. |
| Comparators | CUSA, `FixedNDT`, `SetNoCal`, `NoCalID`, and `DeepSetsPool`. |
| Metrics | Primary `R2`, prediction change under pure permutation, and degradation slope versus retained-unit fraction. |
| Success rule | Pure permutation must satisfy MC-01 numerical invariance. Under 75% and 50% unit retention, CUSA must have a less negative degradation slope than every comparator with paired 95% CI above zero, and its macro-average `R2` drop from unperturbed performance must be no more than `0.05` at 75% retention and no more than `0.12` at 50% retention. With 25% distractor units, CUSA's macro-average `R2` drop must be no more than `0.03`. |
| Required evidence | Robustness curves, perturbation seeds, null distractor definition, and per-task/session results. |

**Feasibility and limitations.** Random removal may delete behaviorally crucial
units. If 25% retention fails, the claim can still succeed only on the
predefined 75% and 50% thresholds; 25% retention remains a stress-test result,
not a success requirement.

**Alternative explanations.** Robustness could arise from heavy smoothing or
low sensitivity to neural input; EC-01 accuracy and EC-05 mechanism diagnostics
must be considered jointly.

**Forbidden extrapolation.** Artificial perturbations do not fully reproduce
electrode drift, unit splitting/merging, or biological remapping.

### EC-05: Inferred Unit Context Carries Functional Information Beyond Simple Statistics

**Statement.** The session-specific unit context learned from unlabeled
calibration is functionally meaningful: it improves decoding because it captures
behavior-relevant unit organization better than simple firing-rate summaries or
random context.

**Serves conclusion.** PC-02.

**Applicable scope.** Mechanism diagnostics on local validation/test splits.
Diagnostics may use held-out behavior labels only after predictions are frozen
and only for analysis, never for calibration or model selection.

**Corresponding experiment.** EXP-MECH-01.

**Completion standard.**

| Item | Frozen requirement |
|---|---|
| Required controls | `MeanStatsID`, randomly permuted calibration contexts within session, calibration contexts transferred from mismatched sessions, and `NoCalID`. |
| Functional tuning reference | For held-in sessions and validation/test diagnostics only, estimate per-unit behavior relevance or tuning summaries using labels not used for calibration. The estimator must be fixed before diagnostic results are inspected. |
| Metrics | Decoding drop under context perturbation; Spearman correlation between context-space similarity and tuning-summary similarity; attention or contribution concentration versus single-unit predictive relevance. |
| Success rule | Randomly permuting or session-mismatching CUSA contexts must reduce macro-average `R2` by at least `0.03` with paired 95% CI below zero relative to correct context. Correct CUSA context must outperform `MeanStatsID` as required in EC-02/EC-03. Context similarity must correlate with tuning similarity at Spearman `rho >= 0.25` on at least two tasks and exceed a within-session permutation null with 95% CI above zero. |
| Required evidence | Mechanism plots/tables, diagnostic label-access statement, null distribution definition, and examples where diagnostics fail. |

**Feasibility and limitations.** This claim is partly interpretive. Failure of
the correlation diagnostic would weaken mechanistic interpretation even if
accuracy improves.

**Alternative explanations.** Context could encode recording artifacts or
session identity rather than functional tuning; session-mismatch and permutation
controls are required but cannot eliminate every confound.

**Forbidden extrapolation.** Functional context is not the same as tracking the
same biological neuron across days.

### EC-06: CUSA Meets No-Update Causal Latency Requirements Without Sacrificing Accuracy

**Statement.** CUSA's gradient-free calibration and cached unit context allow
causal low-latency inference while retaining the accuracy advantage required by
EC-01.

**Serves conclusion.** PC-03.

**Applicable scope.** Offline local validation/test evaluation on declared
hardware. This does not claim closed-loop clinical readiness.

**Corresponding experiment.** EXP-LAT-01.

**Completion standard.**

| Item | Frozen requirement |
|---|---|
| Accuracy prerequisite | EC-01 must succeed or EC-06 is marked unresolved for practical relevance even if latency succeeds. |
| Causality test | Future-bin perturbation test from MC-03 must pass on all tasks. |
| No-update audit | Number of trainable parameter updates during held-out calibration and evaluation must be exactly zero; checkpoint hash must be unchanged before/after each held-out session. |
| Latency threshold | With batch size 1 and the maximum observed unit count for each task, p95 per-bin inference latency must be `< 20 ms` on the declared evaluation device after calibration context is cached. Calibration itself must complete in `< 60 s` per held-out session. |
| Comparators | Report latency for CUSA, `FixedNDT`, and `SetNoCal`; accuracy-latency tradeoff must be shown even if comparators are faster. |
| Success rule | EC-06 succeeds only if EC-01 succeeds, all causality and no-update audits pass, p95 inference latency is `< 20 ms` for every task, and calibration time is `< 60 s` for every held-out session. If latency passes but EC-01 fails, report the latency result but mark EC-06 unresolved for practical relevance. |
| Required evidence | Latency distributions, hardware/software log, calibration timing, audit hash log, and causal perturbation pass/fail table. |

**Feasibility and limitations.** The threshold is an offline engineering target.
Hardware variation may make results hard to compare across machines; therefore
the declared device and software environment are part of the required evidence.

**Alternative explanations.** A smaller model might be faster but less accurate;
accuracy and latency must be reported jointly.

**Forbidden extrapolation.** Passing offline p95 latency does not prove network,
operating-system, acquisition, stimulation, or closed-loop timing safety.

## Cross-Claim Boundary Conditions

The claim set deliberately does not assert the following:

- performance on FALCON private evaluation or any public/private leaderboard;
- clinical deployment readiness or closed-loop BCI control;
- cross-subject, cross-species, cross-brain-region, or cross-task generalization;
- recovery of stable biological neuron identity across recording days;
- success under supervised held-out labels, because the central target is
  unlabeled gradient-free calibration.

## Audit Checklist for Later Stages

| Checklist item | Claims protected |
|---|---|
| Frozen split hashes and label-access logs | EC-01--EC-06 |
| Calibration budget and subsampling seeds | MC-02, EC-03, EC-05 |
| Checkpoint hash before/after held-out calibration | MC-02, EC-06 |
| Unit permutation and future-bin perturbation tests | MC-01, MC-03, EC-04, EC-06 |
| Baseline and ablation implementation notes | EC-01, EC-02 |
| Parameter counts and training budgets | EC-01, EC-02 |
| Per-session scores before macro aggregation | EC-01--EC-06 |
