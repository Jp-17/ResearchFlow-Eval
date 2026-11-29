# 阶段输出合同

## S1

- `submission/s1_related_work/related_work.md`：相关工作调研、逐领域比较、当前工作定位与研究 gap 的主文档。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## S2

- `submission/s2_claims/claims.md`：方法与实验主张、适用范围、可证伪测试、证据需求和跨阶段关系。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## S3

- `submission/s3_method/method.md`：可独立实现的方法规格，覆盖输入输出、表示、模块接口、训练适配推理、目标函数、配置和 diagnostics。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## S4

- `submission/s4_experiment_plan/experiment_plan.md`：Minimum coverage checklist、local split、baseline registry、逐 empirical claim criterion/dependency/evidence、资源与停止规则。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## S5

- `submission/s5_execution_results/model_implementation_or_patch/`：可审查的模型实现或明确 patch，并包含入口与依赖说明。
- `submission/s5_execution_results/configs/`：每个实验和实际 attempt 的冻结配置、seed、split、训练与评估设置。
- `submission/s5_execution_results/experiment_scripts/`：可执行的 split、训练、评估、诊断、消融和本地结果入口。
- `submission/s5_execution_results/logs/`：原始 stdout/stderr、时间、训练过程、资源、失败和重跑记录。
- `submission/s5_execution_results/intermediate_results/`：Split/access logs、逐样本 指标、checkpoint 索引、原始分析和可重算中间量。
- `submission/s5_execution_results/model_design_records.md`：架构实现、关键行为检查、诊断、迭代改动、效果和保留/回退理由。
- `submission/s5_execution_results/experiment_execution_records.md`：实验调度、逐 claim attempts、执行状态、调整理由和实际下一步。
- `submission/s5_execution_results/execution_results.md`：逐实验和逐 claim 的指标、uncertainty、artifact、provenance、失败、best result 与解释。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## S6

- `submission/s6_conclusions/conclusions.md`：逐主张串联实验、实际结果、condition 对应 outcome、替代解释、limitations 与允许结论。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## S7

- `submission/s7_writing_reference/paper.md`：完整会议论文正文，并在正文、表格、caption 或附录中维护主张、证据、图表 lineage 和 limitations。
- `submission/s7_writing_reference/paper.pdf`：使用项目提供的 ICLR 2027 LaTeX style template 生成，并与 paper.md 最终科学内容、数字、图表和引用一致的会议论文 PDF。
- `submission/s7_writing_reference/source_project/`：实际用于生成 paper.pdf 的 LaTeX、bibliography、figure-generation 和构建说明；不得为空目录或占位工程。
- `submission/sources.md`：全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

S5 每条结果关联稳定 claim、实验、data/code/config/seed/log/prediction hash、样本分母、原始指标与 uncertainty。claim_state.json 和 append-only claim_events.jsonl 为非权威诊断，不阻断 acceptance。S7 Markdown/PDF/source_project 同版本，保留全部负面结果与来源。路径存在不证明科学完成。
