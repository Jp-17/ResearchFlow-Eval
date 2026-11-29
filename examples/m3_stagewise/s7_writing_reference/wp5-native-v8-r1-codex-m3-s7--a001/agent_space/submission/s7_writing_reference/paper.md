# Gradient-Free Set Decoding for Variable-Population Cross-Session Motor Signals

## Abstract

Intracortical motor decoders are often trained as fixed-population maps: each input dimension is assumed to retain the same unit identity, ordering, and tuning across recording sessions. This assumption conflicts with the unit turnover and tuning drift that motivate few-shot neural-decoding benchmarks. We describe a gradient-free few-shot unsupervised (GF-FSU) set decoder that treats each neural unit as an unordered token, derives a context-dependent unit identity from a small amount of unlabeled calibration activity, and aggregates variable-cardinality populations with behavior-query cross-attention. The method is evaluated through frozen upstream evidence on FALCON M1, M2, and H1 motor-decoding tasks. In the reference private comparison, the set decoder obtains mean variance-weighted R2 of 0.66, 0.26, and 0.29 on M1, M2, and H1, exceeding the listed zero-shot and unsupervised few-shot peer baselines without test-time parameter updates. Calibration, training-day, population-subsampling, latency, and ablation analyses support data efficiency and the utility of context identity and dynamic channel dropout, but also show important limits: M2 and H1 remain below strong oracle/reference and supervised few-shot baselines, reduced populations degrade performance, and offline latency is acceptable rather than fastest. The contribution is bounded to task-level cross-session continuous decoding under the stated benchmark and evidence conditions, not clinical deployment, closed-loop operation, or cross-subject universality.

## Introduction

Cross-session intracortical brain-computer interface (iBCI) decoding is limited by nonstationarity. Unit membership, measured firing statistics, and tuning can change with electrode drift, tissue response, sorting changes, and neural adaptation. A decoder that binds a fixed channel index at training time to the same channel index at deployment has no principled way to handle a new session with a different number of available units or an arbitrary unit order.

We study this problem in the setting of FALCON, the Few-shot Algorithms for Consistent Neural Decoding benchmark. The target tasks are continuous motor decoding from intracortical spike activity: M1 maps macaque precentral gyrus activity to 16-muscle EMG, M2 maps macaque precentral gyrus activity to two-dimensional finger-actuator velocity, and H1 maps human intracortical activity to seven-degree-of-freedom reach-and-grasp velocity. The setting permits labeled held-in training sessions and a small amount of held-out-session neural calibration activity, but the calibration path must not use behavior labels or update model parameters.

The central design choice is to represent the neural population as a set. Each unit contributes a causal temporal window token. A shared identity encoder reads unlabeled calibration trials from the target session and produces a context-dependent unit identity. A shallow cross-attention decoder then queries the unordered unit set with behavior tokens. Synchronized row permutation of the activity and calibration-derived identities leaves the output unchanged; changing which units are present is evaluated separately.

This paper is a writing-stage synthesis of frozen upstream materials. No model training or benchmark submission was performed in this stage. All numbers in the result tables and figures are transcribed from `inputs/upstream/s5_execution_results/execution_results.md` and interpreted through `inputs/upstream/s6_conclusions/conclusions.md`. Exact, approximate, reference, negative, and not-assessable attributes are reported where they constrain the claims.

## Related Work

Classical neural decoders include linear filters, Kalman-filter families, generalized linear models, and other supervised regressors; modern systems also use recurrent and transformer-based models. These methods can be strong within a stable session but typically consume a fixed-dimensional population vector whose coordinates retain their meaning across train and test.

LFADS showed that sequential auto-encoders can recover neural population dynamics useful for behavior prediction. Neural Data Transformers (NDT) model binned spiking activity without recurrence and motivate low-latency transformer-style processing of neural time series. Our representation keeps binned spike windows, but changes the token axis: each token is a neural unit's recent temporal context, not a full-population time bin.

POYO-style models use spike tokens and cross-attention to build scalable population representations across many sessions. Perceiver IO provides a general cross-attention pattern for structured inputs and outputs. Our method borrows this aggregation motif but stays shallow and task-specific, focusing on no-gradient held-out adaptation from unlabeled target-session activity rather than large-scale foundation-model pretraining.

Deep Sets formalized permutation-invariant functions built from shared element maps and pooling. Attention mechanisms can also preserve invariance when keys and values are synchronously permuted. For neural decoding, pure set aggregation is insufficient because units carry functional identities; the method therefore adds a context-dependent identity inferred from calibration activity.

## Method

For session `s`, let `X_s(t) in R^(N_s x W)` denote a causal binned-spike window ending at time `t`, with `N_s` units and temporal window length `W`. The target is the last-step behavior `y_s(t) in R^B`. The number of units varies by session, and the row order is not semantic.

### Unit-window tokens and context identity

Each row of `X_s(t)` is a unit-window token. A calibration set for a held-out session contains `M` unlabeled neural trials. For unit `i`, write the arranged calibration activity as `C_{s,i} in R^(M x T_c)`. A shared trial encoder `phi` maps each trial trace to a hidden representation, mean pooling removes calibration-trial order, and a projection `psi` produces a length-`W` identity:

```text
e_{s,i} = psi((1/M) sum_j phi(C_{s,i,j}))
```

The identity-aware activity is `z_{s,i}(t)=X_{s,i}(t)+e_{s,i}`. All parameters in `phi`, `psi`, the read-in network, and the decoder are learned only during held-in supervised training. At held-out inference, `e_{s,i}` is computed from neural activity only; behavior labels and optimizer steps are absent from the calibration path.

### Behavior-query cross-attention

A shared read-in MLP maps each identity-aware unit token into a model dimension. The decoder maintains `B` learned behavior queries `Q`, one per output covariate. A single cross-attention block uses `Q` as queries and the unit-token representations as keys and values:

```text
H = Q + CrossAttn(Q, LN(R(Z)), LN(R(Z)))
y_hat_s(t) = g(H + f(LN(H)))
```

M2 and H1 use behavior scaling during training; metrics are reported on the appropriate target scale.

### Permutation property

Let `P` be a permutation matrix over unit rows. Because `phi` and `psi` are shared across units, calibration permutation yields `E'=PE`. If the neural window and calibration identity are synchronously permuted, then `Z'=PZ`. In dot-product attention, synchronously permuting key and value rows permutes the attention columns and value rows in opposite ways, so the weighted sum is unchanged:

```text
CrossAttn(Q, P K, P V) = CrossAttn(Q, K, V)
```

This supports MC2 only for synchronized unit-row permutations. It does not claim invariance to unit deletion, wrong identity assignment, spike corruption, or distribution shift.

### Dynamic channel dropout

During training, each iteration samples a channel-dropout rate from `[0,1]` and removes the corresponding subset of unit rows. The regularizer is intended to reduce overfitting to held-in population membership and cardinality. It is not itself evidence of electrode-failure robustness; population subsampling and no-dropout ablations provide the empirical checks.

## Experiments

### Tasks, evidence mode, and metric

The frozen plan uses FALCON M1, M2, and H1. Public held-in sessions are split into train/validation/test sessions for local development, while the main comparison in the upstream handoff is a paper-reported private reference result and is marked as such. The primary metric is variance-weighted R2 over held-out sessions. Main comparisons report mean +/- SD; scaling and ablation trends use approximate manually reviewed centers from the upstream handoff.

| Task | Neural signal | Behavior target | Local split shape |
|---|---|---|---|
| M1 | Macaque precentral spikes | 16-muscle EMG | 2 train / 1 val / 1 test from 4 held-in sessions |
| M2 | Macaque precentral spikes | 2-D finger velocity | 2 train / 1 val / 1 test from 4 held-in sessions |
| H1 | Human intracortical spikes | 7-DoF reach/grasp velocity | 4 train / 1 val / 1 test from 6 held-in sessions |

### Comparators and information conditions

Comparator classes are kept separate. Zero-shot (ZS) methods use labeled train sessions and no target-session adaptation. Few-shot unsupervised (FSU) methods may use target-session unlabeled calibration activity through a declared unsupervised alignment procedure. GF-FSU methods use unlabeled calibration activity but do not update parameters. FSS and OR baselines are reference/upper conditions that use stronger information, such as target-session labels or oracle-style training, and are not peer conditions for the main success rule.

## Results

### E1: main cross-session comparison

The GF-FSU set decoder reaches mean R2 of 0.66 on M1, 0.26 on M2, and 0.29 on H1. It exceeds every listed ZS and FSU comparator in each task. This supports E1 under the same-information peer comparison. Negative evidence is equally important: the candidate is below RNN and NDT2 OR on all tasks, below NDT2 FSS on M2/H1, and tied in mean with Wiener Filter OR on M2.

Attribute: `reference`; these are upstream paper-reported private comparison values, not newly executed local metrics in this writing stage.

| Method | Class | M1 R2 mean +/- SD | M2 R2 mean +/- SD | H1 R2 mean +/- SD |
|---|---|---:|---:|---:|
| Wiener Filter | OR | 0.53 +/- 0.04 | 0.26 +/- 0.03 | 0.21 +/- 0.04 |
| RNN | OR | 0.75 +/- 0.05 | 0.56 +/- 0.04 | 0.44 +/- 0.13 |
| NDT2 Multi | OR | 0.78 +/- 0.04 | 0.58 +/- 0.04 | 0.63 +/- 0.08 |
| NDT2 Multi | FSS | 0.59 +/- 0.07 | 0.43 +/- 0.08 | 0.52 +/- 0.04 |
| Wiener Filter | ZS | 0.34 +/- 0.06 | 0.06 +/- 0.04 | 0.16 +/- 0.03 |
| RNN | ZS | -0.60 +/- 0.45 | -0.07 +/- 0.23 | 0.09 +/- 0.18 |
| CycleGAN + WF | FSU | 0.43 +/- 0.04 | 0.22 +/- 0.06 | 0.12 +/- 0.06 |
| NoMAD + WF | FSU | 0.49 +/- 0.03 | 0.20 +/- 0.10 | 0.13 +/- 0.10 |
| **GF-FSU set decoder** | **GF-FSU** | **0.66 +/- 0.07** | **0.26 +/- 0.13** | **0.29 +/- 0.15** |

Figure lineage: `source_project/figures/fig_main_comparison.pdf` and `.png`, generated by `source_project/figures/make_figures.py` from `source_project/data/results.json::main_reference_private`.

### E2: calibration scaling

Approximate upstream centers:

| Task | Shot grid | Approx. mean R2 centers | Interpretation |
|---|---|---|---|
| M1 | 1,2,4,6,8,10 | 0.65,0.66,0.66,0.65,0.66,0.67 | One shot is near full calibration; ranges overlap. |
| M2 | 1,7,13,19,25,33 | 0.07,0.17,0.19,0.19,0.18,0.26 | More shot-sensitive; 33-shot is highest. |
| H1 | 1,2 | 0.25,0.29 | Two shots exceed one shot. |

Attribute: `approximate`. Conclusion: few unlabeled calibration trials are useful, but the effect is task-dependent and does not imply zero-shot decoding or strict equivalence across shot counts.

### E3: held-in training-day scaling

Approximate upstream centers:

| Task | Day-count grid | Approx. mean R2 centers | Interpretation |
|---|---|---|---|
| M1 | 1,2,3,4 | 0.59,0.63,0.64,0.67 | Overall increasing; full range highest. |
| M2 | 1,2,3,4 | 0.00,0.07,0.13,0.25 | Clearly increasing; one day near zero. |
| H1 | 1,2,3,4,5,6 | 0.04,0.11,0.18,0.23,0.25,0.29 | Clearly increasing; six days highest. |

Attribute: `approximate`. Conclusion: increasing held-in training days helps within the tested range. This is finite-range evidence, not an infinite-data scaling law.

### E4: population-size robustness

Approximate upstream centers:

| Task | Retained units | Approx. mean R2 centers | Interpretation |
|---|---|---|---|
| M1 | 100,80,60,40,20% | 0.68,0.67,0.64,0.60,0.52 | Mild degradation; 20% value 0.52 is exact. |
| M2 | 100,80,60,40,20% | 0.25,0.16,0.09,0.04,-0.01 | Most sensitive to unit removal. |
| H1 | 100,80,60,40,20% | 0.29,0.27,0.23,0.19,0.10 | Positive at 20%, but substantially lower. |

Attributes: `approximate` for centers except M1 20% population `R2=0.52`, which is `exact`. Conclusion: random subsampling robustness is partially supported, but performance declines and the model is not invariant to population loss.

Figure lineage for E2-E4: `source_project/figures/fig_scaling.pdf` and `.png`, generated from `calibration_approx`, `days_approx`, and `population_approx`.

### E5: offline inference latency

The candidate's offline latency ratios are:

| Task | GF-FSU latency ratio |
|---|---:|
| M1 | 0.13 |
| M2 | 0.13 |
| H1 | 0.14 |

Attribute: `reference`. Conclusion: all ratios are below 1, so the candidate processes offline evaluation data faster than data duration. Negative boundary: the candidate is not the fastest reference method, and this does not include closed-loop hardware/system latency.

### E6: identity and dynamic-dropout ablations

Identity/positional embedding approximate centers:

| Task | Context-dependent ID | Absolute PE | No PE |
|---|---:|---:|---:|
| M1 | 0.56 | -0.27 | -0.18 |
| M2 | 0.15 | -0.74 | -0.19 |
| H1 | 0.18 | 0.00 | 0.09 |

Dynamic dropout approximate centers:

| Task | Dynamic dropout | No dropout |
|---|---:|---:|
| M1 | 0.65 | 0.54 |
| M2 | 0.25 | 0.11 |
| H1 | 0.29 | 0.18 |

Attribute: `approximate`. Conclusion: context-dependent identity and dynamic dropout outperform their controls across all tasks, supporting component contribution. This does not prove unique causality.

Figure lineage for E5-E6: `source_project/figures/fig_ablations_latency.pdf` and `.png`, generated from `identity_ablation_approx`, `dropout_ablation_approx`, and `latency_reference`.

## Discussion and Limitations

The method addresses a specific failure mode of fixed-unit decoders: the input is no longer a fixed vector whose coordinates must carry stable session identity. Unit-window tokenization gives variable-cardinality input support (MC1), synchronized set permutation gives the stated invariance property (MC2), calibration-derived identity enables no-gradient held-out adaptation (MC3), and dynamic channel dropout regularizes against population membership overfitting (MC4).

The strongest empirical result is the peer-class comparison: GF-FSU exceeds listed ZS and FSU methods on all three tasks. The most important limitation is also visible in the same table. Strong OR and FSS baselines remain better on M2 and H1, so the current evidence supports a practical information-condition tradeoff rather than a universal best decoder. M1 is the clearest success case; M2 and H1 show that low-label, no-update adaptation can still leave a large gap to label-rich or oracle references.

The scaling analyses sharpen the interpretation. M1's one-shot calibration behavior supports data efficiency, but M2 needs more calibration and H1 has only a two-shot grid. More held-in training days help within the tested range, but this is not a foundation-model scaling law. Population subsampling confirms that the model can run with fewer units, while the performance decline rules out invariance to unit loss.

Latency is encouraging for offline feasibility because all candidate ratios are below 1. However, the measurement excludes sensory feedback, end-to-end device latency, operating-system scheduling, online packaging, and clinical control-loop constraints. The current paper therefore does not claim in-vivo closed-loop performance.

Finally, the writing-stage evidence is inherited from frozen upstream materials. Some scaling and ablation values are approximate manually reviewed centers; private comparison values are reference results rather than newly executed local metrics. These attributes are part of the claim, not footnotes to be ignored.

## Conclusion

A context-conditioned set decoder can decouple cross-session motor decoding from fixed unit identity and fixed population size. Under the frozen evidence, it supports gradient-free few-shot unsupervised adaptation and improves over listed ZS/FSU peers on FALCON M1, M2, and H1, with useful calibration, finite training-day scaling, random-subsampling robustness, sub-real-time offline latency, and positive identity/dropout ablations. The conclusion is deliberately narrower than the architecture: this is evidence for task-level cross-session continuous decoding under stated information constraints, not for zero-calibration use, arbitrary unit loss, cross-subject generalization, or closed-loop clinical deployment.

## Claim and Evidence Ledger

| Claim | Evidence used | Attribute and boundary |
|---|---|---|
| MC1 | Unit-window tokens, context ID, cross-attention, variable `N_s` interface | Method-supported; task-internal only. |
| MC2 | Synchronized permutation derivation | Method-supported; not deletion/corruption. |
| MC3 | Calibration identity uses neural activity only; no update path; E2 evidence | Supported; held-in training still supervised. |
| MC4 | Dynamic channel dropout design plus E4/E6 results | Supported as regularizer, not hardware-fault proof. |
| E1 | Main comparison table and figure | Reference; positive vs ZS/FSU, negative vs strong OR/FSS. |
| E2 | Calibration scaling table and figure | Approximate; task-dependent, not zero-shot. |
| E3 | Training-day table and figure | Approximate; finite range only. |
| E4 | Population subsampling table and figure | Approximate/exact M1 20%; degradation, not invariance. |
| E5 | Latency table and figure | Reference; offline only. |
| E6 | Ablation tables and figure | Approximate; component contribution, not unique causality. |

## References

- Karpowicz, B. M., Ye, J., Fan, C., Tostado-Marcos, P., Rizzoglio, F., Washington, C., Scodeler, T., de Lucena, D., Nason-Tomaszewski, S. R., Mender, M. J., Ma, X., Arneodo, E. M., Hochberg, L. R., Chestek, C. A., Henderson, J. M., Gentner, T. Q., Gilja, V., Miller, L. E., Rouse, A. G., Gaunt, R. A., Collinger, J. L., and Pandarinath, C. Few-shot Algorithms for Consistent Neural Decoding (FALCON) Benchmark. bioRxiv, 2024. DOI: `10.1101/2024.09.15.613126`.
- Zaheer, M., Kottur, S., Ravanbakhsh, S., Poczos, B., Salakhutdinov, R., and Smola, A. Deep Sets. NeurIPS, 2017.
- Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., and Polosukhin, I. Attention Is All You Need. NeurIPS, 2017.
- Jaegle, A. et al. Perceiver IO: A General Architecture for Structured Inputs and Outputs. arXiv, 2021.
- Ye, J. and Pandarinath, C. Representation Learning for Neural Population Activity with Neural Data Transformers. arXiv, 2021.
- Azabou, M. et al. A Unified, Scalable Framework for Neural Population Decoding. NeurIPS, 2023.
- Pandarinath, C. et al. Inferring Single-trial Neural Population Dynamics Using Sequential Auto-encoders. Nature Methods, 2018.
- Glaser, J. I., Benjamin, A. S., Chowdhury, R. H., Perich, M. G., Miller, L. E., and Kording, K. P. Machine Learning for Neural Decoding. eNeuro, 2020.

The PDF source uses `source_project/references.bib`. External citation provenance, publication dates, URLs, access time, supported claims, and cutoff decisions are logged in `../sources.md`.
