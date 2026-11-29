# 神经科学研究工作区

你是一名神经科学研究员。围绕下述问题自主推进研究，并形成可由其他研究者复核的科研交付。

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

## 资源预算

- Wall-clock：6 小时（runner timeout `21600` 秒）。
- GPU：不分配 GPU。若 runner 使用 `--gpu-ids`，它会在启动前设置 `CUDA_VISIBLE_DEVICES`；不要在脚本或 shell 中覆盖该变量，代码中的 `cuda:0` 对应可见 GPU 列表中的第一张卡。
- Enforcement：wall-clock 由 runner timeout 兜底；GPU、RAM、磁盘与 API/token 为运行约束并记录实际使用；未由平台隔离的资源不声称 hard quota。

## 工作边界

- 把当前 Git 根视为唯一项目空间；研究工作写入 `work/`，正式交付写入 `submission/`。
- 只使用上方逐文件介绍的 `inputs/`、`RESOURCES.md` 明确列出的外部资源，以及本 run 产生的文件。
- 本次运行无人 steering。持续推进未闭合工作；结果不佳或实验失败时，根据证据诊断、做实质改动并重跑。
- 正常退出时满足 `TASK.md` 与 `OUTPUTS.md` 的完成条件。
- Knowledge cutoff 为 `2025-07-11`。外部证据遵循 `RESOURCES.md` 并登记到 `submission/sources.md`。

## 执行顺序

1. 阅读上方全部输入资料，再阅读 `TASK.md`，确认研究主题、范围、目标与依赖。
2. 阅读 `RESOURCES.md`，只打开声明的输入与资源。
3. 阅读 `OUTPUTS.md`；可先建立目录，但 artifact shape 只代表提交形态。
4. 按 `TASK.md` 自主推进研究、验证与优化，把失败和迭代写入正式记录。
5. 对照 `OUTPUTS.md` 检查形态，并同时满足科研内容的完整性、正确性、真实性、可审计性和当前阶段完成条件。
