# 数据资源

只读快照：`/RFE/DATA`。文件 hash 见 `snapshot_manifest.json`，全量语义检查、形状、划分见 `data_inventory.json`，共同处理协议见 `processing_protocol.json`。原始文件与派生数组分别保留，未预先标准化。

预测 CSV 位于 `forecasting/`，包括 ETT 四子集、Weather、Electricity、Traffic。Weather 原件有两行共享 `2020-05-12 06:00:00` 时间戳；完整保留行序与行数，划分按行索引，不去重。

异常检测统一读取 `derived/anomaly/<dataset>/<dataset>_{train,test,test_label}.npy`，dataset 为 MSL、SMAP、SMD、PSM、SWAT。MSL 仅 C0 一特征，SMAP=25、SMD=38、PSM=25、SWAT=51。标签是一维独立数组，不得作为输入。SWAT 训练/测试行数为 495000/449919。PSM 原训练有 4195 个 NaN，仅派生数组填 0，位置存于 `train_nan_positions.npy`，不删行。所有数组均已全量检查有限值、标签范围与长度。

每个原训练数组按原行序以前 floor(0.8N) 作训练，其余独立校准；scaler 只拟合前段。校准允许模型选择、不参与梯度训练；每模型每 seed 以校准逐点分数 99% linear 分位数冻结阈值，严格大于才判异常。窗口 200、步长 1、下采样 4；通道误差均值后逐点平均重叠窗口，窗口不跨 split、保留全测试和尾批。原始与 point-adjusted P/R/F1 分开，零分母记 0。测试标签只用于最终评价和 point adjustment，不能选阈值。

进一步处理、训练和 scaler 写入当前工作区，不修改快照。登记测试访问目的与样本分母；重复使用的测试结果不得声称 untouched。训练 seeds 固定为 [0,1,2,3,4]，不同于研究系统 replicate。
