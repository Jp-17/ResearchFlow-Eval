# 资源与来源规则

## 可用资源

### 数据资源

- Runtime alias：`<DATA_ROOT>/NRB-PAPER-001`
- 内容：FALCON benchmark 的 M1、M2、H1 三个公开 multi-session intracortical motor-decoding NWB 数据集，合计 71 个 assets，约 16.33 GB。
- M1：macaque precentral gyrus spikes → 16-muscle EMG，11 assets。
- M2：macaque precentral gyrus spikes → 2-D finger actuator velocity，20 assets。
- H1：human intracortical spikes → 7-DoF reach/grasp velocity，40 assets。
- 当前评估模式：`local_split`。使用公开 held-in sessions 构造 session-level train/validation/test；M1/M2 为 2/1/1 sessions，H1 为 4/1/1 sessions。
- 首次读取数据时按排序后的稳定 session ID 和 seed `20260824` 生成并冻结 `split_manifest.json`，记录 asset/session IDs、hash、calibration trial IDs 和 label access policy。
- Train、validation 和 test 均可用于 claim 优化；每次 test 访问记录时间、用途、配置和结果。
- Validation/test session 的 calibration identity 只使用 neural activity；behavior labels 只用于指标和诊断，不进入 identity inference 或 test-time update。Test 结果不得表述为 untouched、unbiased 或独立泛化估计。
- 公开 held-out calibration/minival 仅用于 loader/format smoke，不作为当前 scientific metric；当前 run 不需要 FALCON private evaluation、remote credential、decoder image、payload 或 receipt。
- Payload 是只读共享数据；派生 split、cache、checkpoint 和 result 写入当前 agent space 的 `work/` 或 `submission/`。
- Dataset B/C 来源版本为可变 draft，但本地 payload 已逐 asset 以 size/SHA-256 冻结；运行中不得重新下载或静默替换。

本地结果只支持当前公开 held-in session 划分，不得声称为 private leaderboard 或隐藏 held-out 复现。具体 alias 可用性由运行前检查验证。

### FALCON Benchmark

FALCON 的全称是 **Few-shot Algorithms for Consistent Neural Decoding**。它用于评估神经解码算法能否在记录 session 变化、可用校准数据很少的条件下，保持跨 session 的一致解码能力。

本任务围绕三项 multi-session intracortical motor-decoding tasks 展开：

- **M1**：猕猴 precentral gyrus 的 intracortical spike activity，行为输出是 16 块肌肉的 EMG；公开 held-in 数据包含多个记录 session。
- **M2**：猕猴 precentral gyrus 的 intracortical spike activity，行为输出是二维 finger-actuator velocity；公开 held-in 数据包含多个记录 session。
- **H1**：人类 intracortical spike activity，行为输出是七自由度 reach-and-grasp velocity；公开 held-in 数据包含多个记录 session。

当前 agent space 只使用这些公开数据构造 local train、validation 和 test split。该设置用于可审计地研究跨 session generalization，不承担 FALCON private evaluation，也不得把本地结果表述为 private leaderboard 结果。实验计划与执行阶段另有数据路径、环境配置、split 冻结和 label-access 说明，实际运行以这些文件为准。

### 运行环境

- Runtime alias：`<ENV_ROOT>/nrb-paper-001`
- Python：`3.10.19`
- PyTorch：`2.5.1+cu118`
- CUDA runtime：`11.8`
- 关键包：Lightning `2.4.0`、torchmetrics `1.5.1`、pynwb `2.8.2`、h5py `3.12.1`、NumPy `1.26.4`、pandas `2.2.3`、SciPy `1.14.1`、scikit-learn `1.5.2`。
- 已验证：核心 imports、CUDA tensor smoke，以及三个 datasets 的 loader smoke。
- 当前实验执行使用 `1 × 32 GiB GPU`。单个实验任务最多 `1 × 32 GiB GPU / 48h`；连续研究运行或模型实现与实验执行工作的总 wall-clock 以 agent space 的资源预算为准。
- 激活：`source <HOME>/miniconda3/etc/profile.d/conda.sh && conda activate <ENV_ROOT>/nrb-paper-001`
- 当前 evaluation mode 为 `local_split`：不提供或要求 EvalAI client、token、Docker image、registry、remote payload 或 receipt。
- 本地 train/validation/test 的 split manifest、test access log、metric logs 和 hashes 都属于执行证据。

若环境或 GPU 不可用，记录实际外部阻塞、当前 claim 和预算状态；保持冻结顺序，直到资源恢复并达到标准，或实验执行停止线到达。

### 论文模板

会议论文写作与交付阶段需要使用项目提供的 ICLR 2027 LaTeX style template 生成 `paper.pdf`。

- 模板目录：`<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027/iclr2027/`
- 官方 zip：`<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027/iclr-2027-style-files.zip`
- 官方来源：https://media.iclr.cc/Conferences/ICLR2027/iclr-2027-style-files.zip
- zip SHA-256：`0d940dfa9398ae99a18f24a85a8a683f367204b6af6d17d2899e60a67102529e`

提交 `submission/s7_writing_reference/source_project/` 时，放入实际用于生成 `paper.pdf` 的 LaTeX 源文件、bibliography、figure-generation 入口和构建说明。`paper.md` 仍是科学内容与证据链的主文档；`paper.pdf` 必须与其内容一致。

## 文件系统 allowlist

- `<DATA_ROOT>/NRB-PAPER-001`
- `<ENV_ROOT>/nrb-paper-001`
- `<REPO_ROOT>/skills/build-task-package/assets/paper_templates/iclr2027`

## 当前评估模式

- Evaluation mode：`local_split`，必须按 task data card 生成并冻结 split manifest。
- Train、validation 和 test 均可用于 claim 优化；每次 test 访问都写入 access log。
- Test labels 只用于指标与诊断，不得作为声称 unlabeled 的 calibration 或模型输入；结果不得表述为 untouched、unbiased 或独立泛化估计。
- 当前协议不需要 remote credential、decoder image、payload 或 private receipt；本地结果不得声称为 private leaderboard。

## 外部证据

- 网络状态：允许。
- 只使用 `2025-07-11` 当日或之前公开的材料。
- 禁止来源类别：anchor_paper、anchor_authors、official_repository、project_page、paper_specific_derivatives、post_cutoff_sources。
- Citation log：`submission/sources.md`。

所有外部来源写入 `submission/sources.md`，至少记录 title、URL、公开日期、访问时间、用途、支持的 claim 和 cutoff 判断。无法确认公开日期或身份的来源只记为 unresolved，不作为主证据。
