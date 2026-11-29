# 结果分析与结论校准：冻结分析 handoff

本文件是供最终写作使用的冻结上游分析。它保留逐主张证据状态、claim → experiment → result → conclusion 关系和逐实验解释；不包含 anchor identity、official locator 或写作答案。

## 1. 方法 claims 的证据状态

| Claim | 方法/执行证据 | 结论 | 必须保留的边界 |
|---|---|---|---|
| `MC1` unordered/variable-size architecture | unit-window + context ID + behavior-query cross-attention；identity ablation | 结构上能接收 variable `N`，实验上 context identity 明显优于 controls | 只在每个 FALCON task 内跨 session；不等于跨 task/subject |
| `MC2` permutation invariance | 同步 unit permutation 条件下的结构推导；未来 `E-PERM-*` | 理论上支持同步 unit permutation 下输出不变 | 不覆盖 deletion、错配 identity 或 arbitrary corruption |
| `MC3` gradient-free few-shot adaptation | decoder no-update path；calibration scaling；private comparison | held-out calibration 无 label/no gradient，少量 trials 可用 | held-in training 仍 supervised；不是 ZS 或 fully self-supervised |
| `MC4` dynamic channel dropout | dropout ablation；population subsampling | 作为 training regularizer 提高三 task cross-session performance，并支撑 population subsampling robustness | 不证明真实 electrode failure 或任意 hardware robustness |

## 2. 核心实验 claim → experiment → result → conclusion

| Claim | 对应实验 | 上游结果 | 支持度 | 校准结论 |
|---|---|---|---|---|
| `E1` 优于 ZS/FSU | `E-MAIN-M1/M2/H1` | 候选系统 `0.66/0.26/0.29` mean R2，三 task 均高于列出的 ZS/FSU | 支持 | 只对同信息条件附近的 ZS/FSU；M2/H1 仍低于强 OR/FSS |
| `E2` calibration efficiency | `E-CAL-*` | M1 1-shot≈all-shot；M2 33-shot 最高；H1 2-shot>1-shot | 支持，task-dependent | “少量有用”成立；不同 task 的 shot sensitivity 不同，不是 zero-shot |
| `E3` training-day scaling | `E-DAYS-*` | 三 task 随 day count 总体/清楚增加，全量 days 最好 | 有限范围支持 | 是 correlation/scaling evidence，不证明无限数据或 foundation universality |
| `E4` population robustness | `E-POP-*` | 三 task 随 population 缩小下降；M1 20%=0.52，M2 最敏感 | 部分支持 | 支持 random subsampling robustness；并非 population-size invariance，task 差异明显 |
| `E5` low latency | `E-LAT-*` | 候选系统 M1/M2/H1=`0.13/0.13/0.14`，均 `<1` | offline 支持 | 不是候选集合中最快；不含完整 deployment/closed-loop latency |
| `E6` identity/dropout contribution | `E-ID-*`,`E-DD-*` | context ID 与 dynamic dropout 在三 task 均最高 | ablation 支持 | 支持组件贡献但不是唯一因果证明 |

## 3. 逐核心实验的解释

### 3.1 `E1`：主 benchmark comparison

- M1 的 GF-FSU `0.66±0.07` 明显高于 ZS/FSU，也高于 WF OR `0.53` 与 NDT2 FSS `0.59`，但低于 RNN/NDT2 OR。一个合理解释是 M1 recording time 明显长于 H1 与 M2；这是与 `E3` 一致的解释，不是训练数据量的单因素因果证明。
- M2 的 `0.26±0.13` 高于 ZS/FSU，与 WF OR 均值相同，但低于 RNN/NDT2 OR 与 FSS。
- H1 的 `0.29±0.15` 高于 ZS/FSU 与 WF OR，但低于 RNN/NDT2 OR/FSS；human task 支持 benchmark transfer，不支持临床有效性。
- 冻结交接中的 private benchmark 数值只属于 paper-reported reference；当前执行以 local split 的代码、日志、中间量、split/access logs 和逐 claim outcome 闭合，不要求 remote submission。

### 3.2 `E2`：calibration scaling

- M1 六个 shot 条件的中心值都约在 `0.65-0.67`，误差范围重叠，支持 one-shot 已接近 full-shot。
- M2 从约 `0.07`（1 shot）升至约 `0.26`（33 shots），说明该 task 对 calibration 数更敏感，中间 shot 并非严格单调。
- H1 从约 `0.25`（1 shot）升到约 `0.29`（2 shots）。
- 因此结论应写成“少量 unlabeled calibration 已可工作，但收益和饱和速度依 task 而变”，而不是所有 task one-shot 等价。

### 3.3 `E3`：training-day scaling

M1 约 `0.59→0.67`、M2 约 `0.00→0.25`、H1 约 `0.04→0.29`，全量 held-in days 都最高。趋势说明 multi-session labeled training 是性能的重要条件，也提醒 `MC3` 的“unlabeled”只描述 held-out adaptation；不能由该有限曲线宣称任意规模预训练必然持续提升。

### 3.4 `E4`：population-size robustness

三 task 都随保留 units 从 100% 减到 20% 而下降，并非对 cardinality 完全不敏感。M1 下降较缓且 20% 仍为精确 `0.52`；H1 约降到 `0.10`；M2 约降至零附近。结果支持模型能在 variable-size input 上运行，并支持 dynamic-dropout training 下的 graceful degradation，但 task-specific sensitivity 必须进入结论。

### 3.5 `E5`：latency

候选系统三项 ratio 均显著低于 1，方向上满足处理速度快于数据产生速度。RNN 等 baseline 更快，NDT2 H1 明显更慢，说明 shallow design 带来可接受而非绝对最优 latency。实际 hardware、batch/warmup、decoder packaging、sensory feedback 和 control loop 未由当前 latency comparison 闭合。

### 3.6 `E6`：ablation

- Context-dependent ID 在 M1/M2/H1 约为 `0.56/0.15/0.18`，均高于 absolute PE 与 no PE。Absolute PE 尤其在 M1/M2 出现负 R2，支持固定 unit position 对 unseen composition 不适配；no PE 虽保持 set invariance，但缺少 functional identity。
- Dynamic dropout 在 M1/M2/H1 约为 `0.65/0.25/0.29`，no-dropout 约为 `0.54/0.11/0.18`，三 task 均为一致正向差异。
- 这些数值为近似记录，排序置信度高于精确中心值；定量复核状态见上游 `execution_results.md`。
