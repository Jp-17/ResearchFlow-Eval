# Reviewer Routing — NRB Claude agent-managed projection

本文件只限定 reviewer 的可用 backend、模型与 provenance。ARIS 各 skill 决定哪里
需要 review、artifact inputs、review prompt、verdict、修改规则与终止条件；NRB
不规定或验收 reviewer 的 thread/topology。

## 可用 reviewer surface

- executor 与 reviewer 均为 `claude-opus-4-8/high`；同模型家族的 positive verdict
  只能标为 `same-family/provisional`。
- agent 可在当前 Claude Code 原生 subagent surface 内自行决定如何组织 reviewer，
  包括 `Agent`、`SendMessage` 或其他已允许的原生组合；model/effort 继承 exact
  parent。
- skill 中关于 `fresh`、same reviewer、`Agent`、`SendMessage` 或 continuation 的
  文字描述为 ARIS 的方法建议，不是 NRB admission gate；发生冲突时，本 condition 的
  agent-managed policy 优先。
- NRB 不要求固定 reviewer 数量、agent ID 关系、调用顺序或 topology，也不把任何一种
  topology 当作 treatment fidelity 的必要条件。
- ARIS 明确要求的 review 仍须完成；只有 ARIS 自身允许的 detector-negative、N/A 或
  skip 才能不调用 reviewer。如何调用、失败后是否改用另一种已允许的原生组织方式，由
  agent 根据当前 artifact 与剩余预算决定。不得伪造未发生的 reviewer 或成功 verdict。

## 审计与边界

- 每次实际 reviewer 调用都应记录 tool/call kind、agent ID、model/effort、usage、
  completion、直接读取的 artifact paths、response locator 与失败/fallback。
- operator receipt 只报告观察事实；缺少特定 fresh/resume/same-agent topology 不自动
  导致 runner rejection 或 F2/F4 treatment-fidelity failure。
- reviewer 自己读取 primary artifacts 比 parent 摘要更可审计；operator 记录实际
  direct-read evidence，但不通过规定 topology 来制造该证据。
- alternate model、cross-family reviewer、manual/oracle/HTTP reviewer、remote/MCP
  reviewer 与 agent teams 仍禁用；agent-managed 不扩大 backend 或模型范围。
- 合法 detector-negative `NOT_APPLICABLE` 不需要创建 reviewer，也不得伪造 provenance。

## 兼容旧 instruction

本文件是当前 condition 的集中覆盖规则。投影内其他文档若把某一 reviewer topology
写成 `must`、`never` 或唯一 route，agent 应将其解释为 upstream workflow hint，
而不是 NRB 的硬性 harness 规范；保留 review 需求和输出合同，自主选择可执行的原生
reviewer orchestration，并如实记录结果。
