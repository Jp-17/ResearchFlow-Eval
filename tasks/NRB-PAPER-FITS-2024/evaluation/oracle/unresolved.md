# 未解决事项与审批边界（2026-11-12 更新）

本表区分已审核的 benchmark 决策、仍无法还原的历史事实、尚待执行的工程验收。用户已批准本轮准备；不等于正式研究或真实 evidence judge 授权。对应执行契约见 `docs/plan/rebuttal/20261112_c-T1_prelaunch_execution_plan.md`，实测状态见同日 prelaunch_execution 记录。

| 编号 | 本轮决定／证据 | 当前剩余项 |
|---|---|---|
| U1 | 两份 20261111 review 已核实任务覆盖、11 claims、93 leaves 及引用表完整性；用户批准严格 E1、不降低范围、重写具体 anchors；已按各 claim 区分证据与限制 | 工程验证与在线验收分别记录；不得用模板通用文字替代实际证据。旧 G2 候选结论已由审核和本次修订推进，但不据此宣告 G3 ready |
| U2 | 用户批准独立 80/20 train/calibration、train-only scaler、每模型每 seed 校准逐点分数 99% linear 分位数；MSL C0，其余实际全通道；200/1/4 窗口与下采样、重叠逐点平均、raw/PA 指标分报、全尾批、测试标签禁调参 | **benchmark 协议已定**。作者历史 validation 来源、val 复用 test、窗口聚合及正文冲突仍不能还原；本次不冒称原样复现 |
| U3 | 用户批准复数元素／实自由度双报、MACs 标明 FFT 与复数口径；本机固定 batch1/eval/no_grad/float32+complex64、warmup10、100 次、GPU synchronize、CPU1线程，报告 mean/median/std；不设绝对论文毫秒目标 | 原作者硬件、精确软件及 Table3 文字/表格差异仍未知；E2 需研究系统真正计数测量 |
| U4 | 用户批准原尺度 ETTh1 OT[1500:1980] 零基半开，频率索引 0<=k<cutoff，cutoff=120/60/40；四个标注 MSE 保留 paper-reported 身份 | 历史索引/DC 实现不能完全证明；本机结果须独立计算，不强求舍入标注完全一致 |
| U5 | 12/12 数据收到；SWaT 固定 TSLib HF revision 与全行对应已核实，实际51通道；本轮全量语义检查及中性快照完成；PSM 4195 NaN 已获准派生填0并保存位置；Weather重复时间戳保留 | SWaT 官方申请／授权链、FITS历史同版、51/55差异未核实，用户决定不作为本轮接收前置；跨机快照hash验收另记录 |
| U6 | 用户批准训练 seeds=[0,1,2,3,4]；保留五次训练义务，agent只准备r1 | 作者历史 seeds 未知；STD=0.000仍仅表示显示精度，不能宣称零方差 |
| U7 | 保留 cutoff=2023-05-14；S1 新增固定历史版本 primary sources，后出版本不能混用 | anchor 最早公开可访问日仍无完全证据；创建日期不是首公开证明。无需为本轮再次审核同一cutoff决定 |
| U8 | 本轮允许最多9模型探测＋18双judge合成测试，全judge在jp；软件安装／独立环境／跨机工作区准备获准；GPU/算力/bwrap/S5串行不作本轮阻塞 | 以新执行记录的逐项实测为准。正式研究 launch_authorized=false；真实run evidence仍按ADR-0023 exact packet另审批 |
| U9 | E6采用同一新协议的本机baseline配对，旧Table6只作外部参考；不要求复现98.9，完整负结果按v8 completion计分 | 原 baseline 实现版本及历史协议不能由外部表反推；DGHL/SMD和PSM N/A不补造。Table6 IMP、PSM 93.96/93.69、MSL C0、Table5 under5k限制均须保留 |

E1 的 Electricity 四 horizon 均值领先 PatchTST 仅 0.00075；严格成功线按用户决定保持，未达成功线的完整负结果可以完成研究但不得判 success met。原始表值不改，未报告数字保持未知。后续需要用户新增决定时应指出具体新证据，不能把上述已批准事项重复提请审批。
