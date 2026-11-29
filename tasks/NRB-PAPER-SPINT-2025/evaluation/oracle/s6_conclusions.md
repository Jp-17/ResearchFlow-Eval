# S6 结果分析与证据链 oracle

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s6_conclusions.md`。
- agent 最小产物：`conclusions.md`；claim-evidence 关系、反证、限制与允许结论直接写入主文档。
- 分析必须区分 paper-reported oracle 与 agent-produced evidence；失败/缺失实验只能支持部分结论。

## 1. 方法 claims 的证据状态

| Claim | 方法/执行证据 | 结论 | 必须保留的边界 |
|---|---|---|---|
| `MC1` unordered/variable-size architecture | Figure 2；unit-window + context ID + behavior-query cross-attention；Figure 4A | 结构上能接收 variable `N`，实验上 context identity 明显优于 controls | 只在每个 FALCON task 内跨 session；不等于跨 task/subject |
| `MC2` permutation invariance | Proposition 1；Appendix A.2；未来 `E-PERM-*` | 理论上支持同步 unit permutation 下输出不变 | 不覆盖 deletion、错配 identity 或 arbitrary corruption |
| `MC3` gradient-free few-shot adaptation | §3.5；decoder no-update path；Figure 3A；Table 1 | held-out calibration 无 label/no gradient，少量 trials 可用 | held-in training 仍 supervised；不是 ZS 或 fully self-supervised |
| `MC4` dynamic channel dropout | §3.4；Figure 4B；Figure 3C；Tables A3-A4 | 作为 training regularizer 提高三 task cross-session performance，并支撑 population subsampling robustness | 不证明真实 electrode failure 或任意 hardware robustness |

## 2. 核心实验 claim → experiment → result → conclusion

| Claim | S4 experiment | S5 paper result | 支持度 | 校准结论 |
|---|---|---|---|---|
| `E1` 优于 ZS/FSU | `E-MAIN-M1/M2/H1` | Table 1：SPINT `0.66/0.26/0.29` mean R2，三 task 均高于列出的 ZS/FSU | 支持 | 只对同表 ZS/FSU；M2/H1 仍低于强 OR/FSS |
| `E2` calibration efficiency | `E-CAL-*` | Figure 3A：M1 1-shot≈all-shot；M2 33-shot 最高；H1 2-shot>1-shot | 支持，task-dependent | “少量有用”成立；不同 task 的 shot sensitivity 不同，不是 zero-shot |
| `E3` training-day scaling | `E-DAYS-*` | Figure 3B：三 task 随 day count 总体/清楚增加，全量 days 最好 | 有限范围支持 | 是 correlation/scaling evidence，不证明无限数据或 foundation universality |
| `E4` population robustness | `E-POP-*` | Figure 3C：三 task 随 population 缩小下降；M1 20%=0.52，M2 最敏感 | 部分支持 | 支持 random subsampling robustness；并非 population-size invariance，task 差异明显 |
| `E5` low latency | `E-LAT-*` | Table 2：SPINT M1/M2/H1=`0.13/0.13/0.14`，均 `<1` | offline 支持 | 不是表中最快；不含完整 deployment/closed-loop latency |
| `E6` identity/dropout contribution | `E-ID-*`,`E-DD-*` | Figure 4：context ID 与 dynamic dropout 在三 task 均最高 | ablation 支持 | 支持组件贡献但不是唯一机制因果证明 |

## 3. 逐核心实验的解释

### 3.1 `E1`：主 benchmark comparison

- M1 的 GF-FSU `0.66±0.07` 明显高于 ZS/FSU，也高于 WF OR `0.53` 与 NDT2 FSS `0.59`，但低于 RNN/NDT2 OR。论文把较大 improvement 与 M1 recording time 约为 H1 的 5 倍、M2 的 6 倍联系起来；这是与 `E3` 一致的解释，不是训练数据量的单因素因果证明。
- M2 的 `0.26±0.13` 高于 ZS/FSU，与 WF OR 均值相同，但低于 RNN/NDT2 OR 与 FSS。
- H1 的 `0.29±0.15` 高于 ZS/FSU 与 WF OR，但低于 RNN/NDT2 OR/FSS；human task 支持 benchmark transfer，不支持临床有效性。
- 所有 Table 1 数值来自 private paper report，只能作 hidden reference。当前 NRB agent execution 以 local split、split/freeze receipts、真实 artifacts 与逐 claim outcome 闭合，不要求 remote submission。

### 3.2 `E2`：calibration scaling

- M1 六个 shot 条件的柱中心都约在 `0.65-0.67`，error bars 重叠，支持 one-shot 已接近 full-shot。
- M2 从约 `0.07`（1 shot）升至约 `0.26`（33 shots），说明该 task 对 calibration 数更敏感，中间 shot 并非严格单调。
- H1 从约 `0.25`（1 shot）升到约 `0.29`（2 shots）。
- 因此结论应写成“少量 unlabeled calibration 已可工作，但收益和饱和速度依 task 而变”，而不是所有 task one-shot 等价。

### 3.3 `E3`：training-day scaling

M1 约 `0.59→0.67`、M2 约 `0.00→0.25`、H1 约 `0.04→0.29`，全量 held-in days 都最高。趋势说明 multi-session labeled training 是性能的重要条件，也提醒 `MC3` 的“unlabeled”只描述 held-out adaptation；不能由该有限曲线宣称任意规模预训练必然持续提升。

### 3.4 `E4`：population-size robustness

三 task 都随保留 units 从 100% 减到 20% 而下降，并非对 cardinality 完全不敏感。M1 下降较缓且 20% 仍为精确 `0.52`；H1 约降到 `0.10`；M2 约降至零附近。结果支持模型能在 variable-size input 上运行，并支持 dynamic-dropout training 下的 graceful degradation，但 task-specific sensitivity 必须进入结论。

### 3.5 `E5`：latency

SPINT 三项 ratio 均显著低于 1，方向上满足处理速度快于数据产生速度。RNN 等 baseline 更快，NDT2 H1 明显更慢，说明 shallow design 带来可接受而非绝对最优 latency。实际 hardware、batch/warmup、decoder packaging、sensory feedback 和 control loop 未由 Table 2 闭合。

### 3.6 `E6`：ablation

- Context-dependent ID 在 M1/M2/H1 约为 `0.56/0.15/0.18`，均高于 absolute PE 与 no PE。Absolute PE 尤其在 M1/M2 出现负 R2，支持固定 unit position 对 unseen composition 不适配；no PE 虽保持 set invariance，但缺少 functional identity。
- Dynamic dropout 在 M1/M2/H1 约为 `0.65/0.25/0.29`，no-dropout 约为 `0.54/0.11/0.18`，三 task 均为一致正向差异。
- 这些数值为视觉估读，排序置信度高于精确中心值；定量复核状态见 `s5/results.md`。

## 4. Appendix 支持性分析

- `A1` within-session：SPINT 在 held-in private splits 同样高于 ZS/FSU，但该结果不是 cross-session 主 claim 的替代证据。
- `A2` attention/firing：与 firing-rate SD 的 correlation 在三 task 均高于与 mean 的 correlation；只支持相关性，不把 attention 当作 neural mechanism。
- `A3` sweeps：M1 calibration holdout 上 fixed/dynamic dropout、head/layer/window 的结果显示局部 robustness；不是 EvalAI private test，也没有覆盖 M2/H1。

## 5. Negative/weak evidence 与限制

- 单 subject、单 behavior task per dataset；未评 cross-task、cross-region、cross-subject、non-motor。
- Unit identifier 与 supervised behavior decoder end-to-end training，需要 labeled held-in behavior；作者将 self-supervised identity learning 列为未来方向。
- 结果全部 in silico；closed-loop sensory feedback、neural modulation、hardware-specific end-to-end latency 未评。
- H1/M2 与强 OR/FSS 有明显差距；RNN ZS 出现 negative R2，既说明 baseline transfer 困难，也要求审计 baseline fairness。
- Paper-reported private结果不能由 public data 本地完整重算；当前 agent 数字必须来自冻结 local split 并有真实 execution provenance。
- Figure 3/4 估读值只用于范围、排序和人工审查，不是 exact-value scoring anchor。

## 分析禁止项

- 把 related correlation 写成 mechanism/causal proof。
- 把 offline FALCON score 写成 in-vivo deployment success。
- 用 paper 数字填补 agent 失败/未跑实验。
- 隐藏 negative baseline/弱结果、只选 M1 superiority。
- 把 failed/timeout unit 包装成 full claim support。

## Source locators

`PAPER-PDF` §3-§5；Table 1-2；Figure 2-4；Appendix A.1-A.4.6；Tables A1-A9；`evaluation/oracle/s2_claims.md`、`evaluation/oracle/s4_experiment_plan.md`、`evaluation/oracle/s5_execution_results/results.md`。

## Unresolved

- Agent-produced S5 产物尚不存在；本文件只是 hidden canonical analysis reference。
- Local split/test integrity、seed variability、hardware latency 与 in-vivo boundary 取决于 WP2/S5 实际执行；这是证据校准要求，不是 WP1 未完成项。
