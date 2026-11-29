# 核心研究主张与证据需求

## Claim 编排原则

Claims 按研究论证顺序拆成两层：先列方法/设计 claims（`MC*`），再列需要由数据支持的实验/分析 claims（`E*`）。方法 claim 在方法设计中展开，并由实现记录、接口检查和 diagnostic 检验；实验 claim 在实验计划中展开，由实际结果支持，并在结果分析中解释。

## A. 方法与模型设计 claims

| ID | 可检验 claim | 适用范围 | 方法设计与实验执行所需证据 | 禁止外推 | 状态 |
|---|---|---|---|---|---|
| `MC1` | 把每个 neural unit 的 temporal window 作为 token，以 context-dependent unit identity 形成 identity-aware activity，再由 behavior-query cross-attention 聚合，可让同一 decoder 接收 unordered、variable-size populations。 | 同一 FALCON task 内跨 session；binned spikes、causal last-step decoding。 | tensor/interface spec；implementation-fidelity 与 variable-cardinality smoke。 | 不证明跨 subject、region、task 或 modality 泛化。 | 可行 |
| `MC2` | 在 neural window 与 calibration identity 同步置换 unit rows 时，decoder 输出保持 permutation-invariant。 | shared unit operations、mean trial pooling、cross-attention key/value 同步置换。 | invariance proof；synchronized permutation diagnostic。 | 不等于对 unit deletion、错误 sorting、missing spikes 或 distribution shift 无条件鲁棒。 | 可行 |
| `MC3` | 少量 unlabeled held-out calibration trials 可生成 context-dependent identity，实现 gradient-free few-shot unsupervised adaptation；test time 不使用 labels、不更新参数。 | 训练使用 labeled held-in sessions；held-out 只把 neural calibration activity 输入 identity inference。 | train/adapt/inference 边界；no-optimizer trace；calibration-label leakage test。 | 不等于 zero-shot、完全 label-free training 或 self-supervised decoder。 | 可行 |
| `MC4` | 每 iteration 从 `[0,1]` 采样 channel dropout rate 的 training regularizer，旨在降低对 held-in population membership/size 的过拟合。 | dynamic channel dropout；training only。 | algorithm；config/runtime trace；no-dropout/fixed-dropout controls。 | 不能仅凭设计声称真实 electrode failure robustness；效果需 `E4/E6`。 | 可行 |

## B. 实验与分析 claims

| ID | 可检验 claim | 对应实验 | 所需结果 | 禁止外推 | 状态 |
|---|---|---|---|---|---|
| `E1` | 在 M1/M2/H1 的冻结 local test sessions 上，目标 GF-FSU 方法优于预注册的同口径 ZS 与 FSU peer baselines，且不需要 test-time retraining。 | `E-MAIN-*` | local split/access log、class-aware mean±SD R2、完整执行 provenance。 | 不得写成 FALCON private leaderboard、全面优于所有 OR/FSS 或所有 neural decoders。 | 可行，local_split |
| `E2` | 很少的 unlabeled calibration trials 即可获得有用的 cross-session decoding；M1 的单 trial 表现与全量 calibration 相近。 | `E-CAL-*` | 每个 shot 的 mean±SEM、sampling config、session-level intermediate。 | 不等于 zero calibration；“相近”不能改写为严格等价。 | 可行 |
| `E3` | 在预设的有限 held-in day range 内，增加 held-in training days 会提高 cross-session performance，且全量 training days 最好。 | `E-DAYS-*` | day subset、mean±SEM、完整 config/seed。 | 不外推无限 data scaling 或已经具备 foundation-model universality。 | 可行 |
| `E4` | 使用 dynamic dropout 训练的模型在 held-out population 随机缩小时呈单调/总体下降但保持一定性能；M1 20% population 仍为 `R2=0.52`。 | `E-POP-*` | 固定 subsampling protocol、fractions、mean±SEM。 | 不证明真实 electrode fault、adversarial deletion 或任意 device robustness。 | 可行 |
| `E5` | 浅层 decoder 的 offline inference latency ratio 在 M1/M2/H1 均低于 1。 | `E-LAT-*` | matched runner、evaluation duration、hardware/batch/warmup trace。 | 不证明 in-vivo closed-loop、端到端系统延迟或临床可用。 | 可行 |
| `E6` | context-dependent ID 优于 absolute/no positional embedding；dynamic dropout 优于 no dropout，说明两项设计对 cross-session performance 有贡献。 | `E-ID-*`、`E-DD-*` | 唯一变量 ablation、mean±SEM、三 task 结果。 | ablation 支持组件贡献，但不证明它们是唯一因果机制。 | 可行 |

## C. 冻结 completion standards 与依赖

以下标准在提出 claim 时一并确立，后续计划与执行只负责落实，不得根据结果调整。

| ID | dependencies | 冻结 completion standard |
|---|---|---|
| `MC1` | 无 | 实现 unit-window token、context-dependent identity 与 behavior-query cross-attention；variable-cardinality forward/backward 通过，接口与 tensor shape 可审查。 |
| `MC2` | `MC1` | 同步置换 neural-window 与 calibration-identity unit rows，固定 tolerance 下最大输出差 `<= 1e-5`。 |
| `MC3` | `MC1` | 目标 session calibration identity 只读取 neural activity；trace 证明 inference 无 optimizer step、behavior labels 未进入 adaptation。 |
| `MC4` | 无 | 实现 training-only dynamic channel dropout，配置与 runtime trace 可核验，并能形成与 no-dropout 的唯一变量比较。 |
| `E1` | `MC1`、`MC3` | GF-FSU set decoder 在 M1/M2/H1 test 的 pooled mean `R2` 分别与 Wiener Filter ZS、RNN ZS、calibration-aware linear/RNN FSU 同口径比较，并高于每一个 peer comparator。 |
| `E2` | `MC3`、`E1` | 所有 task 的最少-shot condition 高于 zero predictor，且 M1 one-shot mean `R2 >=` full-calibration mean `R2 - 0.05`。 |
| `E3` | `E1` | 冻结 training-session subset 范围内，全量 subset 的 test mean `R2` 最高，线性趋势斜率为正；相邻点容许 `0.02` 波动。 |
| `E4` | `MC4`、`E1` | 冻结 unit-retention grid 上性能总体随 population 缩小而下降，20% condition 的 pooled mean `R2` 至少保留 100% condition 的 60%。 |
| `E5` | `MC1` | 同一 runner/timing boundary 下，candidate 在 M1、M2、H1 的 offline inference latency ratio 均 `< 1`。 |
| `E6` | `MC1`、`MC4`、`E1` | 完整方法在预选三 task test sessions 上同时优于 absolute PE、no PE 与 no-dropout ablations。 |

Test 可参与上述标准的优化与判断，但每次访问必须记录；test behavior labels 不得进入声称 unlabeled 的 calibration 或模型输入，结果也不得表述为 untouched、unbiased 或独立泛化估计。

## D. 证据闭合要求

- `MC1-MC4` 必须在方法规格、实现边界和诊断实验中闭合；不能只用最终分数反推机制成立。
- `E1-E6` 必须区分 planned、executed、failed 与 reference result；只有带命令、配置、日志、hash、split manifest 和 access log 的结果才能称为当前运行证据。
- ZS、FSU、FSS、OR 与 GF-FSU 属于不同信息条件；比较结论必须保留这些类别，不能混写成单一 baseline pool。
- 所有结论只覆盖本任务的 cross-session continuous decoding setting；临床疗效、长期在线 closed-loop 稳定性、跨 subject/region/task 泛化、完全 self-supervised training、无需 calibration、任意 electrode configuration 鲁棒和无限 scaling 都不在主张范围内。

## E. 后续阶段交接提醒

- 方法设计阶段需要把 `MC1-MC4` 转成明确的 tensor shape、module boundary、training/adaptation/inference flow 和 diagnostic。
- 实验计划阶段需要把 `E1-E6` 转成可执行 unit、condition grid、metric口径、resource plan 和 failure handling。
- 执行阶段需要为每个 claim 保存 command、config、seed、log、artifact hash、runtime environment 和成功/失败状态。
- 结果分析阶段需要逐 claim 使用当前 condition 的合法终态，并解释证据、替代原因与限制。
- 最终写作阶段只能使用已经闭合的证据；未执行或失败的部分必须保留为 limitation。
- 后续证据不得修改冻结 completion standard；任何执行偏差单独记录，并在结果与结论中按原标准解释。
