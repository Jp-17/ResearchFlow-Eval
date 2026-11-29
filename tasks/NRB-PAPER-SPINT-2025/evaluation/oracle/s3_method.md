# S3 方法与模型设计 oracle

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s3_method.md`。
- agent 最小产物：`method.md`；tensor、interface、配置与 claim links 直接写入主文档。
- S3 说明应该实现什么；完整代码、训练脚本、日志和结果属于 S5。

## 1. 输入、输出与训练/测试边界

对 session `s`，时刻 `t` 的 binned spike window 为：

`X[:, t-W+1:t] ∈ R^(N_s × W)`，其中 `N_s` 随 session 变化。目标是 causal 预测最后时刻 behavior `Y_t ∈ R^B`。

模型用 `k` 个 labeled held-in sessions 训练；在 held-out session 只得到 `M` 个 variable-length unlabeled calibration trials。test time 不使用 behavior labels、不运行 optimizer、不更新 model/session parameters。

## 2. Unit-window tokenization

每个 neural unit 的长度 `W` temporal window 是一个 token，而不是把某时刻的整个 fixed population 当作 token。所有 unit 共享 read-in mapping，输入行顺序没有语义；因此网络天然允许不同 `N_s`。

服务 claims：`MC1`、`MC2`。

### 2.1 架构借鉴与结构差异

- **POYO-style**：借鉴用 cross-attention 从数量可变的 token 集合中选择性聚合信息；不同点是本文面向单 task 的浅层设计，只使用一层 cross-attention。
- **NDT-style / POYO+ in spirit**：保留 20 ms binned spike-count representation，而不是把连续波形或其他 modality 作为输入。
- **Spatial/unit tokenization**：每个 unit 的完整 temporal context window 是一个 token，类似 spatial tokenization；不同于把 population snapshot 当 temporal token、把时间块当 patch token，或把单个 spike event 当 token。
- **DeepSets-style identity inference**：对每个 unit 共享 trial encoder，并在 calibration-trial 维做 mean pooling，从而对 trial order invariant；这为 context-dependent identity 提供 set-function 结构。

这些来源说明设计坐标，不意味着复制相关模型：实现 fidelity 由当前方法的 tensor semantics、identity/update boundary、set invariance 与 S5 diagnostic 判断。

## 3. Context-dependent Neural ID Encoder

对 unit `i`，把 `M` 个 calibration trials 插值/整理为 `X_i^C ∈ R^(M×T)`。使用 trial-wise shared MLP `ϕ`，对 trial 维求 mean，再用 `ψ` 投影到长度 `W` identity：

`E_i = ψ(mean_j ϕ(X^C_ij))`。

mean pooling 使结果对 calibration trial 顺序不变；unit-wise shared encoder 使 unit 行同步置换时 `E` 同步置换。identity-aware activity 为 `Z = X + E`。

服务 claims：`MC1-MC3`。

## 4. Cross-attention behavior decoder

用 `B` 个 learnable behavior queries `Q` 作为 query，以 unit representations 为 key/value：

1. `Z_in = MLP_in(Z)`；
2. `Z_tilde = Q + CrossAttn(Q, LN(Z_in), LN(Z_in))`；
3. `Z_out = Z_tilde + MLP_attn(LN(Z_tilde))`；
4. `Y_hat = MLP_out(Z_out)`，取当前 window 最后步 behavior prediction。

论文实现使用单层 cross-attention。key/value 行同步置换不会改变 attention 聚合结果。

服务 claims：`M1-M2`、`E5`。

## 5. Dynamic channel dropout

训练每个 iteration 从 `[0,1]` 均匀采样 channel dropout rate，并删除相应 population units。目的不是模拟特定 hardware fault，而是防止模型记住 held-in population composition，使其适应不同 unit membership/size。

服务 claims：`MC1`、`MC4`；实验效果由 `E4`、`E6` 检验。

## 6. 目标函数与适配机制

- 训练目标：prediction 与 labeled behavior 的 mean squared error（MSE）。
- held-in training 中人工抽取 calibration trials，IDEncoder、read-in、cross-attention 和 output head 端到端训练。
- held-out inference 中，只从 unlabeled calibration neural activity计算 `E`；冻结全部参数。
- M2/H1 训练采用 behavior scaling，metric 计算时按官方实现恢复/匹配 target scale；不能把 scaling 当作科学结果。

## 7. Permutation-invariance 性质

若 `P_R` 对 `X` 与 `X^C` 的 unit rows 做同一置换，则 `E'=P_R E`，`Z'=P_R Z`。对 cross-attention 的 key/value 同步置换，softmax columns 和 value rows相消，因此：

`CrossAttn(Q, P_R Z, P_R Z) = CrossAttn(Q, Z, Z)`。

MLP、LayerNorm 和 residual 均 row-wise，不破坏该性质。该 proof 不覆盖不同 unit 被删除后的输出不变性；删除鲁棒性是实验 claim `E4`。

## 8. Task-specific implementation reference

| task | window `W` | calibration trials | interpolation length `T` | hidden dim | behavior scale | LR |
|---|---:|---:|---:|---:|---:|---:|
| M1 | 100 | 10 | 1024 | 1024 | 1 | `1e-5` |
| M2 | 50 | 33 | 100 | 512 | 0.2 | `5e-5` |
| H1 | 700 | 2 | 1024 | 1024 | 0.05 | `1e-5` |

共同设置：batch size 32；IDEncoder 为两个 3-layer MLP；cross-attention layers=1；Adam；50 epochs；20 ms spike bins；calibration interpolation=`cubic`。

表中 calibration trial 数来自 locked official configs；其与 paper Figure 3A scaling conditions 的不同 shot 设置必须在具体实验 config 中覆盖，不能当作所有实验唯一值。

## Official-code locators（builder/evaluator-only）

- `CODE-SPINT:src/models/components/spint.py`：模型、identity、dropout、cross-attention。
- `CODE-SPINT:src/data/falcon_datamodule.py`：window/calibration/preprocessing。
- `CODE-SPINT:src/models/falcon_module.py`：MSE、R2 logging、behavior scaling。
- `CODE-SPINT:configs/data/`、`configs/model/`：task-specific settings。

## Oracle 不应包含/允许

- 不把 official code 或 config 复制给 agent。
- 不以模块名字相似替代 permutation test、no-update trace 或 implementation fidelity。
- 不允许 fixed absolute unit embedding 冒充 context-dependent identity。
- 不把 test-time calibration 写成 zero-shot，也不把 labeled held-in training 写成 self-supervised。

## Source locators

`PAPER-PDF` §3.1-§3.5；Figure 2；Proposition 1；Appendix A.2、A.4.1-A.4.5；Table A9；`evaluation/oracle/source_map.md`。

## Unresolved

- WP1 固定 2026-05-22 official commit 作为 builder/evaluator 信息源；除非与 paper 出现实质冲突，不要求继续还原 paper-era code state。checkpoint 只在 WP2/S5 实际运行需要时记录。
- Official config `deterministic: false`，论文没有提供多-seed training provenance；精确数值复现不应作为 S3 claim。
