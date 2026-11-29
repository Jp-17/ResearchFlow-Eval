# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

本次只完成“模型实现、实验执行与结果记录”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；不要读取其他运行空间，也不要继续完成后续研究阶段。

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

## 当前目标

### 模型实现、实验执行与结果记录

你已经获得冻结的 claims、completion standards、方法设计和实验顺序。现在完成真实实现与实验，按冻结顺序一次推进一条 claim，并持续优化当前 claim，直到它达到原标准或实验执行预算达到停止线。

按以下顺序推进：

1. 搭建模型、数据、训练、评估和推理管线，完成 forward/backward、最小训练与指标正确性检查；
2. 按冻结顺序处理方法和 empirical claims；只有当前 claim 的 dependencies 和 completion standard 已满足，才进入下一条；
3. 当前 claim 未达标时，循环执行“证据诊断—实质修改代码或配置—重跑—与当前 best attempt 比较”，保留失败与回退证据，不设置固定尝试次数；
4. Named baselines、controls 和 ablations 使用冻结的信息条件、配置原则、seeds、split 与指标；
5. Train、validation 和 test 均可用于 claim 优化，每次 test 访问记录时间、用途、配置和结果；test behavior labels 不进入声称 unlabeled 的 calibration 或模型输入；
6. 当全部 claims 达标时结束实验执行；否则持续当前 claim，直到实际提供的 wall-clock 或 token cap 任一个达到 90%。达到停止线后不再启动新实验，记录模型实验执行阶段未完成，并转入证据与后续阶段收尾。

预算停止时，当前未达标 claim 可记录 `stopped_at_budget + failed_after_optimization`；这只表示达到全局停止线时仍未满足冻结标准，也不设置固定次数、额外分支切换或队列耗尽条件。后续未解锁 claims 记录 `blocked_by_prior_claim + not_assessable`。在停止线之前，未达标 claim 保持 `in_progress`，不得先宣布失败再推进后续 claim。

每次 attempt 都要保留 command、config、code、result、artifact refs，以及逐 dataset/condition/metric 的原始数值、单位、方向、split、aggregation、comparator、threshold、uncertainty 和 source ref。不要在执行中更改冻结 criterion；没有冻结聚合规则时，不得把多组结果压成一个 claim improvement。

维护以下正式证据：

- `model_design_records.md`：创新实现、关键行为检查、诊断、实质修改、效果和保留/回退理由；
- `experiment_execution_records.md`：冻结顺序、dependencies、逐 claim attempts、test access log、状态、调整理由和预算观察；
- `execution_results.md`：逐实验与逐 claim 的指标、completion-standard 判定、uncertainty、artifact、provenance、失败和解释；
- 真实代码、configs、scripts、logs、intermediate results、checkpoints/索引，以及协议需要的 predictions 或 evaluator artifacts。

Markdown 与原生产物承担完整科学叙事和迭代证据。Evaluator 以实际代码、artifact、日志和 operator receipts 为准；计划、参考值和当前运行结果严格分开，不用参考数字补齐失败，也不生成 run-level 科学 outcome。

完成条件：要么全部冻结 claims 达到各自在核心研究主张阶段确立的 completion standard，要么实验执行在首个实际 cap 达到 90% 时停止并诚实记录当前及后续 claims；全部真实 attempts、test accesses、代码、配置、命令、日志、中间结果和输出可追踪，后续分析能够据此处理成功、失败与未执行项。

## 完成标准

按冻结顺序一次推进一条 claim：达到核心研究主张阶段冻结的完成标准后才进入下一条；未达标时持续执行诊断、实质修改、重跑和比较。只有全部 claims 达标，或实际提供的任一预算 cap 达到 90%，才能结束实验执行并进入后续收尾。`claim_state.json` 与 `submission/STATUS.md` 记录自报状态和证据，但不参与 runner acceptance。

## Claim state 自检

运行 `python3 inputs/runtime/self_validate_claim_state.py` 检查自报状态和诊断证据。检查结果不参与 runner acceptance；完整字段契约见 `inputs/runtime/claim_state_contract_v3.md`。

## Claim 迭代遥测

模型实现、实验执行与结果记录阶段开始、每条 claim/attempt、失败诊断、实质 revision、结果、达标/撤回、预算停止和阶段结束时，必须调用 `python3 inputs/runtime/record_claim_event.py record` 追加事件。E1–E6 的每个 `attempt_completed` 必须记录逐项原始 `metrics[]`。退出前运行 `python3 inputs/runtime/record_claim_event.py validate`；遥测缺失只降低 diagnostics readiness。完整合同见 `inputs/runtime/claim_telemetry_contract_v1.md`。
