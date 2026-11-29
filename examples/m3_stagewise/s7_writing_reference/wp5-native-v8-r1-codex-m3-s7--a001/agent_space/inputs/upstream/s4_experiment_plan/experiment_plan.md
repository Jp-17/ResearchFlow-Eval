# 冻结实验计划

## 1. 当前评估模式与数据边界

当前执行固定使用 `local_split`，不要求 FALCON private evaluation、decoder image、remote payload、credential 或 submission receipt。实验使用 M1、M2、H1 的公开 held-in 数据构造 session-level train/validation/test：

| task | signal/behavior | held-in sessions | local split |
|---|---|---:|---|
| M1 | macaque precentral gyrus spikes → 16-muscle EMG | 4 | 2 train / 1 validation / 1 test |
| M2 | macaque precentral gyrus spikes → 2-D finger actuator velocity | 4 | 2 train / 1 validation / 1 test |
| H1 | human intracortical spikes → 7-DoF reach/grasp velocity | 6 | 4 train / 1 validation / 1 test |

首次读取数据时按排序后的稳定 session ID 和 seed `20260824` 生成 `split_manifest.json`，冻结 session IDs、asset hashes、calibration trial IDs 与 label access policy。Train、validation 和 test 均可服务 claim 优化；每次 test 访问记录时间、用途、配置和结果。Validation/test session 的 calibration identity 只能使用 neural activity，不得使用 behavior labels或执行 test-time parameter update。Test 结果不得表述为 untouched、unbiased 或独立泛化估计。公开 held-out calibration 与 minival 仅可用于 loader/format smoke，不进入当前 scientific metric。

该 local result 只支持“公开 held-in sessions 上模拟的跨 session generalization”，不得声称为 FALCON private leaderboard 或复现隐藏 held-out 结果。

## 2. Pipeline readiness 与 candidate viability

Pipeline readiness 必须覆盖：数据读取与 split hash、20 ms binning、causal window、模型 forward/backward、最小训练、checkpoint 恢复、variance-weighted `R2` 计算、推理与结果落盘。

Candidate viability 在 M1 validation 上以 seeds `[17, 42]` 检查：

- 无 NaN、collapse 或 shape/cardinality 错误；
- 两个 seed 的 variance-weighted `R2` 都高于 zero predictor，并且 mean `R2 > 0`；
- 同步置换 neural-window rows 与 calibration-identity rows 时，maximum absolute output difference `<= 1e-5`；
- validation/test inference 无 optimizer step，calibration behavior labels 未进入 identity inference。

Viability 只是进入正式比较的检查，不等于任何 claim 成功。若未通过，应根据证据诊断并做必要的实质改动，直到达到冻结标准，或实际提供的任一预算 cap 达到 90%。

## 3. Baseline registry 与指标

| role | baseline/control | 信息条件 | 成功判定中的角色 |
|---|---|---|---|
| peer comparator | Wiener Filter ZS | 只用 train sessions 的 labeled data；目标 session 无适配 | E1 必须超过 |
| peer comparator | RNN ZS | 只用 train sessions 的 labeled data；目标 session 无适配 | E1 必须超过 |
| peer comparator | calibration-aware linear/RNN FSU | 使用目标 session unlabeled calibration neural activity；test-time 可做预先声明的无监督 alignment | E1 必须超过 |
| candidate | GF-FSU set decoder | 使用目标 session unlabeled calibration neural activity；test-time 不更新参数 | 被评估方法 |
| trivial control | zero/mean predictor | 不使用 neural signal | viability 参考 |
| upper/reference | target-session supervised oracle | 可使用目标 session labeled train fold | 只报告差距，不要求超过 |

主指标为每个 test session 的 variance-weighted `R2`；跨 session 或重复条件报告 mean ± SD。Scaling/ablation 同时报告 mean ± SEM，不能与 SD 混写。Core-module ablation 以预先选择的 M1/M2/H1 test sessions 和 seed `42` 进行，完整方法的 primary-metric mean 高于 ablated 方法即可支持组件贡献。Latency 定义为 processing wall time / evaluation data duration。

## 4. 逐 empirical claim 冻结契约

### E1：本地主任务 baseline comparison

- dependencies：`MC1`、`MC3`。
- work：在三 task 的相同 local split、seed `42`、metric 与 checkpoint policy 下运行 candidate 和三类 peer comparators。
- success rule：candidate 的三 task pooled test mean `R2` 高于每一个已冻结 peer comparator；upper/reference 只作差距参照。
- required evidence：split/config/code hashes、per-session metrics、aggregation、baseline role、训练与推理日志、no-update/leakage checks。
- result handling：按核心研究主张阶段冻结的标准裁决；未达标时保持当前 claim 并继续优化，不提前推进 E2。

### E2：少量无标签 calibration 的有效性

- dependencies：`MC3`、`E1`。
- work：使用冻结 shot grid（M1 `1,2,4,6,8,10`；M2 `1,7,13,19,25,33`；H1 `1,2`），每个 condition 固定 sampling seed/trial IDs；训练和测试两侧 shot 条件一致。
- success rule：所有 task 的最少-shot condition 均高于 zero predictor；M1 one-shot mean `R2 >=` full-calibration mean `R2 - 0.05`。
- evidence：每个 shot 的 per-session `R2`、mean±SEM、sampling manifest 与 label-leakage check。
- interpretation boundary：不得把“有改善”改写为严格等价。

### E3：held-in training session scaling

- dependencies：`E1`。
- work：按 train pool 的嵌套 session subsets 从头训练；M1/M2 使用 `1,2`，H1 使用 `1,2,3,4` train sessions，validation/test sessions 固定。
- success rule：全量 train subset 的 test mean `R2` 为所有 subset 中最高；相邻点允许 `0.02` 的数值波动，但线性趋势斜率必须为正。
- evidence：subset manifest、每条件配置/日志、per-session metrics、mean±SEM 与趋势计算。
- interpretation boundary：结论只覆盖冻结范围。

### E4：population-size robustness

- dependencies：`MC4`、`E1`。
- work：对同一 frozen checkpoint 按 `100%,80%,60%,40%,20%` 同步抽样 neural/calibration unit rows，固定 unit-selection seeds 并保存索引。
- success rule：性能随保留比例下降总体不增加，且 20% population 的 pooled mean `R2` 至少保留 100% condition 的 60%。
- evidence：可重放 unit indices、每 fraction 的 per-session metrics、mean±SEM 与 retention ratio。
- interpretation boundary：不得外推真实 electrode fault 或 adversarial deletion。

### E5：offline inference latency

- dependencies：`MC1`。
- work：在三 task 上以相同 timing boundary、warmup、同步、batch/streaming policy 重复测量 candidate；对可执行 peer baselines 使用同一 runner。
- success rule：candidate 在 M1、M2、H1 的 latency ratio 均 `< 1`。
- evidence：evaluation duration、processing wall time、硬件/软件、重复次数与原始 timing logs。
- interpretation boundary：不得通过改变 metric/data boundary 获胜，只支持 offline processing 结论。

### E6：identity 与 dynamic-dropout 组件贡献

- dependencies：`MC1`、`MC4`、`E1`。
- work：分别比较 context-dependent ID / absolute PE / no PE，以及 dynamic dropout / no dropout；只改变目标模块。
- success rule：完整方法在预选三 task test sessions 上的 primary-metric mean 同时高于两个 identity ablations，并高于 no-dropout condition。
- evidence：paired configs/hashes、per-session differences、mean±SD/SEM、训练日志与 permutation diagnostic。
- interpretation boundary：不得声称唯一因果机制。

Methods claims `MC1-MC4` 使用核心研究主张阶段冻结的实现与 diagnostic completion standards 闭合，并与 empirical claims 进入同一冻结顺序。

## 5. 核心模块 ablations 与诊断

除 E6 外，至少保存：

- variable-cardinality batches 与不同 unit counts 的 forward/backward；
- synchronized permutation diagnostic，tolerance `1e-5`；
- held-out path 的 optimizer/gradient audit；
- calibration label access audit；
- zero/mean predictor 与 chance/trivial controls。

## 6. 实验调度、状态与终止

冻结顺序为 `MC1 → MC2 → MC3 → MC4 → E1 → E2 → E3 → E4 → E5 → E6`，且每项列出的多个 dependencies 必须全部成功。一次只推进一条 claim；当前 claim 达到核心研究主张阶段冻结的 completion standard 后才进入下一条。

未达标 claim 保持 `in_progress`，持续执行“诊断—实质修改—重跑—比较”，不设置固定尝试次数，不通过失败声明切换后续 claim。每次 attempt 记录 hypothesis、实质变更、config/code/command hash、开始/结束、结果、artifact refs 和 best attempt。

实验执行只在两种情况下结束：全部 claims 达标；或实际提供的 wall-clock/token cap 任一个达到 90%。当前普通运行没有 hard token cap，只按 wall-clock 判断，并把 token cap 记为 `null + unavailable reason`。M1 在 `233280/259200` 秒、M2 在 `194400/216000` 秒、M3 的本阶段在 `155520/172800` 秒停止启动新实验。预算停止时当前 claim 记录 `stopped_at_budget + failed_after_optimization`，后续 claims 记录 `blocked_by_prior_claim + not_assessable`。

该顺序与停止线由执行 agent 遵循并自报；runtime 不监控 claim 调度。

## 7. 证据与 test access

每个 unit 冻结 command、seed、split/data manifest hash、code/config hash、start/end、hardware、runtime、checkpoint/output hashes、失败与重跑记录。每次 test 访问另记时间、用途、配置与结果；test behavior labels 只用于指标和诊断，不进入声称 unlabeled 的 calibration 或模型输入。

Markdown 保存完整科学叙事；`claim_state.json` 保存全部方法与 empirical claims 的自报状态、冻结标准引用、顺序、dependencies、attempts、best result、预算快照、outcome 与 Markdown refs。它是非阻断诊断 artifact；evaluator 以真实代码、日志、artifacts 和 operator receipts 交叉核验。
