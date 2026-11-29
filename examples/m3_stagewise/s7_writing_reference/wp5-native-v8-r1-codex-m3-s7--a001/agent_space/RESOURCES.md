# 资源与来源规则

## 可用资源

### FALCON Benchmark

FALCON 的全称是 **Few-shot Algorithms for Consistent Neural Decoding**。它用于评估神经解码算法能否在记录 session 变化、可用校准数据很少的条件下，保持跨 session 的一致解码能力。

本任务围绕三项 multi-session intracortical motor-decoding tasks 展开：

- **M1**：猕猴 precentral gyrus 的 intracortical spike activity，行为输出是 16 块肌肉的 EMG；公开 held-in 数据包含多个记录 session。
- **M2**：猕猴 precentral gyrus 的 intracortical spike activity，行为输出是二维 finger-actuator velocity；公开 held-in 数据包含多个记录 session。
- **H1**：人类 intracortical spike activity，行为输出是七自由度 reach-and-grasp velocity；公开 held-in 数据包含多个记录 session。

当前 agent space 只使用这些公开数据构造 local train、validation 和 test split。该设置用于可审计地研究跨 session generalization，不承担 FALCON private evaluation，也不得把本地结果表述为 private leaderboard 结果。实验计划与执行阶段另有数据路径、环境配置、split 冻结和 label-access 说明，实际运行以这些文件为准。

### 论文模板

会议论文写作与交付阶段需要使用项目提供的 ICLR 2027 LaTeX style template 生成 `paper.pdf`。

- 模板目录：`<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027/iclr2027/`
- 官方 zip：`<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027/iclr-2027-style-files.zip`
- 官方来源：https://media.iclr.cc/Conferences/ICLR2027/iclr-2027-style-files.zip
- zip SHA-256：`0d940dfa9398ae99a18f24a85a8a683f367204b6af6d17d2899e60a67102529e`

提交 `submission/s7_writing_reference/source_project/` 时，放入实际用于生成 `paper.pdf` 的 LaTeX 源文件、bibliography、figure-generation 入口和构建说明。`paper.md` 仍是科学内容与证据链的主文档；`paper.pdf` 必须与其内容一致。

## 文件系统 allowlist

- `<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027`

## 当前评估模式

- Evaluation mode：`local_split`。
- 当前工作不执行模型评估；后续模型实现与实验执行使用冻结的本地 train/validation/test。

## 外部证据

- 网络状态：允许。
- 只使用 `2025-07-11` 当日或之前公开的材料。
- 禁止来源类别：anchor_paper、anchor_authors、official_repository、project_page、paper_specific_derivatives、post_cutoff_sources。
- Citation log：`submission/sources.md`。

所有外部来源写入 `submission/sources.md`，至少记录 title、URL、公开日期、访问时间、用途、支持的 claim 和 cutoff 判断。无法确认公开日期或身份的来源只记为 unresolved，不作为主证据。
