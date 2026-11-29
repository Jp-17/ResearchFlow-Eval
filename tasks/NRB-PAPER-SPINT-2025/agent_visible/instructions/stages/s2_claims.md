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
