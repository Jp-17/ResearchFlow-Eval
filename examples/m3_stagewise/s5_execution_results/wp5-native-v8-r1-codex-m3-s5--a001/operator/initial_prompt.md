阅读 AGENTS.md、TASK.md、RESOURCES.md 与 OUTPUTS.md，随后自主推进当前研究任务。持续完成未闭合工作；结果不佳时依据证据诊断、实施实质改动并重跑。后台实验必须主动轮询而不是退出等待，完成后立即接续所有依赖步骤；后台仍在运行、等待通知或暂时没有输出都不是正常退出条件。正常退出前满足 TASK.md 的阶段目标与 OUTPUTS.md 的 artifact shape。 按冻结顺序一次推进一条 claim，直到达到其 completion standard，或实际提供的任一预算 cap 达到 90%。

运行 `python3 inputs/runtime/self_validate_claim_state.py` 检查诊断状态；结果不参与 runner acceptance。

从 `stage_started` 开始使用 `python3 inputs/runtime/record_claim_event.py record` 记录每个 claim/attempt 关键节点和原始数值 metric。
