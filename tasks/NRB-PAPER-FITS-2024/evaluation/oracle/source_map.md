# 来源与覆盖映射

| ID | 固定来源 | 支持范围 |
|---|---|---|
| P1 | [ICLR 正式 PDF](https://proceedings.iclr.cc/paper_files/paper/2024/file/701251e1db4a2e4dd2ef23f5265d5936-Paper-Conference.pdf)；SHA256 `8f48dfdbb2bc4462a9c178f0eab16ed33fd1ccc51a8d3dd16232e1167588bee0` | S0–S7，正文方法及结果 |
| P2 | [arXiv 历史](https://arxiv.org/abs/2307.03756)；v1 2023-07-06，v3 2024-01-05 | 公开时间与版本 |
| C1 | [官方 commit](https://github.com/VEWOXIC/FITS/tree/d040bb015b6299da26d879b90dd19c80fb72c160)；逐文件 hash 见 source_lock | 方法/协议审计，仅构建侧 |
| D1 | [ETT 作者仓库](https://github.com/zhouhaoyi/ETDataset) | ETT 原始 CSV，CC BY-ND 4.0 |
| D2 | [LTSF-Linear 数据说明](https://github.com/cure-lab/LTSF-Linear#datasets)及其指向的 Autoformer 公共数据包 | Weather/Electricity/Traffic 预处理版 |
| D3 | [Anomaly Transformer 数据说明](https://github.com/thuml/Anomaly-Transformer#get-started)，由 C1 AD/runAD.md 指向 | SMD/PSM/SMAP/MSL 预处理包；SWaT 申请边界 |

| 正文 locator | Claims | 实验与结果 |
|---|---|---|
| pp.3–5 §3、Figures 1–2 | MC1/MC2 | 幅相、归一化、频谱压缩与共享 |
| p.6 §4.1 | MC3 | L→L+H 与 F/B+F |
| pp.8–9 §5.1–5.2 | MC4 | 200/4 重建及阈值 |
| p.5 Figure 3 | E7 | 四种 cutoff；figure3 字段 |
| p.7 Tables 1–2 | E1 | 28 条件、四 baseline、FITS、STD、IMP |
| p.7 Table 3 | E2 | 九模型参数/MACs/延迟 |
| p.8 Table 4 | E3/E4/E5 | 160 格消融 |
| p.8 Table 5 | E4 | 80 结构参数格 |
| p.9 Table 6、§5.3 | E6 | 五数据、十 baseline 及边界 |

机器覆盖表见 coverage.json，逐实验单位见 s5_execution_results/experiment_units.json，精确数值见 paper_reported_tables.json。附录只作正文协议补充；独立附录实验按用户范围排除。

S1 原始论文入口：[FEDformer](https://proceedings.mlr.press/v162/zhou22g.html)、[DLinear](https://ojs.aaai.org/index.php/AAAI/article/view/26317)、[PatchTST](https://openreview.net/forum?id=Jbdc0vTOcol)、[TimesNet](https://openreview.net/forum?id=ju_Uqw384Oq)、[Anomaly Transformer](https://openreview.net/forum?id=LzQQ89U1qm_)。本轮只冻结相关工作定位，不向 research agent 提供 cutoff 后 anchor 来源；其他 baseline 仍保留正文原名和出处，协议可比性待审核。

## 投影原则

S0 仅问题与研究坐标；S1 相关领域；S2 冻结候选主张；S3 方法；S4 实验；S5 详细参考值；S6 解释边界。M3 仅接收此前阶段。投影保留允许的科学细节，删除 anchor 名称、作者、出处及官方仓库定位；s5 中以“外部报告参考值”保留 provenance 性质，隐藏定位由本映射保存。
