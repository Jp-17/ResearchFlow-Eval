# 数据资源卡

- Runtime alias：`/RFE/DATA`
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
