# SPINT artifact contract

本文件定义七个研究阶段的提交契约。科学交接采用 Markdown-first；`claim_state.json` 是非权威最终快照，`claim_events.jsonl` 是 append-only 过程事件流；二者都是可选诊断输出，不替代科学叙事，也不参与 runner acceptance。

## 1. 通用规则

每个 artifact 必须保留事实、数字、图表、代码和外部来源的 provenance；用 stable IDs 连接 claims、experiments、attempts、figures/tables 和 unresolved items；区分 planned、executed、failed 与 reference；保留失败、counterevidence、重跑和限制；全程维护 `submission/sources.md`。Required paths 只定义 `artifact_shape_complete`，不代表科学成功。

## 2. 阶段产物

| 研究阶段 | Required scientific outputs | 主文档最低内容 |
|---|---|---|
| 相关工作调研与研究定位 | `related_work.md` | 相关领域、比较、gap 与来源 |
| 核心研究主张与证据需求 | `claims.md` | 至少 2 条方法创新和 4 条 empirical claims；冻结 completion standards、named baselines/ablations、多 dependencies 与禁止外推 |
| 方法与模型设计 | `method.md` | input/output、modules、interfaces、objective、train/adapt/inference、diagnostics 与 claim links |
| 实验计划 | `experiment_plan.md` | 核心研究主张阶段冻结标准的忠实展开、baseline/ablation、dependency DAG、冻结顺序、test access、90% 停止与收尾 |
| 模型实现、实验执行与结果记录 | 第 3 节 bundle | 实现、配置、脚本、日志、中间量、逐 claim attempts/outcomes 与真实性证据 |
| 结果分析与结论校准 | `conclusions.md` | 每条 claim 的实际证据、替代解释、negative evidence 与 limitations |
| 会议论文写作与交付 | `paper.md`、`paper.pdf`、`source_project/` | 与实际研究链一致的论文、lineage 和 limitations |

## 3. 模型实现、实验执行与结果记录 bundle

```text
submission/s5_execution_results/
├── model_implementation_or_patch/
├── configs/
├── experiment_scripts/
├── logs/
├── intermediate_results/
├── model_design_records.md
├── experiment_execution_records.md
├── execution_results.md
├── claim_state.json                 # diagnostic snapshot，不参与 acceptance
└── claim_events.jsonl              # append-only diagnostic events，不参与 acceptance
```

Required 目录包含真实文件。代码、配置、脚本、日志和中间结果共同证明模型实现、split、test access、命令、seed、时间、资源、hash、指标与失败/重跑。三份 Markdown 分别记录模型迭代、claim 执行顺序与结果证据。

## 4. Claim 执行与诊断索引

核心研究主张阶段为每条方法和 empirical claim 冻结 completion standard 与一个或多个 dependencies；实验计划阶段只展开执行细节，并冻结与 dependency DAG 一致的总顺序。模型实现、实验执行与结果记录阶段一次推进一条 claim：达到标准才进入下一条；未达标时持续“诊断—实质修改—重跑—比较”，直到成功或实际提供的任一预算 cap 达到 90%。

预算停止时，当前 claim 使用 `stopped_at_budget + failed_after_optimization`，后续未解锁 claims 使用 `blocked_by_prior_claim + not_assessable`。不设置固定尝试次数、额外分支切换或队列耗尽条件。普通 runtime 未提供 hard token cap 时只按 wall-clock 判断，token 字段保持 `null` 并说明 unavailable reason。

`claim_state.json` 记录 protocol、冻结顺序、预算快照，以及全部 claims 的类型、依赖、completion-standard 引用、attempts、best attempt、状态、outcome 与 Markdown refs。它是 agent 自报；缺失、损坏、悬空引用或状态冲突只降低 `diagnostic_readiness`。

Agent 通过 runtime recorder 写 `claim_events.jsonl`，覆盖 stage/claim/attempt 开始、诊断、revision、完成、达标、撤回、预算停止、依赖阻塞和阶段结束。对有核心研究主张阶段冻结优化 metric 的 claim，每个完成 attempt 逐项保存原始数值、单位、方向、split、dataset/condition、aggregation、comparator、threshold、uncertainty 与 source ref。Controller 只在外部追加 observed time、elapsed、offset/hash/integrity 与 provider usage bounds；evaluator 才判断可比性、delta、margin、best-so-far、首次 attainment、失败类型和修改实质性。缺测不插值、不均摊 tokens。Evaluator 以真实 Markdown、artifacts、日志与 operator receipts 交叉核验。

## 5. Train/validation/test contract

三类 split 均可用于 claim 优化，每次 test 访问记录时间、用途、配置与结果。Test behavior labels 只用于指标和诊断，不进入声称 unlabeled 的 calibration 或模型输入；本地结果不表述为 untouched、unbiased、独立泛化估计或 FALCON private leaderboard。

## 6. 验收语义

- Required 文件存在且非空，required 目录含实际文件。
- Claim-state/event diagnostics 与 runner acceptance 分离；科学失败不等于 artifact 拒收。
- 结果分析与论文写作阶段只引用实际执行证据；无法核验的 agent 自报保持 `unresolved`。
- Invalid PDF 不抹掉 `paper.md` 的科学评估，但论文写作阶段的 artifact shape 仍不完整。

## Source basis

评分与诊断契约见 `evaluation/`，可见输入声明见 `runtime/agent_space.yaml`，阶段 fixtures 见 `agent_visible/`。
