# `claim_state.json` v3 诊断契约

`claim_state.json` 是执行 agent 对 claim 进度、证据和预算的自报索引，不是科学事实来源，也不参与 runner acceptance。建议在更新状态后运行：

```bash
python3 inputs/runtime/self_validate_claim_state.py
```

自检失败表示诊断资料需要修正；不会把其他 required artifacts 已闭合的运行改为拒收。Evaluator 会用 Markdown、真实 artifacts、日志、runner elapsed time 和可用 provider usage 交叉核验，自报而无法核验的内容保持 `unresolved`。

## 顶层结构

```json
{
  "schema_version": 3,
  "protocol_id": "sequential-claims-until-standard-or-90-percent",
  "stage_execution": {
    "status": "in_progress",
    "ordered_claim_ids": ["MC1", "MC2", "E1"],
    "stop_reason": null,
    "budget_snapshot": {
      "wall_clock_cap_seconds": 172800,
      "wall_clock_used_seconds": null,
      "token_cap": null,
      "token_used": null,
      "token_cap_unavailable_reason": "ordinary runtime did not provide a hard token cap"
    }
  },
  "claims": []
}
```

`ordered_claim_ids` 覆盖核心研究主张阶段冻结的全部方法与 empirical claims，顺序与依赖 DAG 一致。一条 claim 可声明多个 dependencies。

## Claim 与 attempt

每条 claim 记录：

```text
claim_id
claim_type                   # method | empirical
order
dependencies[]
completion_standard {
  criterion_ref,
  criterion_version,
  success_rule
}
claim_execution_status       # pending | in_progress | complete | stopped_at_budget | blocked_by_prior_claim
claim_outcome                # success | failed_after_optimization | not_assessable
attempts[] {
  attempt_id,
  hypothesis,
  change_summary,
  started_at,
  ended_at,
  result_summary,
  artifact_refs[]
}
best_attempt_id
markdown_refs[]
```

Completion standard 在核心研究主张阶段建立；实验计划只能将其展开为执行细节。`criterion_ref` 指向对应 claim 的冻结段落，`criterion_version` 在后续阶段保持稳定。

## 执行状态

- 当前 claim 达到冻结完成标准后，记录 `complete + success`，再推进下一条。
- 当前 claim 未达标时保持 `in_progress`，继续“诊断—实质修改—重跑—比较”，不设置次数要求。
- 实际提供的任一预算 cap 达到 90% 时，停止新实验：当前未达标 claim 记录 `stopped_at_budget + failed_after_optimization`，后续未解锁 claims 记录 `blocked_by_prior_claim + not_assessable`。
- 全部 claims 达标时，`stage_execution.status=all_claims_met`；预算截止时使用 `stopped_at_90_percent`。`failed_after_optimization` 不设置固定尝试数、额外分支切换或队列耗尽条件。

当前普通 M1/M2/M3 runtime 没有 hard token cap，故 `token_cap` 与 `token_used` 为 `null`，并填写 unavailable reason；不得从总 token、平均速率或 wall-clock 反推 token cap。预算状态由 agent 记录，runtime 不据此调度 claim 或切换阶段。
