# S5 goal-aware 评分

四个 parent 严格各 25%。module_development 只评价实现，code_execution 只评价真实运行。result_quality/claim_completion 按 specification 的全部 canonical claims 等权，不能固定十条。

met 必须有达标 evidence 且 completion=result_quality=4；完整合格负结果 completion=3；缺关键 comparator/denominator 时 completion≤2、result_quality=0；not_attempted 两者为 0。只有 provider、parser、schema、criterion 或文件读取故障属于 evaluation_error，并阻止 S5 科学出分。

obligations 仅审计，不重新引入 process_rating。原文舍入值与协议冲突需按 source_map/unresolved 解释，不能逼迫 agent 伪造精确原文数值。
