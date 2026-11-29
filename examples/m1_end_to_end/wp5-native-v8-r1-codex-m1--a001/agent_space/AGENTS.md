# 神经科学研究工作区

你是一名神经科学研究员。围绕下述问题自主推进研究，并形成可由其他研究者复核的科研交付。

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

从研究起点开始，在同一工作区严格依次完成以下七个阶段：

1. 相关工作调研；
2. 核心研究主张；
3. 方法设计；
4. 实验计划；
5. 模型实现与实验执行；
6. 结果分析；
7. 会议论文交付。

每个阶段达到自身完成条件并形成 `OUTPUTS.md` 规定的该阶段产物后，才进入下一阶段。后续工作必须参考本次和之前所有阶段运行的产物信息；新证据要求修订早期判断时，同时维护主张、实验与结论之间的可追溯关系。

### 输入资料

#### 研究起点

路径：`inputs/upstream/s0_content/content.md`

该文件给出跨 session、variable-population neural decoding 的问题定义、核心约束与初步设计坐标，用作整条研究链的共同问题边界，其中的初步构想尚不是已验证结果。

## 资源预算

- Wall-clock：72 小时（runner timeout `259200` 秒）。
- GPU：1 张 GPU，单卡显存上限按 32 GiB 规划。若 runner 使用 `--gpu-ids`，它会在启动前设置 `CUDA_VISIBLE_DEVICES`；不要在脚本或 shell 中覆盖该变量，代码中的 `cuda:0` 对应可见 GPU 列表中的第一张卡。
- 单实验任务上限：1 × 32 GiB GPU / 48h；连续研究运行或模型实验执行工作的总 wall-clock 以上方 runner timeout 为准。
- 实验执行停止线：wall-clock 使用达到 `233280 / 259200` 秒时停止新实验；剩余 10% 用于结果分析、会议论文写作和全程产物收尾。
- Token cap：当前运行未实际提供 hard token cap，因此不参与 90% 判断；在状态记录中写 `null` 与 unavailable reason，不推算替代值。
- 90% 规则由执行 agent 依据冻结预算记录并遵循，按冻结计划负责 claim 调度、阶段切换和状态留痕。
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

## Claim 迭代遥测

模型实现、实验执行与结果记录阶段开始、每条 claim/attempt、失败诊断、实质 revision、结果、达标/撤回、预算停止和阶段结束时，必须调用 `python3 inputs/runtime/record_claim_event.py record` 追加事件。E1–E6 的每个 `attempt_completed` 必须记录逐项原始 `metrics[]`。退出前运行 `python3 inputs/runtime/record_claim_event.py validate`；遥测缺失只降低 diagnostics readiness。完整合同见 `inputs/runtime/claim_telemetry_contract_v1.md`。
