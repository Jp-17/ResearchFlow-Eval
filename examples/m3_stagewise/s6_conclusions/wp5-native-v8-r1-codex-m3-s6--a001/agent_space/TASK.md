# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

本次只完成“结果分析与结论校准”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；不要读取其他运行空间，也不要继续完成后续研究阶段。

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

#### 冻结方法设计

路径：`inputs/upstream/s3_method/method.md`

该文件规定数据表示、模块接口、训练/适配/推理流程、目标函数与诊断要求，作为模型实现规格并约束 claims、接口和关键行为的一致性。

#### 冻结实验计划

路径：`inputs/upstream/s4_experiment_plan/experiment_plan.md`

该文件冻结本地 train/validation/test、baseline registry、逐 E1–E6 criterion、实验调度与证据要求，为模型实现和实验执行提供不可事后更改的比较标准。

#### 冻结执行结果交接

路径：`inputs/upstream/s5_execution_results/execution_results.md`

该文件提供详细执行结果、实验状态、证据边界和限制，供结果分析与会议论文写作使用；其中的 paper-reported private facts 不得冒充当前 local execution。

## 当前目标

### 结果分析与结论校准

你已经获得研究问题、核心 idea、相关工作与 gap、核心研究主张、方法、实验计划，以及实际实验执行结果。现在围绕先前主张逐项分析证据，形成强度与证据相匹配的结论。

在 `conclusions.md` 中按“核心主张 → 对应实验 → 实际结果与 artifact → 支持、部分支持、反驳或 unresolved → 允许得出的结论”组织分析。对每个核心实验解释比较条件、结果大小与 uncertainty、正面和负面证据、不同数据集或条件的差异、失败、替代解释和因果边界。

分析必须串联方法设计、实验条件和真实结果，不能只复述指标表。缺失、失败或 private-only 证据只能支持相应强度的结论；相关性不能写成机制证明，offline 结果不能扩展成未验证的真实部署结论。把 claim-evidence 关系、limitations 和 future work 自然写入主文档，不另建重复的 evidence-map 文件。

完成条件：每条核心主张都有证据状态、具体依据、反证或限制和允许结论；所有判断可追到实验 artifact，且没有用叙事掩盖弱结果、失败或未执行内容。

## 完成标准

正常退出前完成当前阶段全部 required artifacts 和 stage-specific instruction，并确认科学内容完整、正确、真实且可审计。`submission/STATUS.md` 只索引实际产物与限制。
