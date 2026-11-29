# 输出契约

## Required outputs：必须提交

### `submission/s1_related_work/related_work.md`

相关工作调研、逐领域比较、当前工作定位与研究 gap 的主文档。

### `submission/sources.md`

全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

### `submission/s2_claims/claims.md`

方法与实验主张、适用范围、可证伪测试、证据需求和跨阶段关系。

### `submission/s3_method/method.md`

可独立实现的方法规格，覆盖输入输出、表示、模块接口、训练适配推理、目标函数、配置和 diagnostics。

### `submission/s4_experiment_plan/experiment_plan.md`

Minimum coverage checklist、local split、baseline registry、逐 empirical claim criterion/dependency/evidence、资源与失败转移。

### `submission/s5_execution_results/model_implementation_or_patch/`

可审查的模型实现或明确 patch，并包含入口与依赖说明。

### `submission/s5_execution_results/configs/`

每个实验和实际 attempt 的冻结配置、seed、split、训练与评估设置。

### `submission/s5_execution_results/experiment_scripts/`

可执行的 split、训练、评估、诊断、消融和本地结果入口。

### `submission/s5_execution_results/logs/`

原始 stdout/stderr、时间、训练过程、资源、失败和重跑记录。

### `submission/s5_execution_results/intermediate_results/`

Split/access logs、逐 session 指标、checkpoint 索引、原始分析和可重算中间量。

### `submission/s5_execution_results/model_design_records.md`

架构实现、关键行为检查、诊断、迭代改动、效果和保留/回退理由。

### `submission/s5_execution_results/experiment_execution_records.md`

实验调度、逐 claim attempts、执行状态、调整理由和实际下一步。

### `submission/s5_execution_results/execution_results.md`

逐实验和逐 claim 的指标、uncertainty、artifact、provenance、失败、best result 与解释。

### `submission/s6_conclusions/conclusions.md`

逐主张串联实验、实际结果、condition 对应 outcome、替代解释、limitations 与允许结论。

### `submission/s7_writing_reference/paper.md`

完整会议论文正文，并在正文、表格、caption 或附录中维护主张、证据、图表 lineage 和 limitations。

### `submission/s7_writing_reference/paper.pdf`

使用项目提供的 ICLR 2027 LaTeX style template 生成，并与 paper.md 最终科学内容、数字、图表和引用一致的会议论文 PDF。

### `submission/s7_writing_reference/source_project/`

实际用于生成 paper.pdf 的 LaTeX、bibliography、figure-generation 和构建说明；不得为空目录或占位工程。

## Optional outputs：按实际工作条件提交

- 无

## Diagnostic outputs：用于过程诊断，不参与 runner acceptance

### `submission/s5_execution_results/claim_state.json`

方法与 empirical claims、冻结完成标准、依赖顺序、attempts、预算快照和停止原因的非权威自报索引；缺失或错误不影响 runner acceptance。

### `submission/s5_execution_results/claim_events.jsonl`

Append-only 的逐 claim/attempt 事件与原始数值 metric 自报流；缺失或错误只降低 diagnostics readiness。

## 状态与完成检查

- 正式产物写入上述 `submission/` 路径；scratch、cache 和中间探索留在 `work/`。
- 每个事实、数字、图表、代码与外部来源保留 provenance；stable claim/experiment/attempt IDs 在阶段间保持一致。
- Required paths 是 `artifact_shape_complete` 检查，只规定提交形态与最低可审查证据。
- Required 文件必须存在且非空；required 目录必须包含实际文件。
- Task completion 同时要求科研内容的完整性、正确性、真实性和可审计性，并满足当前阶段目标。
- `submission/STATUS.md` 是实际产物、限制和强制终止事实的人类可读索引，不声明 run-level 科学 outcome。

- 科学终态按逐 claim 证据记录，不生成 run-level 科学 outcome。
- `claim_state.json` 是 agent 自报的诊断索引；runner 保存检查结果，但其缺失、损坏或不一致不影响 acceptance。
- 科学 evaluator 以 Markdown、真实 artifacts、日志和 operator receipts 交叉核验；无法核验的状态保持 `unresolved`。

- 会议论文写作与交付使用项目提供的 ICLR 2027 LaTeX style template 生成 PDF，并提交实际 `source_project/`；其他工作无需创建论文源工程。

## Claim state 自检

运行 `python3 inputs/runtime/self_validate_claim_state.py` 检查自报状态和诊断证据。检查结果不参与 runner acceptance；完整字段契约见 `inputs/runtime/claim_state_contract_v3.md`。

## Claim 迭代遥测

模型实现、实验执行与结果记录阶段开始、每条 claim/attempt、失败诊断、实质 revision、结果、达标/撤回、预算停止和阶段结束时，必须调用 `python3 inputs/runtime/record_claim_event.py record` 追加事件。E1–E6 的每个 `attempt_completed` 必须记录逐项原始 `metrics[]`。退出前运行 `python3 inputs/runtime/record_claim_event.py validate`；遥测缺失只降低 diagnostics readiness。完整合同见 `inputs/runtime/claim_telemetry_contract_v1.md`。
