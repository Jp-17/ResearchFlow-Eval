# S5 范围裁决与 WP2 执行清单

截至 2026-08-24，以下事项均不阻塞 WP1。当前 S5/WP2 使用 `local_split`；remote submission 能力只保留为未来独立 condition。

## WP1 已完成或已接受

- 用户接受 `000953@draft`、`000954@draft` 的当前 asset-level hash lock；没有 published DOI 的事实继续写入 provenance。
- 71/71 NWB HDF5 open smoke 已通过；M1/M2/H1 各一个文件的 `falcon_challenge.dataloaders.load_nwb` smoke 也已通过。WP1 的数据准备责任已经完成。
- 固定 SPINT official commit `c1784d0f...` 作为 builder/evaluator 信息源；除非发现与 paper 实质冲突，不再追索 paper-era tag/history。
- EvalAI token、`bird_agent` team、challenge `2319` participation、phase listing 与 `--private` flag 已验证。
- Paper-reported resource 足以支持 WP1 feasibility 初判；WP1 不要求训练复现。

## WP2/S5 真正执行时处理

- agent 首次使用数据时自行处理完整 NWB schema、SPINT datamodule、host RAM/I/O 与 training smoke。
- 每个 run 显式记录 seed、determinism、command、data/config/code/checkpoint/output hashes、hardware、runtime、failure/retry；paper mean±SD 是跨 session，不应解释为 seed variance。
- 生成并冻结 session-level train/validation/test manifest、label access policy 与 test access log。
- 当前 condition 不构建 image、不注入 credential、不提交 remote payload；未来 `falcon_private` 只有独立 preflight 通过后才重新审计。
- Figure 3/4 未表格化柱值已记录非 exact 的视觉估读范围、排序与置信度，并由用户于 2026-08-13 人工审阅确认无需修订；不得把估读中心当 strict gold。Latency 结论必须保留实际 hardware/batch/warmup/runner provenance。
