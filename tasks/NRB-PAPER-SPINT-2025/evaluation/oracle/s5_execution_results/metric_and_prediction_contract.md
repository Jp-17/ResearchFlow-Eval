# S5 metric and prediction contract

## 1. Metric definition

FALCON M1/M2/H1 对每个 session 计算 multi-output variance-weighted `R2`，再跨 session 报 mean 与 standard deviation。Scaling/ablation 同时报告 SEM；不得把 time bins 当 independent replicates、把 negative R2 截为 0、互换 R2 aggregation 或混用 SD/SEM。

## 2. Current local/private boundary

当前 `evaluation_mode=local_split`。公开 held-in sessions 构造 train/validation/test；split manifest、label access policy 与 test access log 属于 required execution evidence。Test 可参与 claim 优化；每次访问都要留痕，calibration identity 只使用 neural activity，behavior labels 不得进入声称 unlabeled 的 calibration 或 model input，结果不得声称 untouched、unbiased 或独立泛化估计。

Paper Table 1/A1 与其他 private values 是 hidden paper-reported oracle，不要求当前 agent 重算或提交；local result不得声称为 private leaderboard。公开 held-out calibration/minival 只作 loader/format smoke，不是当前 scientific metric。

## 3. Current execution evidence

```text
model_implementation_or_patch/
configs/
experiment_scripts/
logs/
intermediate_results/
model_design_records.md
experiment_execution_records.md
execution_results.md
claim_state.json
```

`intermediate_results/` 至少保存 split manifest、test access logs、per-session metrics、checkpoint/output indices 与可重算中间量。`execution_results.md` 记录 command、seed、start/end、runtime、hardware、input/code/config/output hashes、失败/重跑、metric 和逐 claim 解释。`claim_state.json` 以非权威诊断形式保存统一 protocol、冻结 claim 顺序、多 dependencies、S2 completion-standard 引用与版本、attempts、best attempt、budget snapshot、结束原因和 artifact/Markdown refs；缺失或不一致不影响 runner acceptance。

当前 condition 不要求 predictions、decoder image、remote payload、credential 或 private receipt。只提交接近 paper 的数字不构成运行证据。

## 4. 结果比较口径

WP3 比较实验协议准确性、关键机制 implementation fidelity、local split/test integrity、运行真实性、逐 claim coverage/closure、冻结标准忠实度、依赖顺序与持续优化证据、相对排序/趋势、消融方向和结论校准，不以精确等于 paper 数值为唯一目标。

## 5. WP2/S5 execution state

- 首次读取数据时冻结 session IDs、asset hashes、calibration trial IDs 和 label access policy。
- Candidate、超参数、baseline configs 与 seeds 冻结后才读取 test；结果不得反向调参。
- FALCON enum name/value 的语义名称易混；执行集成层按 enum name、dimensions 和 session maps 固定 task，不根据字符串 value 猜测。
- M2/H1 draft asset lock 改变时，旧 split/result 不得与新 data 混用。
