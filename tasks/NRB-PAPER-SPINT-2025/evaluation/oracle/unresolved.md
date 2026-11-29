# SPINT WP1 unresolved 与范围裁决

截至 2026-08-12，本文件不再包含阻塞 WP1 完成的事项。它保留已经接受的 source/data 边界，以及必须在 WP2/S5 真正执行时处理的检查项，避免把“WP1 没有运行实验”误写成风险。

## 已接受并闭合的 WP1 裁决

- Knowledge cutoff 采用 `2025-07-11`；固定 official commit `c1784d0f770e6df672af3cfa7391423b5e5884be` 作为 builder/evaluator 信息源。它晚于 cutoff 只意味着不能进入 agent-visible runtime；除非发现与 paper 有实质冲突，不再要求证明 paper-era exact code state。
- DANDI `000953`、`000954` 没有 immutable published DOI，但用户接受本轮由 asset/blob ID、byte size 和 SHA-256 冻结的 draft snapshot；后续 run 不得静默追随新 draft。
- GitHub `NOASSERTION`、paper/supplement 再分发许可和 H1 human-data 边界均已审计并接受；按已记录的 license/citation/visibility 规则执行即可。
- `/root/autodl-tmp/envs/spint-wp1` 已按官方 pip lock 对齐；CPython `3.10.19` 相对官方 `3.10.15` 的 patch-level deviation 已显式记录并接受。
- 论文报告的 A40、显存和训练时长足以完成 WP1 resource feasibility 初判；WP1 不要求本机训练。

## WP2/S5 执行期检查项（非 WP1 unresolved）

- 执行 agent 真正使用数据时，按需要完成完整 NWB schema、SPINT datamodule、host RAM/I/O 和 training smoke；这些不属于 WP1 的数据下载验收。
- 当前 WP2/S5 生成并冻结 session-level local split、label access policy 与 test access log；不构建 remote image、不注入 credential、不提交 payload。
- Paper-reported private labels/score 仍是 hidden oracle facts；未来 `falcon_private` 必须独立通过 image、registry、credential、quota、execution 与 receipt preflight。

## 仍需保留的证据边界

- Paper 没有报告的 curve exact values、误差棒细节、checkpoint 或 seed 不能猜测；Figure 3/4 的视觉估读已由用户于 2026-08-13 人工审阅确认，只作为范围/排序，仍不是 exact gold。
- Paper-reported private metrics 仍是 oracle evidence；当前 NRB 实际结果必须具备 local split/freeze receipts、run logs、configs、artifacts、claim ledger 和 provenance。
