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
