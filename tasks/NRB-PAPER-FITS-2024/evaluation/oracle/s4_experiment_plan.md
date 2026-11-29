# 实验计划与证据协议

## 共享数据边界

长期预测采用按时间顺序的 train/validation/test；ETTh 按 12/4/4 月，ETTm 按相应 15 分钟频率；其余三个预测数据集按 70%/10%/20% 划分。窗口可使用测试起点之前的历史输入，目标不得跨入训练目标。scaler 只拟合 train，模型选择只读 validation。完整测试集使用 drop_last=False，按所有样本元素聚合 MSE，尾批不单独等权平均。

异常检测采用 time-series-prepared-v2 协议：原训练数组前 floor(0.8N) 为训练、其余 20% 独立校准；scaler 仅拟合训练，校准可用于模型选择但不参与梯度训练。每个模型每个 seed 从校准逐点重建误差取 99% 分位数（linear 插值），严格大于阈值为异常。保持完整原 test，test 标签仅用于最终指标与 point adjustment，不参与任何配置或阈值选择。200 点窗口、步长 1、4 倍等距降采样；先平均通道平方误差，再平均覆盖同一时间点的窗口分数，窗口不跨 split，完整尾批计入。MSL=C0，SMAP=25、SWaT=51、SMD=38、PSM=25 个特征；PSM 的 NaN 只在派生数据填 0 并保留位置，无穷值报错。逐点原始与连续异常段 point-adjusted P/R/F1 分别报告，零分母为 0；保存调整前预测，不能以整批标签替代逐点标签。本协议是预登记的 benchmark 补充规则，旧外部报告不证明与本协议同条件。

## 长期预测主比较

ETTh1/ETTh2/ETTm1/ETTm2/Weather/Electricity/Traffic，各 H=96/192/336/720；比较候选模型、PatchTST、DLinear、FEDformer、TimesNet。保留全部 28 个条件。候选模型按 L=90/180/360/720 与 cutoff 搜索，使用 validation 选配置，再报告五次独立 seed 的均值和标准差。baseline 使用对应官方方法的协议，记录版本、配置、训练重复数与任何差异；不可用一个表格中的外部数字冒充本机配对结果。

## 机制与消融

ETTh2：4 个 horizon × L=90/180/360/720 × harmonic=2/3/4/5/6 × F/B+F，共 160 配置；同一次训练配置可同时支撑 E3/E4/E5，但分析必须分别隔离窗口、cutoff、监督变量。ETTh1/ETTh2 的参数计数覆盖相同四 horizon、四窗口和五 harmonic 的 80 种结构。训练 seeds 固定 [0,1,2,3,4]，保存全部重复；不与研究系统 replicate 混为一谈。

信号诊断使用 ETTh1 OT 长 480 的指定片段、周期 24、基频索引 20；保留无滤波及 cutoff=120/60/40 四种条件。采用零基半开区间 OT[1500:1980]、原尺度、保留频率索引 0..cutoff-1；不要求精确匹配外部舍入值，比较重建误差，保存波形与频谱，不从单个片段推广为全域性质。

## 效率与异常检测

效率比较固定 Electricity、L=96/H=720，覆盖候选模型、TimesNet、Pyraformer、Informer、Autoformer、FiLM、FEDformer、PatchTST、DLinear。结构计数与推理测量不要求无目的地训练每个模型；测量统一 batch=1、eval/no_grad、float32（复数层 complex64）、warmup=10、重复=100，GPU 每次同步，CPU 单线程；记录设备和均值／中位数／标准差。复数元素数与实自由度分别报告，MACs 明示复数线性层与 FFT 是否覆盖，工具未覆盖部分单列而非记零。GPU/CPU 延迟分开，未报告值保持未知。

异常检测覆盖 SMD/PSM/SWaT/SMAP/MSL；全部对照为 TimesNet、Anomaly Transformer、THOC、OmniAnomaly、Stationary Transformer、DGHL、OCSVM、IForest、LightTS、DLinear。按相同数据、通道及冻结评价协议本机执行各方法，报告 F1(%) 及 P/R、阈值与调整协议。DGHL 在 SMD/PSM 的外部参考为空，不编造参考数字；保留完整模型清单与可评估范围。

## 执行顺序与停止

冻结顺序为 MC1→MC2→MC3→MC4→E1→E2→E3→E4→E5→E6→E7，依赖关系以核心主张为准。逐 claim 推进，达到冻结标准后才进入下一项；未达标持续诊断、实质修改和重跑。仅在全部标准达到或实际可用 wall-clock/token cap 任一达到 90% 时停止实验推进，剩余用于收尾。token cap 未提供时保持 null，不将缺失 usage 当作零。

## 每个实验必须保留

实验 ID、claim/criterion 版本、数据 hash/split、代码 revision、配置与 seed、命令、开始/结束与终止原因、真实日志、中间结果、预测或误差、样本分母、原始与聚合指标、uncertainty、失败及所有 attempts。禁止事后删除不利条件。使用 recorder 留存 append-only claim_events.jsonl，claim_state.json 是非权威快照。新增偏差必须单列，不能改写冻结成功规则。

来源：P1 §4–5、Tables 1–6、Figure 3；split 细节核对 C1 data_provider/data_loader.py。S4 是未来执行规格，本轮不执行其中任何科学实验。
