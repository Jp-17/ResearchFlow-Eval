# S5 paper-reported results oracle

本文件只记录 paper-reported evidence，不表示 NRB 已重新运行训练或 EvalAI submission。agent 的 S5 数字必须由其代码、配置、日志、中间结果和 provenance 支持。

## 1. Cross-session private result：Table 1（`MC3`、`E1`）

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
| SPINT | GF-FSU | 0.66 ± 0.07 | 0.26 ± 0.13 | 0.29 ± 0.15 |

支持的校准结论：GF-FSU 在三套 task 上高于列出的 ZS/FSU baselines；M1 高于 WF OR 和 NDT2 FSS。不能写成全面超过所有 OR/FSS：M2/H1 明显低于 RNN/NDT2 OR 与 NDT2 FSS，M2 与 WF OR 的均值相同。

来源：`PAPER-PDF` Table 1；§4.1-§4.3。

## 2. Scaling analyses：Figure 3（`E2-E4`）

Figure 3 只把 M1 20% population `R2=0.52` 写成正文精确值；其余内容分为 paper text conclusion 与 2026-08-13 的多模态视觉估读。视觉估读基于 `PAPER-PDF` SHA-256 `328514d9...` 第 8 页，记录的是柱中心的近似值，不是 whisker 区间、不是机器读数，也不是 strict numeric gold。总体置信度为**中等**。用户已于 2026-08-13 完成人工审阅，确认估读数值、范围与排序无需修订；状态为**已人工复核**。该确认不把估读值提升为 exact paper values。

### 2.1 Figure 3A：calibration trials

| task | shot grid | 视觉估读 mean R2 中心（按 grid 顺序） | 保守读图范围/排序 |
|---|---|---|---|
| M1 | `1,2,4,6,8,10` | `≈0.65,0.66,0.66,0.65,0.66,0.67` | 各柱约 `0.63-0.69`，误差棒大量重叠；one-shot 已接近 all-shot，10-shot 名义最高 |
| M2 | `1,7,13,19,25,33` | `≈0.07,0.17,0.19,0.19,0.18,0.26` | 1-shot 最低，7-25 shot 中间且接近，33-shot 明显最高 |
| H1 | `1,2` | `≈0.25,0.29` | 2-shot 高于 1-shot，差约 `0.03-0.06` |

Paper text 明确解释：M1 只用一个 calibration trial 即与使用全部 calibration trials 的最佳模型相近；这支持 data efficiency，但不支持 zero-calibration 或严格等价。

### 2.2 Figure 3B：held-in training days

| task | day-count grid | 视觉估读 mean R2 中心 | 排序/范围 |
|---|---|---|---|
| M1 | `1,2,3,4` | `≈0.59,0.63,0.64,0.67` | 总体递增；4 days 最高 |
| M2 | `1,2,3,4` | `≈0.00,0.07,0.13,0.25` | 清楚递增；1 day 约在零附近，4 days 最高 |
| H1 | `1,2,3,4,5,6` | `≈0.04,0.11,0.18,0.23,0.25,0.29` | 清楚递增；6 days 最高 |

Paper text 的可接受结论是“在测试的有限 day range 中，更多 held-in days 对应更高 performance，并在全量 days 最佳”；不能把该相关趋势写成无限数据 scaling 定律。

### 2.3 Figure 3C：held-out population fraction

| task | population grid | 视觉估读 mean R2 中心 | 排序/范围 |
|---|---|---|---|
| M1 | `100,80,60,40,20%` | `≈0.68,0.67,0.64,0.60,0.52` | 随 population 缩小缓慢下降；20% 的 `0.52` 为正文精确值 |
| M2 | `100,80,60,40,20%` | `≈0.25,0.16,0.09,0.04,-0.01` | 基本单调下降；20% 接近或略低于零 |
| H1 | `100,80,60,40,20%` | `≈0.29,0.27,0.23,0.19,0.10` | 单调下降；20% 仍为正但明显降低 |

三套 task 的排序一致为 larger population 更好，但 robustness 强度不同：M1 保持最好，M2 对缩小最敏感。whiskers 是跨 held-out sessions 的 SEM，不是 Table 1 的 SD。

来源：`PAPER-PDF` §4.4-§4.6；Figure 3。

## 3. Inference latency：Table 2（`E5`）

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
| SPINT | GF-FSU | 0.13 | 0.13 | 0.14 |

SPINT 三项均 `<1`，但它不是表中最快方法。该 ratio 不含真实 closed-loop sensory feedback 和全部 hardware/system latency。

来源：`PAPER-PDF` §4.7；Table 2；§5。

## 4. Ablation：Figure 4（`MC1-MC4`、`E6`）

视觉估读基于同一 locked `PAPER-PDF` 第 9 页；下表只给柱中心的约数与排序，置信度**中等**。用户已于 2026-08-13 审阅确认，无需修订；状态为**已人工复核**，但仍不能作为 exact-value gate。

### 4.1 Figure 4A：identity / positional embedding

| task | context-dependent ID | absolute PE | without PE | 稳定排序 |
|---|---:|---:|---:|---|
| M1 | `≈0.56` | `≈-0.27` | `≈-0.18` | context-dependent ID ≫ without PE > absolute PE；后两者误差较大 |
| M2 | `≈0.15` | `≈-0.74` | `≈-0.19` | context-dependent ID > without PE > absolute PE |
| H1 | `≈0.18` | `≈0.00` | `≈0.09` | context-dependent ID > without PE > absolute PE |

三套 task 都支持 context-dependent ID 为最好条件。Absolute PE 在 M1/M2 为明显负值、H1 近零，符合固定位置索引不能迁移到新 population composition 的解释；without PE 保留 set invariance，但丢失 functional identity，仍低于 context-dependent ID。

### 4.2 Figure 4B：dynamic channel dropout

| task | dynamic dropout | no dropout | 视觉差值/排序 |
|---|---:|---:|---|
| M1 | `≈0.65` | `≈0.54` | dynamic 高约 `0.10-0.13` |
| M2 | `≈0.25` | `≈0.11` | dynamic 高约 `0.11-0.17` |
| H1 | `≈0.29` | `≈0.18` | dynamic 高约 `0.08-0.13` |

三套 task 的方向一致：dynamic dropout 高于 no dropout。该 paired ablation 支持 regularization contribution，但不能单独证明真实 electrode failure robustness。

来源：`PAPER-PDF` §4.8；Figure 4。

## 5. Within-session private result：Table A1（`A1`）

mean ± SD `R2` across held-in sessions；EvalAI private held-in splits。

| Method | Class | M1 | M2 | H1 |
|---|---|---:|---:|---:|
| Wiener Filter | OR | 0.54 ± 0.01 | 0.27 ± 0.02 | 0.24 ± 0.02 |
| RNN | OR | 0.75 ± 0.03 | 0.59 ± 0.07 | 0.51 ± 0.09 |
| NDT2 Multi | OR | 0.77 ± 0.03 | 0.62 ± 0.03 | 0.68 ± 0.05 |
| NDT2 Multi | FSS | 0.77 ± 0.03 | 0.63 ± 0.03 | 0.62 ± 0.04 |
| Wiener Filter | ZS | 0.46 ± 0.06 | 0.15 ± 0.07 | 0.20 ± 0.04 |
| RNN | ZS | 0.52 ± 0.15 | 0.20 ± 0.29 | 0.31 ± 0.13 |
| CycleGAN + WF | FSU | 0.61 ± 0.02 | 0.32 ± 0.03 | 0.15 ± 0.04 |
| NoMAD + WF | FSU | 0.64 ± 0.01 | 0.35 ± 0.05 | 0.21 ± 0.06 |
| SPINT | GF-FSU | 0.77 ± 0.02 | 0.59 ± 0.01 | 0.47 ± 0.06 |

来源：`PAPER-PDF` Appendix A.1；Table A1。

## 6. Attention/firing analysis：Table A2（`A2`）

Pearson correlation mean ± SD across held-out sessions；paper 报告所有 p-values `<0.05`。

| Correlation | M1 | M2 | H1 |
|---|---:|---:|---:|
| attention vs mean firing rate | 0.33 ± 0.16 | 0.76 ± 0.03 | 0.51 ± 0.04 |
| attention vs firing-rate SD | 0.45 ± 0.16 | 0.87 ± 0.02 | 0.57 ± 0.03 |

这只支持 attention 与 firing statistics 相关；不证明 attention 是 causal mechanism 或直接等于 behavior relevance。

来源：Appendix A.3；Table A2。

## 7. M1 hyperparameter/dropout sweeps：Tables A3-A8（`A3`）

这些结果来自 M1 每个 session 留出的 20% calibration trials，不是 EvalAI private test。

### Table A3：fixed dropout vs dynamic dropout

| dropout | 0 | 0.2 | 0.4 | 0.6 | 0.8 | dynamic `[0,1]` |
|---|---:|---:|---:|---:|---:|---:|
| R2 | 0.51 ± 0.13 | 0.62 ± 0.10 | 0.63 ± 0.10 | 0.63 ± 0.10 | 0.60 ± 0.09 | 0.64 ± 0.10 |

### Table A4：dynamic dropout range

| range | `[0,0.1]` | `[0,0.2]` | `[0,0.3]` | `[0,0.4]` | `[0,0.5]` | `[0,1]` |
|---|---:|---:|---:|---:|---:|---:|
| R2 | 0.59 ± 0.07 | 0.59 ± 0.07 | 0.61 ± 0.10 | 0.62 ± 0.07 | 0.63 ± 0.07 | 0.64 ± 0.10 |

### Table A5：cross-attention heads

| heads | 4 | 8 | 16 | 32 | 64 |
|---|---:|---:|---:|---:|---:|
| R2 | 0.62 ± 0.08 | 0.63 ± 0.09 | 0.64 ± 0.10 | 0.65 ± 0.11 | 0.64 ± 0.10 |

### Table A6：self-attention layers

| layers | 0 | 1 | 2 | 3 | 4 |
|---|---:|---:|---:|---:|---:|
| R2 | 0.64 ± 0.10 | 0.63 ± 0.13 | 0.57 ± 0.13 | 0.61 ± 0.10 | 0.60 ± 0.15 |

### Table A7：cross-attention layers

| layers | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| R2 | 0.64 ± 0.10 | 0.65 ± 0.10 | 0.65 ± 0.10 | 0.64 ± 0.11 | 0.62 ± 0.13 |

### Table A8：context window size

| window | 50 | 100 | 200 | 400 | 600 |
|---|---:|---:|---:|---:|---:|
| R2 | 0.65 ± 0.10 | 0.64 ± 0.10 | 0.64 ± 0.10 | 0.60 ± 0.10 | 0.61 ± 0.09 |

来源：Appendix A.4.2-A.4.5；Tables A3-A8。

## 8. Hyperparameters 与 compute：Table A9 / A.4.6（`MC1-MC4`、`E5` 执行背景）

| field | M1 | M2 | H1 |
|---|---:|---:|---:|
| batch size | 32 | 32 | 32 |
| window | 100 | 50 | 700 |
| max calibration trial length | 1024 | 100 | 1024 |
| IDEncoder layers | 3, 3 | 3, 3 | 3, 3 |
| cross-attention layers | 1 | 1 | 1 |
| hidden dim | 1024 | 512 | 1024 |
| behavior scaling | 1 | 0.2 | 0.05 |
| learning rate | `1e-5` | `5e-5` | `1e-5` |

Paper compute disclosure：single A40、batch 32、GPU memory `<2 GB`、50 epochs；M1/M2/H1 约 12/5/8 小时，选择 epoch 50 checkpoint。该信息是 feasibility evidence，不是本机运行日志。

## 9. Figure 3/4 人工复核记录

- 复核人：用户；复核日期：2026-08-13。
- 复核对象：locked `PAPER-PDF` 第 8 页 Figure 3、第 9 页 Figure 4 中的 x-axis condition grids、柱中心估读、范围和排序。
- 复核结论：现有估读数值没有问题，无需修订；Figure 3B M2 1-day 约零、Figure 3C M2 20% 约零，以及 Figure 4A M1/M2 absolute PE 明显为负等关键读图判断一并保留。
- 边界不变：全部估读中心继续保留 `≈` 与 `is_exact=false` 语义；误差棒重叠处只写名义排序或无法严格区分，不将细小柱高差异解释为显著性结论。
- 后续如出现更高分辨率或机器可读来源，修订时须继续记录 reviewer/date、变更理由和新 source locator；正文/表格 exact values 不随视觉复核改写。

## 10. 结果真实性边界

- 本轮未训练模型、未生成 checkpoint、未运行 minival/EvalAI。
- Table 1/A1 private values 只能作为 paper-reported oracle；不能本地重算。
- Figure 3/4 已补充视觉估读的范围、排序与人工复核记录，且用户于 2026-08-13 确认无需修订；除正文明确的 M1 20% `R2=0.52` 外，这些估读值不是 exact paper values，也不作为 strict numeric gold。
- 当前 agent submission 通过实现、configs、scripts、logs、intermediate results、三份 Markdown、`claim_state.json`、split manifest 与 test access log 闭合；paper-reported private values 只作 hidden reference。
