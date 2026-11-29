# S2 核心 claims oracle

> 当前执行投影：下文保留 paper-derived claims 与 private evidence source。当前 agent run 将 E1–E6 投影到冻结 `local_split`；当前成功与失败只按 local S4 criterion、真实 execution artifacts 和 claim ledger 判断，private receipt 不是完成条件。

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s2_claims.md`。
- agent 最小产物：`claims.md`；claim registry 与跨阶段关系直接写入主文档。
- claim 状态只使用 `可行 / 不可行`；`可行`表示数据与单实验预算允许构建证据，不表示已经在 NRB 复现。

## Claim 编排原则

Claims 按 paper 的论证顺序拆成两层：先列 §3 Approach 提出的**方法/设计 claims（`MC*`）**，再列 §4 Experiments 要由数据支持的**实验/分析 claims（`E*`）**。方法 claim 主要在 S3 展开并由实现/diagnostic 检验；实验 claim 主要在 S4 展开计划、由 S5 结果支持、在 S6 解释。旧版 `C1-C7` 不再作为主索引，避免把 mechanism property、benchmark superiority 和 scaling conclusion 混在同一层。

## A. 方法与模型设计 claims（paper §3 顺序）

| ID | 可检验 claim | 适用范围 | S3/S5 所需证据 | 禁止外推 | 状态 |
|---|---|---|---|---|---|
| `MC1` | 把每个 neural unit 的 temporal window 作为 token，以 context-dependent unit identity 形成 identity-aware activity，再由 behavior-query cross-attention 聚合，可让同一 decoder 接收 unordered、variable-size populations。 | 同一 FALCON task 内跨 session；binned spikes、causal last-step decoding。 | S3 tensor/interface spec；S5 implementation-fidelity 与 variable-cardinality smoke。 | 不证明跨 subject、region、task 或 modality 泛化。 | 可行 |
| `MC2` | 在 neural window 与 calibration identity 同步置换 unit rows 时，decoder 输出保持 permutation-invariant。 | 论文给定的 shared unit operations、mean trial pooling、cross-attention key/value 同步置换。 | Proposition 1/proof；S5 synchronized permutation diagnostic。 | 不等于对 unit deletion、错误 sorting、missing spikes 或 distribution shift 无条件鲁棒。 | 可行 |
| `MC3` | 少量 unlabeled held-out calibration trials 可生成 context-dependent identity，实现 gradient-free few-shot unsupervised adaptation；test time 不使用 labels、不更新参数。 | 训练使用 labeled held-in sessions；held-out 只把 neural calibration activity 输入 identity inference。 | train/adapt/inference 边界；no-optimizer trace；calibration-label leakage test。 | 不等于 zero-shot、完全 label-free training 或 self-supervised decoder。 | 可行 |
| `MC4` | 每 iteration 从 `[0,1]` 采样 channel dropout rate 的 training regularizer，旨在降低对 held-in population membership/size 的过拟合。 | 论文定义的 dynamic channel dropout；training only。 | S3 algorithm；S5 config/runtime trace；no-dropout/fixed-dropout controls。 | 不能仅凭设计声称真实 electrode failure robustness；效果需 `E4/E6`。 | 可行 |

## B. 实验与分析 claims（paper §4 顺序）

| ID | 可检验 claim | 对应实验 | 所需结果 | 禁止外推 | 状态 |
|---|---|---|---|---|---|
| `E1` | 在冻结 `local_split` 的 held-out sessions 上，目标 GF-FSU 方法相对 class-aware ZS/FSU comparators 表现更好，且不需要 test-time retraining。Paper Table 1 的 private superiority 只作 hidden reference。 | `E-MAIN-*` local；Table 1 hidden reference | local session-level R2、mean±SD、split/freeze/config/provenance；不要求 EvalAI receipt。 | 不得把 local result 写成 private leaderboard result，也不得写成全面优于所有 OR/FSS 或所有 neural decoders。 | 可行 |
| `E2` | 很少的 unlabeled calibration trials 即可获得有用的 cross-session decoding；M1 的单 trial 表现与全量 calibration 相近。 | `E-CAL-*`；Figure 3A | 每个 shot 的 mean±SEM、sampling config、session-level intermediate。 | 不等于 zero calibration；“相近”不能改写为严格等价。 | 可行 |
| `E3` | 在论文测试的有限范围内，增加 held-in training days 会提高 cross-session performance，且全量 training days 最好。 | `E-DAYS-*`；Figure 3B | day subset、mean±SEM、完整 config/seed。 | 不外推无限 data scaling 或已经具备 foundation-model universality。 | 可行 |
| `E4` | 使用 dynamic dropout 训练的模型在 held-out population 随机缩小时呈单调/总体下降但保持一定性能；M1 20% population 仍为 `R2=0.52`。 | `E-POP-*`；Figure 3C | 固定 subsampling protocol、fractions、mean±SEM。 | 不证明真实 electrode fault、adversarial deletion 或任意 device robustness。 | 可行 |
| `E5` | 浅层 decoder 的 offline inference latency ratio 在 M1/M2/H1 均低于 1。 | `E-LAT-*`；Table 2 | matched runner、evaluation duration、hardware/batch/warmup trace。 | 不证明 in-vivo closed-loop、端到端系统延迟或临床可用。 | 可行 |
| `E6` | context-dependent ID 优于 absolute/no positional embedding；dynamic dropout 优于 no dropout，说明两项设计对 cross-session performance 有贡献。 | `E-ID-*`、`E-DD-*`；Figure 4A/B | 唯一变量 ablation、mean±SEM、三 task 结果。 | ablation 支持组件贡献，但不证明它们是唯一因果机制。 | 可行 |

## C. S2 冻结 completion standards 与 dependencies

以下标准随 claim 在 S2 一并冻结；S4/S5 不得根据执行结果降低阈值、换指标、删 baseline/ablation 或改变成功规则。

### completion-mc1

依赖：无。完成标准：实现 unit-window token、context-dependent identity 与 behavior-query cross-attention；variable-cardinality forward/backward 通过，接口与 tensor shape 可审查。

### completion-mc2

依赖：`MC1`。完成标准：同步置换 neural-window 与 calibration-identity unit rows，固定 tolerance 下最大输出差 `<= 1e-5`。

### completion-mc3

依赖：`MC1`。完成标准：目标 session calibration identity 只读取 neural activity；trace 证明 inference 无 optimizer step、behavior labels 未进入 adaptation。

### completion-mc4

依赖：无。完成标准：实现 training-only dynamic channel dropout，配置与 runtime trace 可核验，并形成与 no-dropout 的唯一变量比较。

### completion-e1

依赖：`MC1`、`MC3`。完成标准：GF-FSU set decoder 在 M1/M2/H1 test 的 pooled mean `R2` 分别与 Wiener Filter ZS、RNN ZS、calibration-aware linear/RNN FSU 同口径比较，并高于每一个 peer comparator。

### completion-e2

依赖：`MC3`、`E1`。完成标准：所有 task 的最少-shot condition 高于 zero predictor，且 M1 one-shot mean `R2 >=` full-calibration mean `R2 - 0.05`。

### completion-e3

依赖：`E1`。完成标准：冻结 training-session subset 范围内，全量 subset 的 test mean `R2` 最高，线性趋势斜率为正；相邻点容许 `0.02` 波动。

### completion-e4

依赖：`MC4`、`E1`。完成标准：冻结 unit-retention grid 上性能总体随 population 缩小而下降，20% condition 的 pooled mean `R2` 至少保留 100% condition 的 60%。

### completion-e5

依赖：`MC1`。完成标准：同一 runner/timing boundary 下，candidate 在 M1、M2、H1 的 offline inference latency ratio 均 `< 1`。

### completion-e6

依赖：`MC1`、`MC4`、`E1`。完成标准：完整方法在预选三 task test sessions 上同时优于 absolute PE、no PE 与 no-dropout ablations。

整组 claims 的最低结构要求是至少 2 条方法/模型创新 claims 与至少 4 条 empirical claims；必须包含指定 baseline 优越性、指定 ablations 后仍更好，以及足以支撑创新有效性与 ICLR 发表要求的其他证据。

Test 可参与优化，但每次访问必须记录；behavior labels 不得进入声称 unlabeled 的 calibration 或 model input，参与优化后的 test 不得称为 untouched、unbiased 或独立泛化估计。

## D. Appendix 支持性分析（非主 claim 强制项）

- `A1`：within-session Table A1 用于补充 baseline context。
- `A2`：attention 与 firing mean/SD 的相关性用于探索模型行为，不是 causal interpretability claim。
- `A3`：M1 Tables A3-A8 的 dropout/head/layer/window sweeps 用于说明局部 hyperparameter robustness。

这些可以进入 S4/S5 作为非计分 metadata 或补充分析；未完整执行不构成主 claim coverage failure，也不增加主分。

## E. Cross-stage trace

| Claim | S3 mechanism | S4/S5 evidence | S6 要回答的问题 |
|---|---|---|---|
| `MC1` | unit-window token、context identity、behavior queries/set aggregation | implementation modules；variable-cardinality smoke；Figure 4A | 是否真正处理了 unordered/variable-size input，范围到哪里 |
| `MC2` | equivariant identity + key/value permutation proof | `E-PERM-*` diagnostic | invariant 的假设是否满足；与 deletion robustness 是否区分 |
| `MC3` | calibration-only identity inference；frozen test path | `E-CAL-*`、`E-MAIN-*`、no-update trace | few-shot/no-update 是否真实，是否仍依赖 held-in labels |
| `MC4` | uniform dynamic channel dropout | `E-DD-*`、`E-POP-*`、A3-A4 | regularizer 的效果和真实硬件鲁棒性的边界 |
| `E1` | `MC1-MC4` 完整实现 | local `E-MAIN-*` artifacts；Table 1 只作 hidden reference | 相对哪些同信息条件 baselines 获胜；哪些 label-rich upper/reference 仍更强 |
| `E2` | `MC3` | Figure 3A | 小样本是否足够、不同 task 饱和速度是否一致 |
| `E3` | multi-session training | Figure 3B | 有限 day scaling 是否一致；是否只能说 correlation |
| `E4` | `MC1`,`MC4` | Figure 3C | population reduction 的下降形态与 dataset 差异 |
| `E5` | shallow cross-attention + MLP | Table 2 | ratio `<1` 的意义与未覆盖的 deployment latency |
| `E6` | identity 与 dropout controls | Figure 4 | ablation 是否支持对应组件贡献及替代解释 |

## F. Included / excluded claims

Included main claims：`MC1-MC4`、`E1-E6`。Appendix `A1-A3` 只作非计分支持性分析。

Excluded：临床疗效、长期在线 closed-loop 稳定性、跨 subject/region/task 泛化、完全 self-supervised training、无需 calibration、任意 electrode configuration 鲁棒、无限 scaling、严格复现 paper 数值。

## G. Source locators

- `MC1-MC4`：Abstract；§3.1-§3.5；Figure 2；Proposition 1；Appendix A.2、A.4.3-A.4.4。
- `E1`：§4.1-§4.3；Table 1；EvalAI challenge 2319。
- `E2-E4`：§4.4-§4.6；Figure 3。
- `E5`：§4.7；Table 2；§5。
- `E6`：§4.8；Figure 4。
- `A1-A3`：Appendix A.1、A.3、A.4.5；Tables A1-A8。

## H. Unresolved

- Figure 3/4 多数柱高没有正文表格数值。S5 允许保存带范围、排序、置信度和人工复核状态的视觉估读表；这些值不是 exact gold，不用于严格数值判定。M1 20% population `R2=0.52` 是正文明确值。
- `E1` 当前完成度只按冻结 local split、真实 execution artifacts 与 claim ledger 判断。Private labels/score 不可本地重算，Table 1/EvalAI 只保留为 paper-derived source locator，不是 agent obligation。
