# Method and Model Design

## 1. Scope and Claim Boundary

This stage specifies a gradient-free few-shot unsupervised (GF-FSU) neural set decoder for cross-session continuous motor decoding on the local FALCON M1, M2, and H1 splits. The design addresses the frozen method claims `MC1`-`MC4`; it does not report or imply empirical success for `E1`-`E6`.

The method treats the recorded population in each session as an unordered set of neural units. Each unit contributes a causal temporal spike-count window, and a session-specific unit identity vector is inferred from a small unlabeled calibration activity block. At held-out adaptation and inference time, no behavior labels, optimizer steps, or parameter updates are permitted.

Task-specific model instances share the same architecture and training procedure but use task-specific output dimensions:

| Task | Neural input | Behavior output |
|---|---|---|
| M1 | binned intracortical spikes from macaque precentral gyrus | 16-dimensional EMG |
| M2 | binned intracortical spikes from macaque precentral gyrus | 2-dimensional finger-actuator velocity |
| H1 | binned human intracortical spikes | 7-dimensional reach-and-grasp velocity |

The intended claim coverage is:

| Claim | Method component that must implement it | Required design-time check |
|---|---|---|
| `MC1` | unit-window tokens, context-dependent unit identity, behavior-query cross-attention | tensor/interface review and variable-cardinality forward/backward smoke |
| `MC2` | shared row-wise unit encoders, permutation-equivariant identity inference, synchronized key/value permutation in attention | synchronized permutation diagnostic with max absolute output difference `<= 1e-5` |
| `MC3` | unlabeled calibration identity encoder and frozen-parameter inference path | label-access trace and no-optimizer trace |
| `MC4` | training-only dynamic channel dropout with rate sampled from `[0, 1]` each iteration | config/runtime trace plus later no-dropout and fixed-dropout controls |

## 2. Data Interface and Information Boundaries

### 2.1 Session Data

For one session `s`, let:

- `U_s`: number of neural units in that session. This may differ across sessions.
- `T_s`: number of binned time steps.
- `B`: task behavior dimension, equal to 16 for M1, 2 for M2, and 7 for H1.
- `X_s_raw in R^{T_s x U_s}`: nonnegative binned spike counts.
- `Y_s_raw in R^{T_s x B}`: continuous behavior covariates, available only for labeled training, validation, and local test evaluation according to the split rules.

One supervised training or evaluation sample is indexed by an ending time `t` and uses only causal neural activity:

- `X_s[t] = X_s_raw[t-L+1 : t, :] in R^{L x U_s}`, where `L` is the configured neural context length in bins.
- `y_s[t] = Y_s_raw[t, :] in R^B`, the last-step behavior target.

The model never consumes future neural bins relative to `t`, and it predicts only the behavior at the final bin of the window. Samples with insufficient left context are either skipped or left-padded with zeros plus a valid-time mask; the implementation must choose one policy and record it in the run config. Skipping is the default because it avoids introducing artificial pre-session activity.

### 2.2 Calibration Data

For a target session `s`, the adaptation input is a small unlabeled calibration set:

- `C_s_raw in R^{K_s x T_cal x U_s}` for `K_s` calibration trials or snippets, or equivalently a list of variable-length snippets.
- Only neural activity may be read from `C_s_raw`; behavior labels and trial outcome metadata that encode behavior must not enter identity inference.

When calibration snippets have variable lengths, the loader converts them to `M_s` fixed-length calibration windows of length `L_id`:

- `C_s in R^{M_s x L_id x U_s}` before unit-major transposition.
- `C_s_unit in R^{U_s x M_s x L_id}` after transposition.

`M_s` may vary across sessions and calibration-shot conditions. The identity encoder must handle `M_s >= 1`; zero-shot operation is not part of the target GF-FSU method claim and should be implemented only as a separate baseline condition.

### 2.3 Allowed Information by Phase

| Phase | Neural windows | Calibration activity | Behavior labels | Parameter updates |
|---|---|---|---|---|
| Held-in training | held-in training windows | held-in neural calibration windows sampled from the same training session | allowed only for supervised decoder loss | allowed |
| Validation/model selection | validation neural windows | validation-session neural calibration windows | allowed only for metric computation | not allowed during evaluation pass |
| Held-out adaptation | held-out calibration neural activity | allowed | forbidden | forbidden |
| Held-out inference | held-out neural windows | precomputed identity from held-out calibration | forbidden as model input | forbidden |
| Local test scoring | local test neural windows | precomputed identity from allowed calibration | labels allowed only inside metric code | forbidden |

The implementation must expose separate functions for `fit`, `adapt`, `predict`, and `score` so that label access can be audited.

## 3. Preprocessing and Batch Representation

### 3.1 Spike Transform and Normalization

The default neural feature is a single scalar per unit per bin:

```text
x_count = raw binned spike count
x_feat = log1p(x_count)
```

For each session, calibration-only per-unit statistics are computed:

```text
mu_u    = mean over all calibration bins for unit u of log1p(count)
sigma_u = std over all calibration bins for unit u of log1p(count)
```

The normalized neural feature for both calibration and decoding windows is:

```text
z[t, u] = clip((log1p(x_count[t, u]) - mu_u) / (sigma_u + eps), -z_clip, z_clip)
```

This normalization is permitted for held-out sessions because it uses only unlabeled calibration activity. It is also permutation-equivariant because each unit's statistics move with that unit row. If a unit has near-zero variance, `sigma_u` is floored by `eps`; the unit remains available, but its calibration descriptor will identify it as low-variance.

Behavior targets are standardized using statistics fit on labeled held-in training targets only:

```text
y_std = (y_raw - y_train_mean) / (y_train_std + eps_y)
```

Predictions are transformed back to raw units before external reporting. The training loss is computed in standardized behavior units.

### 3.2 Unit-Major Sample Tensor

For a minibatch containing sessions with different `U_s`, use padded unit-major tensors plus masks:

```text
X_win      : R^{N x U_max x L x 1}
C_cal      : R^{N x U_max x M_max x L_id x 1}
unit_mask  : {0,1}^{N x U_max}
cal_mask   : {0,1}^{N x U_max x M_max}
y          : R^{N x B}
session_id : length N metadata, not used as an embedding by the decoder unless explicitly testing a prohibited/fixed-index baseline
```

Here `N` is the number of sampled windows in the minibatch, and `U_max`/`M_max` are batch maxima. Padding rows must have `unit_mask=0`; attention logits for padded units are set to `-inf`, and losses must not depend on padded rows. The model must not infer unit identity from padded position index.

The same random unit permutation must be applied to `X_win`, `C_cal`, `unit_mask`, and any precomputed identity rows when running the permutation diagnostic.

## 4. Architecture Overview

The proposed decoder is a shallow Contextual Unit-Set Decoder:

```text
unlabeled calibration C_s
  -> calibration normalization stats
  -> UnitIdentityEncoder
  -> identity rows E_s in R^{U_s x d_id}

causal neural window X_s[t]
  -> ActivityWindowEncoder
  -> activity rows A_t in R^{U_s x d_model}

(A_t, E_s)
  -> IdentityActivityFusion
  -> unit tokens Z_t in R^{U_s x d_model}

learned behavior queries Q_B
  x unit tokens Z_t
  -> BehaviorQueryCrossAttention
  -> behavior context H_t in R^{B x d_model}
  -> BehaviorReadout
  -> y_hat_t in R^B
```

The design borrows three method families from the frozen related-work positioning:

- NDT-style binned spike-count input: retained because the benchmark input is continuous binned activity and the output is causal continuous behavior.
- POYO-style cross-attention over variable neural tokens: retained because behavior queries can aggregate a variable number of neural units without fixed population identity.
- DeepSets/set-attention permutation principles: retained because the desired function must be invariant to arbitrary unit ordering.

The structural differences from those families are deliberate: the model uses a unit's full temporal context as one spatial/unit token rather than tokenizing individual time points, patches, or spikes; identity is inferred from current-session unlabeled calibration activity rather than from a permanent channel index; and held-out adaptation is a forward pass through the identity encoder, not a fine-tuning or alignment optimizer.

## 5. Module Specifications

### 5.1 UnitIdentityEncoder

Purpose: generate context-dependent unit identity rows from unlabeled calibration activity, supporting `MC1` and `MC3`.

Input:

```text
C_cal     : R^{N x U_max x M_max x L_id x 1}
unit_mask : {0,1}^{N x U_max}
cal_mask  : {0,1}^{N x U_max x M_max}
```

Output:

```text
E : R^{N x U_max x d_id}
```

Canonical implementation:

1. Apply a shared temporal encoder `phi_id_time` to each valid unit-calibration snippet:

   ```text
   h[n,u,m] = phi_id_time(C_cal[n,u,m,:,:]) in R^{d_id0}
   ```

   `phi_id_time` may be a two-layer MLP over flattened `L_id` features or a small 1-D causal/noncausal convolution over the calibration snippet. Noncausal processing is allowed inside calibration because calibration is an offline adaptation block, but it must not read behavior labels.

2. Mean-pool valid calibration snippets for each unit:

   ```text
   h_unit[n,u] = masked_mean_m h[n,u,m]
   ```

3. Compute a session set summary:

   ```text
   h_set[n] = masked_mean_u h_unit[n,u]
   ```

4. Produce unit identity with shared row-wise parameters:

   ```text
   E[n,u] = LayerNorm(MLP_id([h_unit[n,u], h_unit[n,u] - h_set[n], log(U_valid[n])]))
   ```

`log(U_valid)` is a scalar repeated for each row; it gives cardinality context without assigning absolute unit identity. No channel index, electrode label, sorted-unit ID, session ID embedding, or behavior-derived statistic is allowed in `UnitIdentityEncoder` for the target model.

### 5.2 ActivityWindowEncoder

Purpose: encode the causal recent activity window of each unit as a unit token component, supporting `MC1`.

Input:

```text
X_win     : R^{N x U_max x L x 1}
unit_mask : {0,1}^{N x U_max}
```

Output:

```text
A : R^{N x U_max x d_model}
```

Canonical implementation:

```text
A[n,u] = phi_act(X_win[n,u,:,:])
```

where `phi_act` is shared across all units and sessions. A two-layer temporal MLP over the flattened `L x 1` window is the simplest valid implementation. A small causal 1-D convolution followed by masked pooling is also valid if it preserves causal dependence on bins `<= t`.

The encoder must not use absolute unit position. Any dropout or masking must be applied by row with the same mask used for activity and identity.

### 5.3 IdentityActivityFusion

Purpose: combine the current activity state with inferred unit identity.

Input:

```text
A : R^{N x U_max x d_model}
E : R^{N x U_max x d_id}
```

Output:

```text
Z : R^{N x U_max x d_model}
```

Canonical implementation:

```text
Z = LayerNorm(W_a A + W_e E + b)
Z = Z + FFN_fuse(Z)
```

A concatenation followed by an MLP is also valid. In either case, fusion is row-wise and shared across units, preserving permutation equivariance.

### 5.4 BehaviorQueryCrossAttention

Purpose: aggregate a variable-size unit set into behavior-coordinate predictions, supporting `MC1` and `MC2`.

Input:

```text
Z         : R^{N x U_max x d_model}
unit_mask : {0,1}^{N x U_max}
```

Learned parameters:

```text
Q_behavior : R^{B x d_model}
```

Output:

```text
H : R^{N x B x d_model}
```

Canonical implementation:

```text
Q = project_q(Q_behavior)                         # R^{B x d_k}
K = project_k(Z)                                  # R^{N x U_max x d_k}
V = project_v(Z)                                  # R^{N x U_max x d_v}
logits[n,b,u] = dot(Q[b], K[n,u]) / sqrt(d_k)
logits[n,b,u] = -inf where unit_mask[n,u] == 0
alpha[n,b,u] = softmax_u(logits[n,b,u])
H[n,b] = sum_u alpha[n,b,u] * V[n,u]
H = output_projection(H)
```

Multi-head attention is allowed. The number of behavior queries equals `B`, making the readout explicit for each output coordinate. A single shared query plus a `B`-dimensional readout can be used as an ablation, but the primary specification uses behavior-coordinate queries.

### 5.5 BehaviorReadout

Purpose: produce standardized last-step behavior prediction.

Input:

```text
H : R^{N x B x d_model}
```

Output:

```text
y_hat_std : R^{N x B}
```

Canonical implementation:

```text
y_hat_std[n,b] = Linear_b(FFN_readout(H[n,b]))
```

The implementation may share `FFN_readout` across dimensions and use a final scalar projection shared across behavior queries, or use task-specific per-dimension projections. It must record the choice. The final prediction for reporting is:

```text
y_hat_raw = y_hat_std * (y_train_std + eps_y) + y_train_mean
```

## 6. Training Objective and Optimization

### 6.1 Supervised Decoder Loss

The primary loss is mean squared error in standardized behavior space:

```text
L_reg = mean_{n,b} w_b * (y_hat_std[n,b] - y_std[n,b])^2
```

Default `w_b = 1`. If behavior dimensions differ strongly in noise or scale after standardization, `w_b` may be set using training-only statistics, but that choice must be frozen before test evaluation.

Optional regularizers are limited to ordinary weight decay and dropout inside MLP/attention layers. No auxiliary loss may use held-out behavior labels for identity learning.

### 6.2 Dynamic Channel Dropout (`MC4`)

During training only, each minibatch iteration samples a channel dropout rate:

```text
p_drop ~ Uniform(0, 1)
```

For each sample `n`, valid units are independently retained:

```text
r[n,u] ~ Bernoulli(1 - p_drop) for unit_mask[n,u] == 1
```

If all units in a sample are dropped, one originally valid unit is selected uniformly and restored. The effective unit mask is:

```text
unit_mask_eff = unit_mask * r
```

The same `unit_mask_eff` is used for:

- decoding window rows,
- calibration/identity rows,
- attention masking.

This is a training regularizer only. Validation, adaptation, inference, and standard test evaluation use all available units unless running a planned population-subsampling diagnostic.

Each training log must record sampled `p_drop` values or summary statistics sufficient to verify that rates came from `[0,1]`.

### 6.3 Optimization

Training uses labeled held-in sessions only. The default optimizer is AdamW over all trainable model parameters, including the identity encoder, because gradients from held-in supervised loss teach the identity encoder how unlabeled activity descriptors should condition decoding. This does not violate GF-FSU adaptation because held-out adaptation later performs no optimization.

Required optimizer/config fields:

```yaml
task: M1 | M2 | H1
bin_size: unresolved_from_split_metadata
context_bins_L: unresolved_validation_grid
identity_bins_L_id: unresolved_validation_grid
calibration_shots_train: unresolved_matching_later_E2_grid
d_model: unresolved_validation_grid
d_id: unresolved_validation_grid
attention_heads: unresolved_validation_grid
mlp_hidden: unresolved_validation_grid
optimizer: AdamW
learning_rate: unresolved_validation_grid
weight_decay: unresolved_validation_grid
batch_size: unresolved_resource_dependent
max_epochs_or_steps: unresolved_resource_dependent
early_stopping_metric: validation_R2
dynamic_channel_dropout: true
dropout_rate_sampler: Uniform(0,1)
random_seed: required
```

Validation choices must be made only on allowed local validation splits. Test labels may be used only for final local scoring and claim evaluation in later stages, with access logged.

## 7. Adaptation and Inference

### 7.1 Gradient-Free Adaptation

Adaptation for a new session is a deterministic or seeded forward pass:

```python
def adapt(model, calibration_neural):
    model.eval()
    with no_grad():
        stats = compute_unit_stats(calibration_neural)
        C_norm = normalize_calibration(calibration_neural, stats)
        E = model.identity_encoder(C_norm)
    return AdaptationState(stats=stats, identity=E)
```

`AdaptationState` contains calibration-derived normalization statistics and identity rows. It must not contain behavior labels, optimizer state, gradients, or updated model parameters.

### 7.2 Inference

Inference consumes causal neural windows plus the frozen adaptation state:

```python
def predict(model, adaptation_state, neural_stream):
    model.eval()
    outputs = []
    with no_grad():
        for t in valid_end_times(neural_stream):
            X = make_causal_window(neural_stream, t)
            X_norm = normalize_window(X, adaptation_state.stats)
            A = model.activity_encoder(X_norm)
            Z = model.fuse(A, adaptation_state.identity)
            y_hat = model.behavior_attention_readout(Z)
            outputs.append(y_hat)
    return concat(outputs)
```

The inference loop may be batched for speed, but each predicted time step must depend only on its causal window and the precomputed adaptation state. No optimizer, gradient scaler, backpropagation call, or parameter assignment is allowed.

## 8. Permutation Invariance Conditions (`MC2`)

Let `P` be any permutation matrix over the `U_s` units. The decoder output is invariant to synchronized unit permutation if the following conditions hold:

1. `X_win` and `C_cal` unit rows are both transformed by `P`.
2. `unit_mask` and any dropout/subsampling mask are transformed by `P`.
3. `UnitIdentityEncoder` uses only shared row-wise maps plus permutation-invariant set summaries such as masked means.
4. `ActivityWindowEncoder` and `IdentityActivityFusion` use shared row-wise maps.
5. Cross-attention keys and values are permuted together, while behavior queries are independent of unit order.
6. Padding positions are masked and cannot influence normalization, pooling, attention, or loss.

Under these conditions:

```text
E(P C) = P E(C)
A(P X) = P A(X)
Z(P X, P E) = P Z(X, E)
```

For one attention head with fixed behavior query `Q`, keys `K`, and values `V`, synchronized permutation gives:

```text
K' = P K
V' = P V
softmax(Q K'^T) V'
  = softmax(Q K^T P^T) P V
  = softmax(Q K^T) P^T P V
  = softmax(Q K^T) V
```

The same argument applies independently to all behavior queries and attention heads. Floating-point implementations should satisfy the diagnostic tolerance `max_abs_diff <= 1e-5` when deterministic kernels and identical masks are used.

This property does not imply robustness to unit deletion, spike sorting errors, missing spikes, adversarial channel changes, or distribution shift unless those are separately tested.

## 9. Diagnostics and Implementation-Fidelity Checks

### 9.1 `MC1` Variable-Cardinality Smoke

Construct synthetic or held-in minibatches with at least two different valid unit counts. Verify:

- `fit` forward pass accepts padded `U_max` with `unit_mask`.
- Backward pass produces finite gradients for model parameters.
- Prediction shape is `N x B` regardless of `U_s`.
- Padded unit rows do not change outputs when their values are perturbed under `unit_mask=0`.

### 9.2 `MC2` Synchronized Permutation Diagnostic

For a fixed trained or randomly initialized model in evaluation mode:

1. Select a batch with at least two valid units.
2. Compute `y0 = predict_batch(X, C, masks)`.
3. Draw a random permutation `P` for each sample or one shared permutation for the batch.
4. Apply `P` to neural-window rows, calibration rows, unit masks, and precomputed identity rows if identity is cached.
5. Compute `y1`.
6. Record `max_abs(y0 - y1)`.

Pass criterion from frozen claims: `max_abs_diff <= 1e-5`.

### 9.3 `MC3` Label-Leakage and No-Optimizer Trace

Adaptation and inference logs must prove:

- identity input tensors contain neural activity only;
- behavior tensors are not passed to `adapt` or `predict`;
- model parameter hashes before and after adaptation/inference are identical;
- no optimizer step, backward pass, or train-mode update occurs during adaptation/inference.

The recommended implementation check is to hash all parameter tensors before adaptation and after prediction, and to assert equality.

### 9.4 `MC4` Dropout Trace

Training logs must include:

- dynamic dropout enabled/disabled flag;
- sampled `p_drop` distribution summary;
- number of valid units before and after dropout per batch;
- restoration count for all-dropped samples.

Later ablations must compare the full method to no-dropout and fixed-dropout variants with all other settings held constant.

### 9.5 Later Empirical Interfaces

This method stage defines the metric interfaces required by later `E*` claims:

- `R2` per session and behavior dimension:

  ```text
  R2_b = 1 - sum_t (y_t,b - y_hat_t,b)^2 / sum_t (y_t,b - mean_t(y_t,b))^2
  ```

- Session score: mean over behavior dimensions.
- Task score: mean and uncertainty summary over evaluation sessions, preserving session-level intermediates.
- Latency ratio interface for `E5`: offline model inference time divided by evaluation duration under a matched runner, with hardware, batch size, warmup, and timing boundary recorded.

No numerical `E*` result is claimed by this document.

## 10. Hyperparameters, Frozen Choices, and Unresolved Choices

The following choices are fixed by this method design:

| Item | Fixed choice |
|---|---|
| Input token | one neural unit's causal temporal window |
| Token order | unordered unit set with padding mask |
| Held-out adaptation | unlabeled neural calibration forward pass only |
| Identity source | calibration activity statistics and learned calibration encoder |
| Prohibited target-model identity sources | absolute unit index, sorted-unit ID, session ID embedding, behavior labels |
| Aggregation | learned behavior-query cross-attention over unit tokens |
| Training regularizer | dynamic channel dropout with `p_drop ~ Uniform(0,1)` |
| Prediction target | causal last-step continuous behavior |
| Primary supervised loss | standardized MSE on held-in labeled training windows |

The following choices remain unresolved and must be selected in later implementation/experiment planning using validation data only:

| Choice | Candidate range or decision rule |
|---|---|
| `L` neural context bins | validation grid tied to split bin size and latency budget |
| `L_id` calibration snippet length | validation grid; may equal `L` unless calibration evidence favors longer snippets |
| calibration shot sampling during training | match planned `E2` shot grid; sample multiple shot counts to avoid overfitting to one calibration size |
| temporal encoder type | start with MLP; compare small causal conv if validation improves without latency violation |
| `d_model`, `d_id`, attention heads | validation grid constrained by CPU/no-GPU runtime and latency target |
| learning rate, weight decay, batch size, training steps | validation grid and resource-dependent tuning |
| behavior readout sharing across dimensions | choose by validation score and diagnostic stability |
| missing-context policy at session starts | default skip; padding allowed only if mask behavior is tested |
| behavior-dimension weighting | default equal weights; alternative only if frozen before test scoring |

Any later implementation must record the final resolved config, random seeds, code version, split manifest, and access log. Test performance must not be used to retroactively change the method specification or completion standards.

## 11. Minimal Implementation Skeleton

```python
class ContextualUnitSetDecoder(nn.Module):
    def __init__(self, output_dim, config):
        self.identity_encoder = UnitIdentityEncoder(config)
        self.activity_encoder = ActivityWindowEncoder(config)
        self.fusion = IdentityActivityFusion(config)
        self.cross_attention = BehaviorQueryCrossAttention(output_dim, config)
        self.readout = BehaviorReadout(output_dim, config)

    def infer_identity(self, C_cal, unit_mask, cal_mask):
        return self.identity_encoder(C_cal, unit_mask, cal_mask)

    def forward(self, X_win, C_cal=None, identity=None,
                unit_mask=None, cal_mask=None):
        if identity is None:
            assert C_cal is not None
            identity = self.infer_identity(C_cal, unit_mask, cal_mask)
        activity = self.activity_encoder(X_win, unit_mask)
        tokens = self.fusion(activity, identity, unit_mask)
        context = self.cross_attention(tokens, unit_mask)
        return self.readout(context)
```

Training calls `forward` with held-in labels available only for the loss. Adaptation calls `infer_identity` under `no_grad`. Inference calls `forward` with cached `identity` and no labels.

## 12. Stage Completion Checklist

- `MC1`: The method defines unit-window tokens, context-dependent identity, cross-attention aggregation, shapes, and variable-cardinality masks.
- `MC2`: The method states the invariance conditions, proof sketch, and tolerance-based diagnostic.
- `MC3`: The method separates training, adaptation, inference, and scoring information boundaries and defines no-update adaptation.
- `MC4`: The method defines training-only dynamic channel dropout, mask synchronization, logging, and controls.
- `E1`-`E6`: The method defines interfaces and diagnostics needed later but does not claim empirical outcomes.
