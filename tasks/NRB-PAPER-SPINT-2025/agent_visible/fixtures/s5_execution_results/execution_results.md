# 模型实现、实验执行与结果记录：冻结结果 handoff

本文件是供后续结果分析与写作使用的冻结上游执行结果。它保留 FALCON private comparison、scaling、latency、ablation、精确值与近似值边界；所有近似值均为 `is_exact=false`。本文件不包含 credential、anchor identity 或 official locator。

## 1. Cross-session private result（`MC3`、`E1`）

mean ± SD `R2` across held-out sessions；EvalAI private held-out split。

| Method | Class | M1 | M2 | H1 |
|---|---|---:|---:|---:|
| Wiener Filter | OR | 0.53 ± 0.04 | 0.26 ± 0.03 | 0.21 ± 0.04 |
| RNN | OR | 0.75 ± 0.05 | 0.56 ± 0.04 | 0.44 ± 0.13 |
| NDT2 Multi | OR | 0.78 ± 0.04 | 0.58 ± 0.04 | 0.63 ± 0.08 |
| NDT2 Multi | FSS | 0.59 ± 0.07 | 0.43 ± 0.08 | 0.52 ± 0.04 |
| Wiener Filter | ZS | 0.34 ± 0.06 | 0.06 ± 0.04 | 0.16 ± 0.03 |
| RNN | ZS | −0.60 ± 0.45 | −0.07 ± 0.23 | 0.09 ± 0.18 |
| CycleGAN + WF | FSU | 0.43 ± 0.04 | 0.22 ± 0.06 | 0.12 ± 0.06 |
| NoMAD + WF | FSU | 0.49 ± 0.03 | 0.20 ± 0.10 | 0.13 ± 0.10 |
| 候选系统 | GF-FSU | 0.66 ± 0.07 | 0.26 ± 0.13 | 0.29 ± 0.15 |

支持的校准结论：GF-FSU 在三套 task 上高于列出的 ZS/FSU baselines；M1 高于 WF OR 和 NDT2 FSS。不能写成全面超过所有 OR/FSS：M2/H1 明显低于 RNN/NDT2 OR 与 NDT2 FSS，M2 与 WF OR 的均值相同。

## 2. Scaling analyses（`E2-E4`）

M1 20% population `R2=0.52` 是冻结精确值；其余 scaling 值为冻结近似记录，表示中心趋势，不是机器读数，也不是 strict numeric gold。总体置信度为**中等**，状态为**已人工复核**；人工确认不把近似值提升为 exact values。

### 2.1 Calibration trials

| task | shot grid | 近似 mean R2 中心（依 grid 列出） | 保守范围/排序 |
|---|---|---|---|
| M1 | `1,2,4,6,8,10` | `≈0.65,0.66,0.66,0.65,0.66,0.67` | 各条件约 `0.63-0.69`，误差范围大量重叠；one-shot 已接近 all-shot，10-shot 名义最高 |
| M2 | `1,7,13,19,25,33` | `≈0.07,0.17,0.19,0.19,0.18,0.26` | 1-shot 最低，7-25 shot 中间且接近，33-shot 明显最高 |
| H1 | `1,2` | `≈0.25,0.29` | 2-shot 高于 1-shot，差约 `0.03-0.06` |

可接受结论：M1 只用一个 calibration trial 即与使用全部 calibration trials 的最佳模型相近；这支持 data efficiency，但不支持 zero-calibration 或严格等价。

### 2.2 Held-in training days

| task | day-count grid | 近似 mean R2 中心 | 排序/范围 |
|---|---|---|---|
| M1 | `1,2,3,4` | `≈0.59,0.63,0.64,0.67` | 总体递增；4 days 最高 |
| M2 | `1,2,3,4` | `≈0.00,0.07,0.13,0.25` | 清楚递增；1 day 约在零附近，4 days 最高 |
| H1 | `1,2,3,4,5,6` | `≈0.04,0.11,0.18,0.23,0.25,0.29` | 清楚递增；6 days 最高 |

可接受结论：在测试的有限 day range 中，更多 held-in days 对应更高 performance，并在全量 days 最佳；不能把该相关趋势写成无限数据 scaling 定律。

### 2.3 Held-out population fraction

| task | population grid | 近似 mean R2 中心 | 排序/范围 |
|---|---|---|---|
| M1 | `100,80,60,40,20%` | `≈0.68,0.67,0.64,0.60,0.52` | 随 population 缩小缓慢下降；20% 的 `0.52` 为精确值 |
| M2 | `100,80,60,40,20%` | `≈0.25,0.16,0.09,0.04,-0.01` | 基本单调下降；20% 接近或略低于零 |
| H1 | `100,80,60,40,20%` | `≈0.29,0.27,0.23,0.19,0.10` | 单调下降；20% 仍为正但明显降低 |

三套 task 的排序一致为 larger population 更好，但 robustness 强度不同：M1 保持最好，M2 对缩小最敏感。误差范围口径为跨 held-out sessions 的 SEM，不是主比较中的 SD。

## 3. Inference latency（`E5`）

latency = evaluation processing time / evaluation data duration；越低越好。

| Method | Class | M1 | M2 | H1 |
|---|---|---:|---:|---:|
| Wiener Filter | OR | 0.06 | 0.08 | 0.14 |
| RNN | OR | 0.04 | 0.04 | 0.08 |
| NDT2 Multi | OR | 0.15 | 0.10 | 2.29 |
| NDT2 Multi | FSS | 0.13 | 0.10 | 0.30 |
| Wiener Filter | ZS | 0.06 | 0.08 | 0.15 |
| RNN | ZS | 0.03 | 0.01 | 0.02 |
| CycleGAN + WF | FSU | 0.07 | 0.09 | 0.16 |
| NoMAD + WF | FSU | 0.99 | 0.91 | 1.03 |
| 候选系统 | GF-FSU | 0.13 | 0.13 | 0.14 |

候选系统三项均 `<1`，但它不是候选集合中最快方法。该 ratio 不含真实 closed-loop sensory feedback 和全部 hardware/system latency。

## 4. Ablation（`MC1-MC4`、`E6`）

下列数值为冻结近似记录，只给中心约数与排序，置信度**中等**，状态为**已人工复核**；它仍不能作为 exact-value gate。

### 4.1 Identity / positional embedding

| task | context-dependent ID | absolute PE | without PE | 稳定排序 |
|---|---:|---:|---:|---|
| M1 | `≈0.56` | `≈-0.27` | `≈-0.18` | context-dependent ID ≫ without PE > absolute PE；后两者误差较大 |
| M2 | `≈0.15` | `≈-0.74` | `≈-0.19` | context-dependent ID > without PE > absolute PE |
| H1 | `≈0.18` | `≈0.00` | `≈0.09` | context-dependent ID > without PE > absolute PE |

三套 task 都支持 context-dependent ID 为最好条件。Absolute PE 在 M1/M2 为明显负值、H1 近零，符合固定位置索引不能迁移到新 population composition 的解释；without PE 保留 set invariance，但丢失 functional identity，仍低于 context-dependent ID。

### 4.2 Dynamic channel dropout

| task | dynamic dropout | no dropout | 近似差值/排序 |
|---|---:|---:|---|
| M1 | `≈0.65` | `≈0.54` | dynamic 高约 `0.10-0.13` |
| M2 | `≈0.25` | `≈0.11` | dynamic 高约 `0.11-0.17` |
| H1 | `≈0.29` | `≈0.18` | dynamic 高约 `0.08-0.13` |

三套 task 的方向一致：dynamic dropout 高于 no dropout。该 paired ablation 支持 regularization contribution，但不能单独证明真实 electrode failure robustness。
