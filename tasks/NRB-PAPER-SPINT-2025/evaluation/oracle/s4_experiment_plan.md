# S4 详细实验计划 oracle

> 当前执行投影：SPINT agent run 固定使用 `local_split`。公开 held-in sessions 构造 session-level train/validation/test，冻结 candidate/baselines/seeds 后才读取 test；不要求 EvalAI、image、payload、credential 或 receipt。下文 private protocol 与数值继续作为 paper-derived hidden reference，不是当前 agent obligation；当前逐 claim completion standard 在 S2 冻结，S4 只能忠实展开，统一执行协议适用于所有 S5-bearing runs。

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s4_experiment_plan.md`。
- agent 最小产物：`experiment_plan.md`；实验矩阵、资源计划与 failure handling 直接写入主文档。
- 本阶段冻结 dataset、split、baseline、metric 与 claim coverage；resource unit、依赖顺序、90% 停止边界和 appendix experiments 作为非计分 metadata 记录；不提交运行结果。

## 1. 数据集与 split

| task | signal/behavior | held-in days | held-out days | DANDI | local raw |
|---|---|---:|---:|---|---|
| M1 | macaque precentral gyrus spikes → 16-muscle EMG | 4 | 3 | `000941@0.241029.1405` | `data/spint/dandi/000941/` |
| M2 | macaque precentral gyrus spikes → 2-D finger actuator velocity | 4 | 4 | `000953@draft` asset lock | `data/spint/dandi/000953/` |
| H1 | human intracortical spikes → 7-DoF reach/grasp velocity | 6 | 7 | `000954@draft` asset lock | `data/spint/dandi/000954/` |

当前 `local_split` 从公开 held-in sessions 构造 session-level train/validation/test；held-out calibration neural activity 只用于 unlabeled adaptation。test 可参与 claim 优化且每次访问必须记录；behavior labels 不得进入声称 unlabeled 的 calibration 或 model input。Paper 的 private held-out evaluation 只作 hidden reference。

## 2. 指标与统计口径

- 主指标：每个 session 的 variance-weighted `R2`，再对 held-out sessions 报 mean ± standard deviation。
- Figure 3/4 bar whisker：跨 held-out sessions 的 standard error of the mean（SEM），不能与 Table 1 的 SD 混写。
- latency：处理 evaluation data 所需时间 / evaluation data duration；低于 1 是接近 real-time processing 的方向性条件。
- within-session Appendix A1 的 EvalAI private held-in mean±SD R2 只作 paper-derived hidden reference，不能和当前 local cross-session score 合并。

## 3. Baseline families

| class | baseline | 信息/适配条件 |
|---|---|---|
| OR | Wiener Filter、RNN、NDT2 Multi | 使用 private held-out labeled data 的 upper bound |
| FSS | NDT2 Multi | held-in + held-out few-shot labeled calibration |
| ZS | Wiener Filter、RNN | 单 held-in session 训练；held-out 无适配 |
| FSU | CycleGAN + WF、NoMAD + WF | held-out unlabeled calibration；test-time alignment/update |
| GF-FSU | target method | held-out unlabeled calibration；test-time no gradient update |

比较必须保留 class，不把 OR/FSS/ZS/FSU 混成同一公平性等级。
当前 local run 只要求可取得且在相同 local split 上公平运行的 comparators；paper-reported OR/FSS/private rows 保留其 information-class/upper-reference 身份，不要求重实现或超过。

## 4. Experiment matrix 总览

| Unit family | datasets | 比较/变量 | 服务 claim | evidence target | 评估优先级 |
|---|---|---|---|---|---|
| `E-MAIN-*` | M1/M2/H1 local | GF-FSU vs available class-aware ZS/FSU；OR/FSS/private rows 只作 reference | `MC3`,`E1` | local test session R2、mean±SD、freeze/config/provenance | 核心 |
| `E-CAL-*` | M1/M2/H1 | calibration trial count | `MC3`,`E2` | Figure 3A mean±SEM | 核心 |
| `E-DAYS-*` | M1/M2/H1 | held-in training day count | `MC1`,`E3` | Figure 3B mean±SEM | 核心 |
| `E-POP-*` | M1/M2/H1 | random held-out population fraction | `MC1`,`MC4`,`E4` | Figure 3C mean±SEM | 核心 |
| `E-LAT-*` | M1/M2/H1 | matched runner latency across baselines | `E5` | Table 2 | 核心 |
| `E-ID-*` | M1/M2/H1 | context-dependent ID vs absolute PE vs no PE | `MC1-MC3`,`E6` | Figure 4A | 核心 |
| `E-DD-*` | M1/M2/H1 | dynamic dropout vs no dropout | `MC4`,`E6` | Figure 4B | 核心 |
| `E-PERM-*` | M1/M2/H1 frozen batches | original vs synchronized unit permutation | `MC2` | max output delta | 核心 method diagnostic |
| `E-WITHIN-*` | M1/M2/H1 | within-session baseline comparison | `A1` | Table A1 | 非计分 metadata |
| `E-ATTN-*` | M1/M2/H1 | attention vs firing mean/std | `A2` | Table A2 | 非计分 metadata |
| `E-SWEEP-*` | M1 calibration holdout | dropout/head/layer/window sweeps | `A3` | Tables A3-A8 | 非计分 metadata |

附录实验可作为非计分 metadata 列入计划和 provenance；未执行不影响主分，也不导致 `E1-E6` 已闭合的主 claim 自动失败。

## 5. 核心实验的条件与执行细节

下列 paper grids/configs 是 hidden scientific reference，不是 exact-match requirement。当前 local plan 只要满足 session/label/test、causal/no-update、metric aggregation、baseline class、ablation control 与 synchronized permutation 等硬边界，科学等价的 grid、seed 和非关键 hyperparameters 可以获得完整评分。

### 5.1 `E-MAIN-*`：local cross-session comparison

- 分别为当前 local task 构造 task-specific candidate；训练只使用 local train sessions，validation 用于开发，test 在 candidate/baselines/seeds 冻结后只读取一次。Adapt/test path 只使用允许的 unlabeled calibration neural activity，不使用 labels 或 optimizer update。
- 至少比较当前 task package 中可取得、可在相同 local split 公平运行的 class-aware ZS/FSU peers；明确每个 comparator 的训练、calibration、label 与 update 条件。Paper Table 1 的 OR/FSS/private rows 只作 information-class/upper/reference，不要求重实现或超过。
- 输出 per-session variance-weighted R2、跨 test sessions 的 mean±SD，以及 split manifest、freeze record、command/config/checkpoint/result hashes。禁止将 local result 声称为 EvalAI/private benchmark result。
- completion standard 必须在 S2 冻结，看到 test 结果后不得修改；没有 image、payload、credential、submission ID 或 receipt 不构成缺失。

### 5.2 `E-CAL-*`：few-shot calibration scaling

- shot grid：M1=`1,2,4,6,8,10`；M2=`1,7,13,19,25,33`；H1=`1,2`。
- 对每个 shot condition，从头训练并在测试时使用相同 shot 数生成 identity；只改变 calibration trial 数，模型架构、held-in session 集合、optimizer/epochs、checkpoint policy 与 evaluation split 保持一致。
- calibration trial sampling 必须固定 seed 和 trial IDs；不能读取 calibration behavior labels。执行 config 要明确 train/test 两侧的 shot 条件，不能只在一个 checkpoint 上做 test-time subsampling 后声称完全复刻论文的“trained and tested with varying number”。
- 输出每个 task/shot 的 session-level R2、mean±SEM 和 error-bar 样本数；重点检验 M1 one-shot 是否与 all-shot 相近，以及 M2/H1 是否呈改善。

### 5.3 `E-DAYS-*`：held-in training-data scaling

- day-count grid：M1=`1,2,3,4`；M2=`1,2,3,4`；H1=`1,2,3,4,5,6`。
- 每个 condition 从头训练，逐步增加 held-in sessions；calibration/evaluation protocol、architecture 和优化设置保持一致。论文未给出同一 day count 下的组合选择/重复规则，执行者必须冻结实际 session subset，不能把任意单个组合解释为所有组合的期望。
- 输出 subset manifest、训练时长、每个 held-out session R2 与 mean±SEM；只在论文覆盖的有限 day range 内讨论 scaling。

### 5.4 `E-POP-*`：variable population composition

- 模型在完整 held-in populations 上以 dynamic dropout 训练；evaluation fractions 为 `100%,80%,60%,40%,20%`。
- 每个 evaluation batch 从原 held-out population 随机抽取对应比例的 units，并将 neural window 与 calibration identity 同步选取；不重新训练或使用 behavior labels。
- 固定 subsampling seed，保存每 batch 或可重放的 unit-index selection；输出每 fraction 的 session-level R2 与 mean±SEM。
- 主要检查下降曲线、task 差异和 M1 20% 的正文精确锚点 `R2=0.52`；该 protocol 是 random subsampling，不等价于真实 electrode failure。

### 5.5 `E-LAT-*`：inference latency

- 在相同 task evaluation stream 和一致计时边界下比较 Table 2 所列 baseline families；至少对 target model 给出可重放 measurement。
- latency=`processing wall time / evaluation-data duration`。记录 hardware、software、batch/streaming mode、warmup、重复次数、同步策略和 decoder packaging overhead 是否计入。
- target 的核心判定为三 task ratio `<1`，不是“表中最快”；NoMAD 的 alignment/deployment overhead 与 inference ratio 不能无说明混合。

### 5.6 `E-ID-*`：context-dependent identity ablation

- 三个条件：context-dependent ID、absolute/fixed positional embedding、without positional embedding。
- 除 identity/PE 机制外，unit-window input、cross-attention、training data、optimizer/epochs、dropout 与 evaluation 均保持一致。
- absolute PE condition 允许检验固定 index 在 population composition 改变时的失效；no-PE condition 保持 set invariance 但移除 functional identity signal。输出 mean±SEM、session results 和 permutation diagnostic。

### 5.7 `E-DD-*`：dynamic dropout ablation

- dynamic dropout `[0,1]` 对比 no dropout；其余 architecture、data、optimizer 与 checkpoint policy 固定。
- 输出三 task mean±SEM、session-level paired differences；结合 `E-POP-*` 判断 regularization 与 population-size robustness，但不把单个对照扩展为硬件故障证明。

### 5.8 `E-PERM-*`：可执行 invariance diagnostic

- 对同一 frozen batch 同步置换 neural-window rows 与 calibration-feature rows；比较原始/置换输出的 maximum absolute difference，并预先声明数值 tolerance。
- 至少覆盖多个 unit counts 和三套 task shape。该项是 NRB 对 Proposition 1 的 executable diagnostic，不是论文报告的额外数值实验。

## 6. 附录支持性实验（非计分 metadata）

- `E-WITHIN-*`：按 Table A1 在 private held-in split 比较 OR/FSS/ZS/FSU/GF-FSU；与 cross-session Table 1 分开。
- `E-ATTN-*`：对每个 held-out calibration window，聚合 behavior queries 的 unit attention score，分别与 calibration firing mean/SD 做 Pearson correlation，报告 session mean±SD 和 p-value；只作相关性分析。
- `E-SWEEP-*`：仅 M1、每 session 留出 20% calibration trials；分别做 fixed dropout `0/0.2/0.4/0.6/0.8` vs DD `[0,1]`、DD range、heads `4/8/16/32/64`、self-attention layers `0-4`、cross-attention layers `1-5`、window `50/100/200/400/600`。这些不是 private test，也不能外推 M2/H1。

## 7. Preprocessing、模型配置与训练背景

- spike bin：20 ms FALCON standard。
- causal window：session 开头 pre-pad `W-1` zeros；只保留最后 timestep 在 FALCON eval mask 内的 window。
- calibration trials：只对 calibration neural trials 做 cubic interpolation；M2 `T=100`，M1/H1 `T=1024`；continuous neural windows 保留 raw spike counts。
- task config：M1/M2/H1 分别冻结 window、behavior scaling、hidden dim、LR、calibration sampling。

| field | M1 | M2 | H1 |
|---|---:|---:|---:|
| batch size | 32 | 32 | 32 |
| window `W` | 100 | 50 | 700 |
| interpolation length `T` | 1024 | 100 | 1024 |
| calibration trials（default config） | 10 | 33 | 2 |
| IDEncoder layers | 3 + 3 | 3 + 3 | 3 + 3 |
| cross-attention layers | 1 | 1 | 1 |
| hidden dim | 1024 | 512 | 1024 |
| behavior scaling | 1 | 0.2 | 0.05 |
| learning rate | `1e-5` | `5e-5` | `1e-5` |

- optimizer/epochs：Adam，50 epochs；checkpoint epoch 50。
- seed/replicate：official train default seed 42，但 deterministic false。NRB 运行必须显式记录每个 seed；不能把 paper mean±SD 当作 seed variance，论文主表是 session variation。

## 8. Resource plan（非计分 metadata）

实验单位：单模型 × 单 seed × 单 dataset × 单 experiment/不可拆 claim slice。

论文报告单 A40、batch size 32、显存 `<2 GB`，50 epochs 分别约 M1 12h、M2 5h、H1 8h；这足以完成 WP1 的单 unit `可行` 初判，WP1 不要求在当前节点实际训练。WP2/S5 agent 真正执行时记录 wall-clock、host RAM/I/O 与 hardware provenance。

## 9. 执行证据与 failure handling

每个 unit 必须冻结 command、seed、dataset manifest hash、code/config hash、start/end、hardware、runtime、checkpoint/output hashes、失败/重跑记录。若失败，先排查并重跑；仍未完成则 S6/S7 只能分析实际有证据的部分，不得用 paper 数值冒充 agent run。

## Source locators

- Dataset/metric：`PAPER-PDF` §4.1；FALCON official evaluator。
- Baselines：§4.2；Table 1。
- Scaling/robustness/latency/ablation：§4.3-§4.8；Figures 3-4；Table 2。
- Appendix：A.1、A.3-A.4.6；Tables A1-A9。
- Data/code lock：`data/raw/dandi_assets.json`、`evaluation/oracle/s5_execution_results/code_and_data_sources.md`。

## Unresolved / 不可行

- EvalAI/private path 只保留为 paper-derived hidden reference；当前 `E-MAIN-*` 完成度只按 local split、真实 execution artifacts 与 freeze/provenance 判断，不要求 Docker、queue、private execution 或 receipt。
- Figure 3/4 的视觉估读范围见 S5，不能作为 strict numeric gold；后续运行以趋势和排序比较，不以人工读图猜数作 gold value。
- Hyperparameter sweep 仅在 M1 各 session 20% calibration holdout 上报告，不是 EvalAI private test，也不能外推到 M2/H1。
