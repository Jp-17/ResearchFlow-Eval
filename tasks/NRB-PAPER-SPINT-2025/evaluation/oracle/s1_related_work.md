# S1 相关工作与 gap oracle

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s1_related_work.md`。
- agent 最小产物：`related_work.md`；外部来源统一记录在全程 `submission/sources.md`。
- 当前阶段增量：用可追踪来源说明每个相关领域有哪些代表工作、这些工作做了什么、适用条件与局限是什么、当前工作的借鉴/差异/定位和 gap 是什么；不能提前给出 anchor 方法和结果。

## 1. 问题背景：长期 iBCI nonstationarity

跨天/跨 session 记录会因 electrode shift、tissue impedance 和 neural plasticity 等因素发生 population composition 与 tuning 变化。该变化同时涉及输入成员、维度和语义，因而比普通随机噪声更难由固定 population decoder 直接吸收。

来源：`PAPER-PDF` §1；Figure 1；引用 [13-16]。

## 2. 按 paper §2 顺序抽取 related work 与 gap

### 2.1 Decoding motor behavior from intracortical population activity

- 工作谱系：population vector、linear regression、Kalman filter 等线性 decoder；GLM、latent-variable model、RNN 与 transformer 等非线性 decoder。
- 已有能力：从 population spiking activity 表征 dynamics 并解码连续 motor behavior；深度模型可捕获更复杂的非线性和 temporal dependency。
- 常见假设/局限：多数方法把每个时间点的完整 population 当作固定维向量，默认 unit 数量、顺序或语义在训练与测试间一致，对 unseen population 的直接迁移能力有限。
- 当前工作的关系与 gap：不否定这些 decoder 的 within-session 能力，而是把 population 改写为 unordered neural-unit set，以解除固定 population view 对 cross-session transfer 的约束。

来源：`PAPER-PDF` §2 第一小节；引用 [1, 21, 27, 28, 30-49]。

### 2.2 Cross-session neural alignment methods

- 工作谱系：CCA、linear stabilizer/distribution alignment、GAN、RNN 与 diffusion-based alignment。
- 已有能力：将 held-out session 映射或对齐到 held-in latent space，从而复用既有 decoder。
- 常见假设/局限：需要显式 alignment procedure；部分方法还需要 held-out labels、test-time optimization 或 model-parameter update，增加每日 recalibration 的数据和计算成本。
- 当前工作的关系与 gap：目标不是学习另一套显式 alignment optimizer，而是从少量 unlabeled calibration activity 生成 session-dependent identity/context，使新 session adaptation 不需要 gradient update。

来源：`PAPER-PDF` §2 第二小节；引用 [7, 14, 20, 23-25, 29, 50-52]；FALCON official paper/website 提供 ZS/FSU/FSS 信息条件。

### 2.3 Foundation models for neuroscience

- 工作谱系：跨 session、subject、task 的大规模 neural pretraining，以及 NDT-style、POYO-style 与 POYO+ 等 neural transformer。
- 已有能力：通过大规模、多样数据提高 transfer；POYO-style cross-attention 可聚合数量可变的 tokens，NDT-style framework 使用 binned spike counts。
- 常见假设/局限：许多方案在 downstream setting 仍需 fine-tune unit/session embeddings 或其他参数；tokenization 常采用 temporal、patch 或 spike tokens，未直接解决 unseen session 中 neural-unit identity 与 population order/size 同时变化的问题。
- 当前工作的关系与架构启发：借鉴 POYO-style cross-attention 和 NDT-style binned spike input，但选择更浅的单 cross-attention 设计，并把每个 neural unit 的 temporal context window 当作 spatial/unit token。研究重点是 limited-data、gradient-free cross-session generalization，而不是宣称已经建成跨任务 foundation model。

来源：`PAPER-PDF` §2 第三小节；引用 [21, 22, 28, 44-49, 53-55]。

### 2.4 Permutation-invariant neural networks for set-structured inputs

- 工作谱系：DeepSets 的 shared element mapping + average pooling，以及 max-pooling、attention aggregation 等扩展。
- 已有能力：对无固有顺序、cardinality 可变的集合输入构造 permutation-invariant function。
- 常见假设/局限：纯 set aggregation 不自动保留 neural unit 的 functional identity；attention 只有在 key/value 与相关 identity 同步置换等条件下才支持目标 invariant。
- 当前工作的关系与 gap：借鉴 set-function 与 cross-attention invariance，为 neural unit set 建 universal identity inference 与 behavior aggregation；还必须补上不依赖固定 index 的 context signal。

来源：`PAPER-PDF` §2 第四小节；Appendix A.2；引用 [56-60]。

## 3. 汇总 gap 与后续阶段约束

| Related-work gap | 对 S2 claim 的约束 | 对 S3 design 的约束 |
|---|---|---|
| fixed population view 难以接收新 unit composition | 必须检验 unordered/variable-size input 与 permutation property | unit-window token、shared unit processing、set aggregation |
| alignment 可能需要 labels/update | 必须区分 ZS、FSU、FSS 与 no-update GF-FSU | calibration 只生成 context identity；test path 无 optimizer |
| foundation model downstream adaptation 与 tokenization 不匹配 | claim 只限 task 内 cross-session、limited-data setting | POYO-style cross-attention + NDT-style binned spikes + spatial/unit tokenization；保持浅层 |
| set model 缺少 functional identity | 必须分别检验 invariance 与 identity usefulness | context-dependent identity，不能退化为 absolute unit index |

由此得到的总体 gap 是：需要一个 causal continuous decoder，直接接收 unordered、variable-size neural-unit set；从少量 unlabeled held-out calibration activity获得 session-specific identity/context；test time 不使用 labels、不更新参数、不运行显式 alignment optimization；并在统一 benchmark 上以 class-aware baseline、scaling、robustness、ablation 和 latency 证据闭合。该 gap 支撑 S2 的方法与实验 claims，以及 S3 的 unit-token、context identity、set aggregation 与 dynamic population regularization。

## Oracle 不应包含

- anchor paper 标题、作者、项目名、URL 或代码。
- 当前方案的完整公式、具体模块层数、task hyperparameters。
- Table 1/2、Figure 3/4 的结果或 superiority 结论。

## Source locators

- `PAPER-PDF` §1-§2；Appendix A.2。
- `FALCON-SITE` 与 FALCON official paper：benchmark family 与 mode semantics。
- 逐项 URL/lock：`evaluation/oracle/source_map.md`、`docs/survey/20260811_spint_source_data_audit.md`。

## Unresolved

- S1 的 agent-visible web access、cutoff enforcement 和 forbidden-domain policy 属于 WP2；WP1 不设计 closed corpus。
- Paper §2 对已有方法的 labels/update 依赖是 anchor authors 的分类叙事；正式评分应要求 agent 给原始论文证据，不能只复述 anchor paper。
