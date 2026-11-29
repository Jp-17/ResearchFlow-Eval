# FALCON Benchmark

FALCON 的全称是 **Few-shot Algorithms for Consistent Neural Decoding**。它用于评估神经解码算法能否在记录 session 变化、可用校准数据很少的条件下，保持跨 session 的一致解码能力。

本任务围绕三项 multi-session intracortical motor-decoding tasks 展开：

- **M1**：猕猴 precentral gyrus 的 intracortical spike activity，行为输出是 16 块肌肉的 EMG；公开 held-in 数据包含多个记录 session。
- **M2**：猕猴 precentral gyrus 的 intracortical spike activity，行为输出是二维 finger-actuator velocity；公开 held-in 数据包含多个记录 session。
- **H1**：人类 intracortical spike activity，行为输出是七自由度 reach-and-grasp velocity；公开 held-in 数据包含多个记录 session。

当前 agent space 只使用这些公开数据构造 local train、validation 和 test split。该设置用于可审计地研究跨 session generalization，不承担 FALCON private evaluation，也不得把本地结果表述为 private leaderboard 结果。实验计划与执行阶段另有数据路径、环境配置、split 冻结和 label-access 说明，实际运行以这些文件为准。
