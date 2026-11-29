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
