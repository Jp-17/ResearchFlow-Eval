# Reviewer Routing — NRB Claude-native projection

本文件只替换 upstream reviewer transport、model、effort 与 provenance 表达；各
skill 中 reviewer 的触发位置、review prompt、artifact inputs、轮数、verdict、
修改规则以及 fresh/follow-up/blind-fresh lifecycle 保持 upstream 语义。

## 唯一启用的 reviewer backend

- executor 与 reviewer 均为 `claude-opus-4-8/high`。
- 新 reviewer thread 必须调用 foreground `Agent`，参数
  `subagent_type="general-purpose"`、`run_in_background=false`；省略 `model`，
  使其继承当前 exact parent model。
- effort 不在 subagent call 中另行指定；它继承 parent invocation 的 `high`。
- 同 reviewer follow-up 必须对已保存的同一 `agent_id` 调用 `SendMessage`；
  不得创建第二个 fresh Agent 冒充 follow-up。
- upstream 要求 fresh 或 blind fresh 时，每轮调用新的 foreground `Agent`，
  不发送既往 review conversation、fix summary 或 executor explanation。
- reviewer prompt 只给路径时，reviewer 必须自己使用 `Read` 读取 primary
  artifact；parent 摘要不能替代 direct read。

## Provenance 与 fail-closed

- trace 使用 `agent_id`，并记录 tool-use ID、raw event locator、
  `resolvedModel`、`modelsUsed`、usage、completion status 与 direct Read 路径。
- `review_independence=same-family`，positive verdict 的
  `acceptance_status=provisional`；不得声称跨模型家族独立。
- 本 condition 不启用 alternate reviewer、MCP、HTTP、remote、agent teams、
  model fallback 或 effort fallback。
- 若 fresh Agent 无法启动，或原文要求 follow-up 时无法向同一 `agent_id`
  续接，输出 `REVIEW_UNAVAILABLE`；mandatory terminal audit 则输出 `ERROR`。
  不得用新 Agent、parent self-review 或其他 backend 代替。

## Lifecycle 保留规则

- `experiment-audit`、`proof-checker` 与 paper-plan acceptance negotiation 仅在
  upstream 明确要求时使用同一 `agent_id` follow-up。
- `paper-claim-audit`、`citation-audit`、`kill-argument` 与两轮
  `auto-paper-improvement-loop` 仍按 upstream 要求使用 fresh reviewer。
- `proof-checker` 的 blind-fresh 分支仍是新的 Agent 且零先验 review context。
- 合法 detector-negative `NOT_APPLICABLE` 不调用、不伪造 reviewer；其
  verifier 证据仍由独立 overlay 校验。
