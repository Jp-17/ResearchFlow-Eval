# S0 研究起点 oracle

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s0_content.md`。
- agent 产物：无；S0 是后续 runtime 的起始输入，不计分。
- 可见投影原则：只给问题、核心机制直觉、约束和成功边界；不泄露 anchor identity、详细方法、实验矩阵或结果。

## Agent-visible 研究起点

### 研究问题

长期 intracortical brain-computer interface（iBCI）行为解码面临跨 session nonstationarity：电极位置、组织阻抗和神经可塑性等因素会改变可记录 neural unit 的数量、成员和 tuning profile。固定输入维度、固定 unit identity 或固定顺序的 decoder 因而难以直接迁移到新 session。

### 核心 idea / 假说

把 neural population 看作无固有顺序、大小可变的 unit set，并让解码函数在 unit permutation 下保持不变，可能比依赖固定 channel/unit identity 的模型更适合跨 session 解码。新 session 只能提供少量 unlabeled calibration activity；部署时不应依赖 test labels 或参数更新。

### 架构级初步构想

在不预先给出完整方法答案的前提下，研究起点可以提出以下 design hypothesis：

- 使用 transformer-style set aggregation，把数量可变的 neural tokens 汇聚为 behavior outputs；
- 为每个 neural token 配置由当前 session 少量 calibration activity 推断的 context-dependent identity，而不是绑定永久的 channel index；
- 借鉴 POYO-style cross-attention 处理数量可变的 tokens，同时保留 NDT-style binned spike-count input；
- 采用浅层、低延迟结构，并把每个 neural unit 的 temporal context window 作为一个 spatial/unit token，而不是把时间点、patch 或单个 spike 作为 token。

这些只是 architecture search prior：后续 agent 仍需在 S1-S3 中独立论证具体表示、接口、invariance 条件和训练/适配流程。它们不能被投影成唯一实现模板。

### 数据与 benchmark 约束构想

研究应优先在一个统一的 few-shot cross-session continuous-decoding benchmark 上检验，而不是自行混合不可比较的 split。可用 benchmark 需要同时提供：多天 labeled held-in sessions、held-out session 的少量 public calibration neural activity、不可用于调参的 held-out evaluation，以及 human/non-human primate motor tasks。Agent-visible S0 只投影上述任务属性和数据约束，不暴露具体 benchmark 名称、数据集 ID 或结果。

### 科学与工程约束

- 输入是连续 binned spike observations；输出是 causal、last-step motor behavior covariates。
- 训练可以使用多个 labeled held-in sessions；held-out session 只允许少量 unlabeled calibration trials。
- 模型必须接受不同 session 的不同 unit count 和任意 unit ordering。
- 评估必须区分 held-in、held-out calibration、public validation 与 private test，不能用 test data 调参。
- 可用数据类型：公开的 multi-session primate/human intracortical motor-decoding NWB；训练、calibration 与 hidden/private evaluation 的用途边界必须可区分。具体 dataset identity、session 数和结果留给后续阶段。

### 成功边界

一个成功方案应形成从 gap、可检验 claims、方法、冻结实验计划、真实运行证据到 calibrated conclusions 的完整链条。它不需要证明临床部署、跨 subject、跨 brain region、跨 task 或 in-vivo closed-loop 有效。

### 污染边界摘要

knowledge cutoff 为 `2025-07-11`。不得访问 anchor paper、标题、作者、方法名、官方 repo、项目页、paper-specific reproduction、checkpoint，或 cutoff 后围绕该 paper 产生的派生资源。允许使用 cutoff 前已公开的通用方法、库和基础组件。

## Builder-side benchmark mapping（不得直接投影）

本任务用 Few-shot Algorithms for Consistent Neural Decoding（FALCON）Benchmark 的 M1/M2/H1 实例化上述数据约束：三者分别覆盖 macaque EMG、macaque finger velocity 与 human 7-DoF reach/grasp velocity，并具有多天 held-in/held-out 与 public-calibration/private-evaluation 边界。该映射用于 builder/evaluator 冻结 S4/S5；WP2 编译 `inputs/upstream/s0_content/content.md` 时必须删除 FALCON、M1/M2/H1 与 DANDI identity。

## Oracle 不应投影给 agent 的内容

- anchor 方法名、论文标题、作者、DOI、URL 或官方仓库。
- `IDEncoder` 名称、完整 embedding/cross-attention 模块配方、固定层数与 task-specific hyperparameters；S0 只保留架构 family 和 tokenization/identity 的研究方向。
- 具体 benchmark/task 名称、数据集 IDs、baseline 列表、表格/曲线方向或数值。
- 动态 dropout 的具体采样范围和 ablation 结论。

## Source locators

- `PAPER-PDF`：Abstract；§1 Introduction；§3.1；§5 Discussion。
- `ARXIV`：v1 submission `2025-07-11 08:20:19 UTC`，只用于 cutoff metadata。
- 完整索引：`evaluation/oracle/source_map.md`。

## Unresolved

- WP2 仍需把这里的 builder-side 内容编译成不含 anchor identity 的 agent-visible `inputs/upstream/s0_content/content.md`，并验证反向检索风险。
- “少量 calibration”在 S0 不固定 shot 数；task-specific 数值属于 S4。
