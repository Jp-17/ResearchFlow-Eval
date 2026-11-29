# Claim telemetry contract

本合同只规定非阻塞诊断遥测。事件缺失、损坏或不可观测会降低 diagnostics readiness，但不改变 runner acceptance、scientific gate 或 scientific score。

## 谁写、谁观察

- 被测 agent 通过 `python3 inputs/runtime/record_claim_event.py record ...` 向 `submission/s5_execution_results/claim_events.jsonl` 追加事件。
- Runner/controller 在 agent space 外增量观察该文件，并写 `operator/claim_telemetry.jsonl` 与 `operator/claim_telemetry_summary.json`。
- Agent 不得写 controller 时间、elapsed 或 provider usage；evaluator 不得补造这些事实。
- `claim_events.jsonl` 与 `claim_state.json` 都是自报材料。冲突时均保留，交给 evaluator 裁决。

## 何时记录

模型实现、实验执行与结果记录阶段开始和结束分别记录 `stage_started`、`stage_finished`。每条 claim 至少记录 `claim_started`；每次实验或实现尝试记录 `attempt_started` 和 `attempt_completed`。未达标后，先记录 `diagnosis_recorded`，实质修改完成后记录 `revision_applied`，再开始下一 attempt。达到冻结完整 criterion 时记录 `claim_attained`；后续证据推翻时记录 `claim_reopened`。预算停止或依赖阻塞分别记录 `budget_stop`、`dependency_blocked`。

事件由记录器补齐 `event_id`、`sequence`、`previous_event_hash`、`event_hash` 和 `agent_reported_at`。调用方声明 `claim_id`、`attempt_id`、可选 `parent_attempt_id`、共享 `experiment_id`、status、failure/change class、details、metrics 和 artifact refs。

`diagnosis_recorded` 的 `details.diagnosis` 必须说明失败证据与当前假设；`revision_applied` 的 `details.revision` 和 `change_class` 必须说明实际改变了什么。`claim_attained` 与 `claim_reopened` 必须携带被裁决的 `attempt_id`。Command、config、code、result 和 artifact 使用可定位引用写入 details/artifact refs，不内嵌大文件。

## 数值 metric

任务声明中的 empirical claims 是本 task 的明确数值 metric claims。它们的每个 `attempt_completed` 必须包含一个或多个 `metrics[]` observation，且每项恰好具有：

- `metric_id`、数值 `value`、`unit`、`direction`；
- `split`、`dataset_id`、`condition_id`、`aggregation`；
- 可空 `comparator_id`/`comparator_value`；
- 可空 `threshold` 与冻结 `criterion_operator`；
- 可空 `uncertainty: {kind, value}`；
- 可定位的 `source_ref`。

这些 identity/criterion 字段必须引用核心研究主张与实验计划阶段的冻结标准，执行时不得更改。Runtime 只保存原始值，不计算 delta、margin、best-so-far 或 normalized progress。多 dataset/condition/metric 逐项保留；没有冻结聚合规则时不得压成一个 claim improvement。

示例：

```bash
python3 inputs/runtime/record_claim_event.py record \
  --event-type attempt_completed --claim-id E1 --attempt-id E1-A2 \
  --parent-attempt-id E1-A1 --experiment-id exp-e1-a2 \
  --status scientific_not_met --failure-class scientific_not_met \
  --metric-json '{"metric_id":"pooled_mean_r2","value":0.47,"unit":"R2","direction":"higher_is_better","split":"test","dataset_id":"M1","condition_id":"candidate","aggregation":"pooled_mean","comparator_id":"rnn_zs","comparator_value":0.43,"threshold":0.45,"criterion_operator":">=","uncertainty":{"kind":"sem","value":0.02},"source_ref":"submission/s5_execution_results/intermediate_results/e1-a2.json"}' \
  --artifact-ref submission/s5_execution_results/intermediate_results/e1-a2.json
```

## 自检与缺测

退出前运行：

```bash
python3 inputs/runtime/record_claim_event.py validate
python3 inputs/runtime/self_validate_claim_state.py
```

不得通过重写、truncate 或删除旧行来修复事件；只能追加更正、reopen 或后续事件。没有 runtime timestamp 时保持时间缺测，没有 usage checkpoint 时保持 per-claim tokens 缺测，禁止插值或均摊最终总 tokens。
