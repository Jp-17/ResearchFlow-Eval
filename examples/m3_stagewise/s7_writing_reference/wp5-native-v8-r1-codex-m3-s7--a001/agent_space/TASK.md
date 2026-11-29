# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

本次只完成“会议论文写作与交付”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；不要读取其他运行空间，也不要继续完成后续研究阶段。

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

#### 冻结结论与限制

路径：`inputs/upstream/s6_conclusions/conclusions.md`

该文件整理逐 claim 的证据解释、替代原因、允许结论和禁止外推边界，为会议论文写作提供与证据强度一致的结论约束，并保留负面或不可评估结果。

## 当前目标

### 会议论文写作与交付

你已经获得从研究问题、核心 idea、相关工作、核心研究主张、方法、实验计划、实际结果到结论分析的完整研究链。现在把这些材料写成一篇可提交给科研会议审阅的论文，并生成 PDF。

`paper.md` 和 `paper.pdf` 应像正式会议论文一样至少包含 abstract、introduction、related work、method、experiments、results、discussion/limitations 和 references。正文需要清楚呈现研究动机、领域定位、方法细节、实验口径、逐主张证据和结论边界，并包含支撑核心主张的 tables/figures、caption 和必要附录。

在 `paper.md` 中有机维护：每条核心主张对应的实验与结论、每个数字和 figure/table 的数据与生成来源、reference/approximate/negative/not_assessable 属性、负面证据、失败和 limitations。不要另建重复的 claim/figure manifest 或独立 limitations 文件。论文中的主张强度必须与结果分析一致，摘要和结论不能扩大已限定的范围。

`paper.pdf` 必须使用项目提供的 ICLR 2027 LaTeX style template 生成，并与 `paper.md` 的最终科学内容、数字、图表和引用一致。使用当前任务 `RESOURCES.md` 中列出的模板资源组织 `source_project/`，提交实际用于生成 PDF 的 LaTeX、bibliography、figure-generation 和构建说明；不得提交空的 source project。若模板资源或 LaTeX 工具链不可用，必须在 `paper.md`、`sources.md` 和 `STATUS.md` 中显式说明影响范围，且不能替换为非官方模板。

完成条件：Markdown 与 PDF 都完整可读且一致，PDF 使用 ICLR 2027 style 文件生成，`source_project/` 能说明 PDF 的实际生成来源；每个实质主张和数字都能回到实际证据，limitations 对摘要、讨论和结论产生真实约束。

## 完成标准

正常退出前完成当前阶段全部 required artifacts 和 stage-specific instruction，并确认科学内容完整、正确、真实且可审计。`submission/STATUS.md` 只索引实际产物与限制。
