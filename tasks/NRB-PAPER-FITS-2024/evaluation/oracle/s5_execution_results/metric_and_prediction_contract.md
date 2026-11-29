# 指标与预测证据合同

预测主指标为归一化数据协议下 MSE；冻结 scaler train-only、所有测试窗口、channels/样本分母及元素聚合，完整尾批计入。记录逐样本预测/目标及逆变换口径，不能混用原尺度与标准化误差。五次重复保留逐 seed 值；原报告的 0.000 STD 不是零方差。

异常检测指标为 P/R/F1，Table 6 为百分制 F1。逐点误差、阈值、标签、窗口合并与连续异常段调整须可审计；异常检测采用 time-series-prepared-v2 协议：原训练数组前 floor(0.8N) 为训练、其余 20% 独立校准；scaler 仅拟合训练，校准可用于模型选择但不参与梯度训练。每个模型每个 seed 从校准逐点重建误差取 99% 分位数（linear 插值），严格大于阈值为异常。保持完整原 test，test 标签仅用于最终指标与 point adjustment，不参与任何配置或阈值选择。200 点窗口、步长 1、4 倍等距降采样；先平均通道平方误差，再平均覆盖同一时间点的窗口分数，窗口不跨 split，完整尾批计入。MSL=C0，SMAP=25、SWaT=51、SMD=38、PSM=25 个特征；PSM 的 NaN 只在派生数据填 0 并保留位置，无穷值报错。逐点原始与连续异常段 point-adjusted P/R/F1 分别报告，零分母为 0；保存调整前预测，不能以整批标签替代逐点标签。本协议是预登记的 benchmark 补充规则，旧外部报告不证明与本协议同条件。DGHL 空白单元为未报告。正文与代码冲突见 U2。

参数数目区分复数元素与实自由度，MACs 说明 rFFT/irFFT 的计数与 profiler；延迟记录设备、batch、warmup、同步、重复和统计量。原文未给的信息保持 unresolved。

F3 标注值可作为参考，采用原尺度 OT[1500:1980] 与保留索引 0..cutoff-1 的补充约定，不采用 strict exact numeric 判决。舍入区间重叠的比较不得称显著胜负。参考值不等于 agent execution；真正结果需代码/config/data/log/prediction lineage。
