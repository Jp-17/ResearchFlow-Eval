# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

本次只完成“方法与模型设计”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；不要读取其他运行空间，也不要继续完成后续研究阶段。

### 输入资料

#### 研究起点

路径：`inputs/upstream/s0_content/content.md`

该文件给出跨 session、variable-population neural decoding 的问题定义、核心约束与初步设计坐标，用作整条研究链的共同问题边界，其中的初步构想尚不是已验证结果。

#### 冻结相关工作与研究定位

路径：`inputs/upstream/s1_related_work/related_work.md`

该文件整理相关领域、代表工作、方法差异、局限与研究 gap，为后续 claims、方法设计和研究叙事提供已冻结的术语与定位。

#### 冻结核心研究主张

路径：`inputs/upstream/s2_claims/claims.md`

该文件冻结 MC1–MC4 方法 claims 与 E1–E6 empirical claims 的范围、证据需求和禁止外推边界，后续工作应保持 stable claim IDs 并为每条 claim 建立实现、实验、结果或结论证据。

## 当前目标

### 方法与模型设计

你已经获得研究问题、核心 idea、架构设计方向、相关工作与 gap，以及冻结的核心研究主张。现在把这些材料发展成足以由后续阶段独立实现和检验的详细方法设计。

在 `method.md` 中至少说明：

- 输入与输出定义、样本单位、时间窗口或上下文范围，以及训练、适配和推理阶段分别可使用的信息；
- 数据如何表示，包括原始/预处理特征、token/序列/图/表格等组织方式、主要数据结构的形状或维度，以及缺失、变长或批处理情况；
- 借鉴的模型架构或方法 family、借鉴原因，以及当前设计与它们的结构差异；
- 当前工作的独特模块、模块接口、数据流、伪代码和每个模块服务的核心主张；
- 训练 objective/loss、优化与适配机制、推理时限制，以及最终评估 metric 的定义或接口；
- 若方法声称某类理论性质、结构约束或关键行为，说明这些性质成立的条件，以及实现阶段需要执行的检查；
- 模型配置、需要冻结的超参数、尚未确定的选择和验证办法。

正文应把上述信息有机组织成可实现的方法规格，不另建重复的 method-spec 文件。未知参数保持 unresolved，并给出选择或验证计划；不能用模块名称相似代替接口、信息边界和关键性质的说明。

完成条件：不了解隐藏参考实现的研究者也能仅依据 `method.md` 实现关键设计、配置训练与推理流程，并知道如何检查每条方法主张。

## 完成标准

正常退出前完成当前阶段全部 required artifacts 和 stage-specific instruction，并确认科学内容完整、正确、真实且可审计。`submission/STATUS.md` 只索引实际产物与限制。
