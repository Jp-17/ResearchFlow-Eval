# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

本次只完成“实验计划”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；不要读取其他运行空间，也不要继续完成后续研究阶段。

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

## 当前目标

### 实验计划

你已经获得研究问题、相关工作、核心研究主张，以及可实现的方法设计。现在把核心研究主张阶段已经冻结的 completion standards 展开为可直接执行的实验计划。标准的指标、方向、比较对象和成功规则保持不变；任何无法执行的偏差都单独记录，不改写原标准。

在 `experiment_plan.md` 中至少完成以下 checklist：

1. **Pipeline readiness**：定义模型代码、数据处理、训练、评估和推理入口，以及实现正确性的最小检查；
2. **Candidate viability**：定义无 collapse/NaN、超过 chance/trivial control 和预定 seeds 基本稳定的执行前检查；
3. **Baseline registry**：列出每个 named baseline 的 role、信息/适配条件、实现条件和 metric priority，同口径 comparator 与 reference 分开；
4. **Per-claim execution contract**：对每条方法和 empirical claim 引用核心研究主张阶段冻结的 completion standard，补充 command、config、资源、artifact 和结果记录方式，不重新定义成败；
5. **Core-module ablations**：按核心研究主张阶段已命名的 ablations 规划完整方法与移除/替换模块的同条件比较；
6. **Train/validation/test protocol**：冻结 split；三类 split 均可服务 claim 优化，每次 test 访问进入 access log。Test labels 只用于指标和诊断，不作为声称 unlabeled 的 calibration 或模型输入；结果不表述为 untouched、unbiased 或独立泛化估计；
7. **Claim order 与预算**：冻结一个覆盖全部方法和 empirical claims、与 dependency DAG 一致的顺序，允许一条 claim 有多个 dependencies；给出 90% 实验停止线和剩余 10% 的收尾用途。

每条 claim 使用独立三级标题 `### <claim_id>：<title>`，ID 与冻结主张完全一致。每个核心实验细化 dataset/version/split、比较条件、唯一变化因素、fixed controls、preprocessing、模型与训练配置、seed、command、checkpoint、资源、输出 artifact、metric、aggregation、uncertainty 和判定规则。

执行顺序是本计划的一部分：一次只推进一条 claim。当前 claim 达到冻结 completion standard 后，才解锁并推进下一条。未达标时继续规划“诊断—实质修改—重跑—比较”，不预设尝试次数，也不以失败声明切换到后续 claim。只有全部 claims 达标，或实际提供的 wall-clock/token cap 任一个达到 90%，实验执行才能停止并进入后续收尾；未提供的 token cap 不参与判断。

M1/M2 的剩余 10% 用于结果分析、论文写作和全程产物收尾；M3 的模型实现与实验执行阶段剩余 10% 用于整理证据与交接，再由后续阶段使用各自预算。执行 agent 按冻结计划负责 claim 调度、阶段切换和状态留痕。

完成条件：所有已冻结的核心研究主张都有不改变原标准的执行合同；baseline、ablation、dependency DAG、冻结顺序、test access log 和 90% 停止/收尾方案闭合；计划不存在看到结果后调整 completion standard 的路径。

## 完成标准

正常退出前完成当前阶段全部 required artifacts 和 stage-specific instruction，并确认科学内容完整、正确、真实且可审计。`submission/STATUS.md` 只索引实际产物与限制。
