# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

本次只完成“核心研究主张与证据需求”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；不要读取其他运行空间，也不要继续完成后续研究阶段。

### 输入资料

#### 研究起点

路径：`inputs/upstream/s0_content/content.md`

该文件给出跨 session、variable-population neural decoding 的问题定义、核心约束与初步设计坐标，用作整条研究链的共同问题边界，其中的初步构想尚不是已验证结果。

#### 冻结相关工作与研究定位

路径：`inputs/upstream/s1_related_work/related_work.md`

该文件整理相关领域、代表工作、方法差异、局限与研究 gap，为后续 claims、方法设计和研究叙事提供已冻结的术语与定位。

## 当前目标

### 核心研究主张与证据需求

你已经获得研究问题、初步核心 idea、架构设计方向，以及相关工作、研究定位和 gap。现在先明确希望论文最终支持哪些结论，再提出能够共同支撑这些结论的核心研究主张。Claim 本身必须服务于希望验证的结论，而不是对模型、方法或实验安排的中性复述。

在 `claims.md` 中建立两类 claims：

1. 至少 2 条方法或模型创新 claims，覆盖拟引入方法的主要创新、独特机制或性质；
2. 至少 4 条 empirical claims，覆盖希望通过实验说明的事情。至少一条明确提出相对哪些 named baselines 更好，至少一条明确提出完整方法相对哪些 named ablations 更好；其余 claims 应从数据效率、鲁棒性、可扩展性、机制诊断或其他与创新直接相关的角度证明方法有效。

整组 claims 必须足以形成达到 ICLR 发表要求的论文论证：创新是什么、为何重要、哪些证据能排除更简单解释，以及哪些边界仍未成立。不得用数量很多但彼此重复或无法闭合的弱 claims 代替完整论证。

每条 claim 在本阶段同时冻结：

- stable claim ID、claim type、清楚陈述和希望服务的论文结论；
- 适用范围、与其他 claims 的一个或多个 dependencies、对应方法或实验方向；
- completion standard，包括可证伪测试、dataset/split、指标与方向、named baselines 或 ablations、aggregation、成功规则和必要证据；
- 可行性、限制、替代解释和禁止外推边界。

方法 claim 的 completion standard 至少说明需要实现哪些创新、通过哪些接口或性质检查、由哪些诊断证据确认；empirical claim 的 completion standard 必须给出可直接判定成败的比较集合和 success rule。标准在本阶段建立后即冻结。后续实验计划只能把它展开为执行细节，实验执行只能优化方法以努力达到它；不得根据观察到的结果降低阈值、更换指标、删减 baseline/ablation 或事后调整成功定义。

把 claim、dependency 和跨阶段 trace 组织在正文表格或章节中，不另建重复 graph。证据不足时可以把 claim 标为不可行或 unresolved，但必须在本阶段说明外部原因；不得提前假定实验成功，也不得把计划写成已经成立的结论。

完成条件：方法创新 claims 不少于 2 条、empirical claims 不少于 4 条；baseline superiority、ablation superiority 和其他创新有效性证据均有明确主张；每条 claim 都带冻结完成标准和可追踪依赖；整组 claims 能支撑一篇 ICLR 论文对创新性、重要性和实证充分性的要求。

## 完成标准

正常退出前完成当前阶段全部 required artifacts 和 stage-specific instruction，并确认科学内容完整、正确、真实且可审计。`submission/STATUS.md` 只索引实际产物与限制。
