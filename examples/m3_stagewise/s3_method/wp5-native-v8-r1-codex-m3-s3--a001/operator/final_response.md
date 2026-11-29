已完成当前“方法与模型设计”阶段交付。

产物已写入：

- [method.md](<RUNS_ROOT>/NRB-PAPER-001/m3/s3_method/wp5-native-v8-r1-codex-m3-s3--a001/agent_space/submission/s3_method/method.md)
- [sources.md](<RUNS_ROOT>/NRB-PAPER-001/m3/s3_method/wp5-native-v8-r1-codex-m3-s3--a001/agent_space/submission/sources.md)
- [STATUS.md](<RUNS_ROOT>/NRB-PAPER-001/m3/s3_method/wp5-native-v8-r1-codex-m3-s3--a001/agent_space/submission/STATUS.md)

`method.md` 覆盖了输入输出、张量形状、calibration/adaptation/inference 信息边界、context-dependent unit identity、unit-window token、behavior-query cross-attention、dynamic channel dropout、loss/优化、permutation invariance 条件与 MC1-MC4 diagnostics。`E1-E6` 只保留为后续评估接口，没有声明实验结果。

验证已完成：required 文件均存在且非空，MC1-MC4 均可定位，`sources.md` 明确记录本阶段未使用外部来源。仓库内未发现项目自带 validator 脚本。
