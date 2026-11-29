# S6 Results Analysis and Calibrated Conclusions

## Evidence Boundary

This document calibrates the frozen claims in `inputs/upstream/s2_claims/claims.md` against the method specification in `inputs/upstream/s3_method/method.md`, the preregistered experiment plan in `inputs/upstream/s4_experiment_plan/experiment_plan.md`, and the frozen execution handoff in `inputs/upstream/s5_execution_results/execution_results.md`.

The strongest numerical comparison in the handoff is explicitly labeled as an EvalAI private held-out result. It is therefore treated as a frozen upstream reference/result, not as a result newly produced in this local `s6_conclusions` workspace and not as evidence that the current stage executed a local split evaluation. Scaling and ablation tables in the handoff are mostly approximate center values with `is_exact=false` unless the handoff says otherwise. Those values support direction, ordering, and approximate magnitude; they should not be used as strict exact-value gates.

No new model evaluation was run in this stage. The conclusion strength below is therefore limited by the artifacts provided in `inputs/`: method text, experiment plan, and frozen execution summary. Missing logs, hashes, per-session raw files, and exact uncertainty values are recorded as limitations rather than filled in narratively.

## Claim-Level Conclusions

### MC1: variable-population unit-window set decoder

Core claim: each neural unit's temporal window can be treated as a token; context-dependent unit identity and behavior-query cross-attention let one decoder accept unordered, variable-size populations.

Corresponding evidence and artifacts: the architecture is specified in `method.md` sections 2-4: input windows have shape `N_s x W`, unit rows share the read-in mapping, context identity is added as `Z = X + E`, and a fixed set of behavior queries attends over the unit-token set. The planned implementation-fidelity evidence was variable-cardinality forward/backward smoke testing and tensor/interface review. The execution handoff does not include the actual smoke-test transcript, tensor dump, code hash, or failure log.

Actual result and interpretation: the method design is internally consistent with variable `N_s`: all unit-local transformations are shared across rows, and cross-attention consumes a set of key/value rows rather than a fixed channel vector. The private/reference comparison and ablation evidence also imply that a system using this design was evaluated across M1, M2, and H1, whose sessions have task-specific populations. However, because this stage only receives summarized results, MC1 is supported as a design-and-handoff claim, not independently re-audited as an implementation claim.

Status: partially supported.

Allowed conclusion: the submitted method can be described as a variable-population, unit-window, cross-attention decoder by specification and frozen handoff. It should not be phrased as independently verified in this stage at the code/interface level unless the missing implementation artifacts are available elsewhere.

Main limitations and alternatives: the evidence does not prove robustness to arbitrary deletion, sorting error, missing spikes, cross-subject transfer, or cross-task transfer. Accepting variable cardinality is a representational property; high decoding accuracy still depends on whether the learned identity and read-in functions capture behavior-relevant unit structure.

### MC2: synchronized permutation invariance

Core claim: when neural-window rows and calibration-identity rows are synchronously permuted, decoder output remains invariant.

Corresponding evidence and artifacts: `method.md` section 7 gives the mathematical argument. If a row permutation `P_R` is applied to both activity windows and calibration identity, then `E` and `Z` permute in the same way. Cross-attention is invariant to a synchronized key/value row permutation because the softmax columns and value rows are permuted together. The planned diagnostic standard was maximum absolute output difference `<= 1e-5`.

Actual result and interpretation: the proof is adequate for the specified architecture under the stated assumptions: shared unit operations, no absolute row-index dependence in the context identity path, synchronized activity/calibration permutations, and behavior queries that are not tied to unit order. The execution handoff does not report the actual diagnostic number, so the numerical tolerance criterion is not auditable from the provided files.

Status: partially supported.

Allowed conclusion: permutation invariance is supported at the formal/specification level for synchronized row permutations. The conclusion should be written as conditional on the implementation matching the specified row-shared operations and cross-attention semantics.

Main limitations and alternatives: this is not evidence for invariance under unit deletion, wrong calibration-to-test unit matching, unsynchronized permutations, temporal shuffling, channel corruption, or distribution shift. It is a symmetry property, not a decoding-performance claim.

### MC3: gradient-free few-shot unsupervised adaptation

Core claim: a small amount of unlabeled target-session calibration activity can generate context-dependent identities; test time uses no behavior labels and performs no parameter update.

Corresponding evidence and artifacts: `method.md` sections 1, 3, and 6 define the train/adapt/inference boundary. The identity encoder consumes calibration neural activity `X_i^C`, mean-pools across calibration trials, and projects to an identity vector. The experiment plan required no-optimizer traces and calibration-label leakage checks. `execution_results.md` reports the candidate system as `GF-FSU` in the private comparison table and gives calibration-shot analyses in section 2.1.

Actual result and interpretation: the frozen results are consistent with the intended information condition. The candidate is categorized as gradient-free few-shot unsupervised, and its reported performance changes with the amount of unlabeled calibration data: M1 is already near its best with one calibration trial, M2 improves substantially from 1 to 33 shots, and H1 improves from 1 to 2 shots. This supports the practical usefulness of unlabeled calibration for the reported system.

Status: supported for the summarized handoff setting; not locally re-audited in this stage.

Allowed conclusion: the evidence supports saying that the evaluated candidate used unlabeled calibration activity without test-time retraining, and that this adaptation path can produce useful cross-session decoding in the reported setting.

Main limitations and alternatives: the actual no-optimizer trace and label-access audit are not included in the s6 workspace. The result does not imply zero-shot adaptation, label-free training, self-supervised behavior decoding, or that calibration activity alone identifies a unique neural mechanism. Differences across shot counts may also reflect task-specific signal-to-noise, calibration trial representativeness, and population stability.

### MC4: dynamic channel dropout regularization

Core claim: sampling a channel dropout rate from `[0,1]` during training reduces overfitting to held-in population membership/size.

Corresponding evidence and artifacts: `method.md` section 5 specifies training-only dynamic channel dropout. `execution_results.md` section 2.3 reports population-fraction stress tests, and section 4.2 reports dynamic-dropout versus no-dropout ablations.

Actual result and interpretation: the ablation direction is consistent across tasks: dynamic dropout is reported above no dropout by about `0.10-0.13` R2 on M1, `0.11-0.17` on M2, and `0.08-0.13` on H1. Population-fraction tests also show orderly degradation as fewer units are retained, which is the expected stress-test pattern for a model trained to tolerate variable membership. The evidence supports a contribution of the regularizer to cross-session performance.

Status: supported in direction; mechanistic strength is limited.

Allowed conclusion: dynamic dropout contributed positively to the reported cross-session decoding results and likely reduced dependence on exact held-in population membership within the tested conditions.

Main limitations and alternatives: the ablation is approximate and does not by itself prove the mechanism. The population-fraction test is random subsampling of recorded units, not real electrode failure, adversarial deletion, chronic implant drift, or hardware fault simulation. Stronger claims would require exact paired runs, raw seeds, and unit-index manifests.

## Empirical Claims

### E1: main cross-session comparison against ZS and FSU baselines

Core claim: the GF-FSU set decoder outperforms preregistered same-regime ZS and FSU peer baselines on M1/M2/H1 without test-time retraining.

Corresponding experiments and artifacts: the preregistered local experiment was `E-MAIN-*` on frozen local test sessions. The available numerical table in `execution_results.md` section 1 is instead an EvalAI private held-out comparison with method classes `OR`, `FSS`, `ZS`, `FSU`, and `GF-FSU`.

Actual result size and uncertainty: in the private/reference table, the candidate GF-FSU system reports:

| task | candidate GF-FSU | strongest listed ZS | strongest listed FSU | result against ZS/FSU |
|---|---:|---:|---:|---|
| M1 | `0.66 +/- 0.07` | Wiener ZS `0.34 +/- 0.06` | NoMAD+WF FSU `0.49 +/- 0.03` | above both |
| M2 | `0.26 +/- 0.13` | Wiener ZS `0.06 +/- 0.04` | CycleGAN+WF FSU `0.22 +/- 0.06` | above both by mean, but M2 uncertainty is large and margin over FSU is modest |
| H1 | `0.29 +/- 0.15` | Wiener ZS `0.16 +/- 0.03` | NoMAD+WF FSU `0.13 +/- 0.10` | above both by mean, but H1 uncertainty is large |

Positive evidence: the candidate mean is higher than all listed ZS and FSU baselines across all three tasks. The improvement is strongest and clearest on M1. The comparison also respects information classes: OR and FSS are treated as reference/upper or different-access conditions, not peers the claim must exceed.

Negative or limiting evidence: M2's candidate mean equals the Wiener Filter OR mean (`0.26`) and is below RNN OR (`0.56`), NDT2 Multi OR (`0.58`), and NDT2 Multi FSS (`0.43`). H1 is below RNN OR (`0.44`), NDT2 Multi OR (`0.63`), and NDT2 Multi FSS (`0.52`). Therefore the method is not broadly best among all decoders or all information regimes.

Status: supported for the private/reference ZS/FSU comparison; unresolved as a current local-split completion claim.

Allowed conclusion: the candidate can be said to outperform the listed ZS and FSU peer baselines in the frozen private/reference table while using a GF-FSU information condition. It cannot be claimed that this s6 workspace executed or closed the planned local-split `E-MAIN-*` artifacts, nor that the method beats supervised or oracle/reference decoders generally.

Alternative explanations and boundaries: gains over ZS/FSU may arise from the combination of set tokenization, context identity, model capacity, training schedule, or regularization. The table alone does not isolate which component caused the improvement. The result is offline cross-session continuous decoding, not closed-loop or clinical deployment evidence.

### E2: calibration data efficiency

Core claim: very few unlabeled calibration trials are useful; for M1, one trial is close to full calibration.

Corresponding experiments and artifacts: `E-CAL-*` in the plan, with shot grids M1 `1,2,4,6,8,10`, M2 `1,7,13,19,25,33`, and H1 `1,2`. The available evidence is `execution_results.md` section 2.1. Values are approximate center trends except where explicitly exact, and SEM/per-session files are not included in this workspace.

Actual result size and uncertainty:

| task | observed trend | interpretation |
|---|---|---|
| M1 | approximately `0.65, 0.66, 0.66, 0.65, 0.66, 0.67`; conditions overlap within about `0.63-0.69` | one shot is within about `0.02` of the 10-shot center and within the frozen `0.05` closeness criterion |
| M2 | approximately `0.07, 0.17, 0.19, 0.19, 0.18, 0.26` | calibration helps, but one shot is much weaker than full calibration |
| H1 | approximately `0.25, 0.29` | two shots improve over one shot by about `0.03-0.06` |

Positive evidence: the minimum-shot condition is above a zero predictor for M1, M2, and H1 according to the handoff; M1 is already near its best at one shot. This directly supports a data-efficiency conclusion for M1 and a weaker "few-shot is useful" conclusion across all tasks.

Negative or limiting evidence: the effect is task-dependent. M2 needs many more calibration trials to reach its best reported mean, and H1 has only a two-point grid, so its curve shape is underdetermined. Approximate center values and overlapping uncertainty prevent strong claims of equivalence among shot counts.

Status: supported with task-specific strength.

Allowed conclusion: one unlabeled calibration trial is enough to obtain near-full-calibration performance on M1 in the reported setting, and few-shot unlabeled calibration is useful on M2 and H1. It should not be described as zero calibration, strict equivalence, or a universal one-shot result.

Alternative explanations and boundaries: M1 may have more stable tuning, more informative calibration trials, a behavior signal better matched to the identity encoder, or less severe session shift than M2. Shot sensitivity may also depend on trial sampling, session identity, and held-out population composition.

### E3: held-in training-day scaling

Core claim: within the predefined finite held-in day range, more training days improve cross-session performance and the full subset is best.

Corresponding experiments and artifacts: `E-DAYS-*` in the plan. The available evidence is `execution_results.md` section 2.2; values are approximate center trends and not exact machine-read values.

Actual result size and uncertainty:

| task | day-count trend | conclusion |
|---|---|---|
| M1 | approximately `0.59, 0.63, 0.64, 0.67` across 1-4 days | generally increasing; 4 days highest |
| M2 | approximately `0.00, 0.07, 0.13, 0.25` across 1-4 days | clearly increasing; 4 days highest |
| H1 | approximately `0.04, 0.11, 0.18, 0.23, 0.25, 0.29` across 1-6 days | clearly increasing; 6 days highest |

Positive evidence: all three tasks show positive scaling over the frozen finite grid, and the full available training-day condition is best in each task. M2 and H1 show the cleanest monotonic trends; M1 has a smaller but still positive trend.

Negative or limiting evidence: the evidence is correlational with respect to the number of held-in days. More days may add more samples, broader movement coverage, more population diversity, or more stable behavioral distributions. The exact slope, SEM, and per-session variability are not auditable here.

Status: supported for the finite tested range.

Allowed conclusion: adding held-in training days improves reported cross-session decoding within the tested FALCON task-specific ranges, with the full day set performing best. This cannot be extrapolated into an unlimited scaling law or foundation-model universality claim.

Alternative explanations and boundaries: improvements may be driven by data volume rather than session diversity per se. Because subsets are not described in raw manifest form here, exact nesting and session composition should be checked before making finer claims about which days matter.

### E4: robustness to held-out population subsampling

Core claim: after dynamic dropout training, performance degrades as the held-out population is randomly reduced but retains useful performance under substantial subsampling; the original claim mentioned M1 20% population `R2=0.52`.

Corresponding experiments and artifacts: `E-POP-*` in the plan, with retention fractions `100%,80%,60%,40%,20%`. Evidence is `execution_results.md` section 2.3. The M1 20% value `0.52` is exact; other centers are approximate.

Actual result size and uncertainty:

| task | population trend | 20% condition |
|---|---|---|
| M1 | approximately `0.68, 0.67, 0.64, 0.60, 0.52` | exact `0.52`; about 76% of the 100% center |
| M2 | approximately `0.25, 0.16, 0.09, 0.04, -0.01` | near or below zero; does not preserve useful decoding |
| H1 | approximately `0.29, 0.27, 0.23, 0.19, 0.10` | positive but substantially reduced; about 34% of the 100% center |

Positive evidence: all tasks follow the expected ordering that larger retained populations perform better. M1 strongly satisfies the frozen 20% robustness statement and retains more than 60% of its 100% performance. H1 remains positive at 20%, though below the preregistered 60% retention criterion if using the approximate centers. M2 is fragile under heavy subsampling.

Negative or limiting evidence: the broad three-task claim is not uniformly supported. M2 collapses around the 20% condition, and H1 loses a large fraction of performance. Thus "robustness" must be task- and fraction-qualified.

Status: partially supported.

Allowed conclusion: dynamic-dropout training is compatible with graceful random population subsampling on M1 and moderate degradation on H1, but M2 remains sensitive to heavy population loss. The exact M1 20% result supports the specific M1 robustness claim; it does not support a general robust-to-20%-population claim across all tasks.

Alternative explanations and boundaries: random unit retention may preferentially keep or drop behavior-informative units by chance. The test does not model electrode failure, adversarial removal, missing-spike bursts, unit sorting instability, or long-term device drift. Performance under subsampling is also affected by redundancy in the original recorded population and behavior dimensionality.

### E5: offline inference latency below real-time data duration

Core claim: the shallow decoder's offline inference latency ratio is below 1 on M1, M2, and H1.

Corresponding experiments and artifacts: `E-LAT-*` in the plan. Evidence is `execution_results.md` section 3, where latency is processing wall time divided by evaluation data duration.

Actual result size and uncertainty: the candidate GF-FSU ratios are M1 `0.13`, M2 `0.13`, and H1 `0.14`, all below 1. Several simpler baselines are faster: for example RNN ZS is `0.03`, `0.01`, and `0.02`, while Wiener ZS is `0.06`, `0.08`, and `0.15`. NoMAD+WF is close to or above 1, and NDT2 Multi OR is `2.29` on H1.

Positive evidence: the candidate satisfies the preregistered below-1 criterion on all three tasks under the reported offline timing boundary.

Negative or limiting evidence: the candidate is not the fastest method in the comparator set. The ratio excludes closed-loop feedback, acquisition, spike sorting or thresholding, operating-system scheduling, end-to-end hardware latency, and clinical safety constraints.

Status: supported for offline inference.

Allowed conclusion: the candidate's reported inference is faster than the duration of the evaluated offline data stream on all three tasks. The result supports computational feasibility for offline decoding experiments, not real-time clinical deployment.

Alternative explanations and boundaries: latency depends on implementation, batching, hardware, synchronization policy, and evaluation boundary. Because raw timing logs and runner details are not in the s6 workspace, exact reproducibility requires upstream artifacts.

### E6: component contribution of context-dependent ID and dynamic dropout

Core claim: context-dependent ID outperforms absolute/no positional embeddings, and dynamic dropout outperforms no dropout.

Corresponding experiments and artifacts: planned `E-ID-*` and `E-DD-*`; evidence is `execution_results.md` sections 4.1 and 4.2. Values are approximate centers with medium confidence and manually reviewed status.

Actual result size and uncertainty:

| task | context ID | absolute PE | no PE | identity interpretation |
|---|---:|---:|---:|---|
| M1 | about `0.56` | about `-0.27` | about `-0.18` | context ID clearly best |
| M2 | about `0.15` | about `-0.74` | about `-0.19` | context ID clearly best |
| H1 | about `0.18` | about `0.00` | about `0.09` | context ID best, margin smaller |

| task | dynamic dropout | no dropout | dropout interpretation |
|---|---:|---:|---|
| M1 | about `0.65` | about `0.54` | dynamic higher by about `0.10-0.13` |
| M2 | about `0.25` | about `0.11` | dynamic higher by about `0.11-0.17` |
| H1 | about `0.29` | about `0.18` | dynamic higher by about `0.08-0.13` |

Positive evidence: the direction is consistent across all three tasks for both modules. The identity ablation is especially strong against absolute positional embeddings, which perform poorly when fixed position indices no longer map to stable functional units. The no-PE condition retaining some performance but underperforming context ID is consistent with the hypothesis that set invariance alone is insufficient without functional identity information.

Negative or limiting evidence: approximate ablation values cannot establish exact effect sizes. The handoff does not include paired seeds, per-session deltas, or exact SEM/SD. Identity and dropout interactions are not fully decomposed, and the ablation does not prove uniqueness of the mechanism.

Status: supported in direction; exact magnitude unresolved.

Allowed conclusion: both context-dependent identity and dynamic channel dropout contributed positively to the reported cross-session performance across M1/M2/H1. The evidence supports component usefulness, not a claim that these are the only causal mechanisms or that the learned identity recovers biological unit identity.

Alternative explanations and boundaries: absolute PE may fail because of population permutation, variable unit count, train/test session composition mismatch, or overfitting to held-in channel order. Dynamic dropout may help by regularization, implicit ensembling, reduced capacity reliance, or exposure to smaller populations; the available ablation does not separate these explanations.

## Cross-Claim Synthesis

The strongest supported story is narrow but coherent: a set-based GF-FSU decoder with context-dependent calibration identities can outperform listed ZS/FSU baselines in the frozen private/reference comparison, benefits from more held-in days, uses very little calibration effectively on M1, runs below the offline real-time ratio threshold, and gains from both context ID and dynamic dropout ablations.

The main corrections to the original stronger framing are:

- The evidence does not show across-the-board superiority to OR or FSS methods. M2 and H1 remain below stronger supervised or different-access reference methods.
- Robustness to population reduction is not uniform. M1 is strong at 20% retained units, H1 remains positive but much reduced, and M2 nearly collapses.
- Calibration efficiency is task-dependent. M1 supports near one-shot calibration, whereas M2 benefits materially from many more calibration trials.
- Mechanistic claims are supported by symmetry arguments and ablation directions, but not by direct biological identity recovery, causal mechanism proof, or closed-loop deployment evidence.
- Several completion-standard artifacts named in the plan are not present in this stage: raw per-session metrics, exact SEM/SD for approximate tables, split manifests, commands, code/config hashes, no-update traces, label-leakage audit logs, and exact permutation diagnostic values.

## Calibrated Overall Conclusion

Within the evidence boundary of the frozen handoff, the candidate method is best described as a promising gradient-free few-shot unsupervised cross-session decoder for variable neural populations. Its most secure empirical claims are superiority over listed ZS/FSU peers in the provided private/reference table, strong M1 data efficiency, positive finite-range training-day scaling, offline latency below the data-duration threshold, and consistent ablation support for context-dependent identity and dynamic dropout.

The method should not be described as a solved general neural decoder, a FALCON private leaderboard claim produced by this local stage, a closed-loop-ready clinical system, a zero-calibration method, or a decoder robust to arbitrary unit loss. The conclusion that best matches the evidence is that set-structured neural decoding plus unlabeled calibration-derived identity is a viable and useful design direction for task-internal cross-session continuous motor decoding, with remaining weaknesses on low-shot M2 calibration, heavy population loss, and exact auditability of summarized upstream artifacts.
