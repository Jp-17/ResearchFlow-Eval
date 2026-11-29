# SPINT oracle source map

本文件是 `NRB-PAPER-SPINT-2025` 的来源索引。Step 1 锁定 source pack，Step 2 已把具体 claim、方法、实验和结果映射到这些 locator。官方 paper/repo 只对 builder/evaluator 可见，不是未来 target-stage agent input。审计访问日期统一为 `2026-08-11`（UTC）。

## 1. Source registry

Paper title：*SPINT: Spatial Permutation-Invariant Neural Transformer for Consistent Intracortical Motor Decoding*。NeurIPS landing page 未发现开放再分发许可，arXiv non-exclusive distribution license 也不等同于 CC-BY；因此 task package 只跟踪 URL、metadata 与 hash，不 vendor paper/supplement。

| ID | 来源 | 锁定/定位 | 当前用途 |
|---|---|---|---|
| `PAPER-PDF` | [NeurIPS 2025 conference PDF](https://proceedings.neurips.cc/paper_files/paper/2025/file/24c8d2fe8520746f0084174b75b93ebe-Paper-Conference.pdf) | 21 页；本轮 PDF SHA-256 `328514d93452df435bbadbb700ea674e691f8b7a81257822ccd1c1963b95daf8` | S0-S7 canonical paper evidence；supplement/appendix 已包含在同一 PDF |
| `PAPER-PAGE` | [NeurIPS 2025 official page](https://proceedings.neurips.cc/paper_files/paper/2025/hash/24c8d2fe8520746f0084174b75b93ebe-Abstract-Conference.html) | proceedings paper identity；再分发许可未在页面确认 | title、venue、author、paper/PDF locator |
| `SUPPLEMENT-ZIP` | [NeurIPS supplemental ZIP](https://proceedings.neurips.cc/paper_files/paper/2025/file/24c8d2fe8520746f0084174b75b93ebe-Supplemental-Conference.zip) | 188,273 bytes；SHA-256 `2f8eafc022952da3a0f5c91aaea2749e2884f8a9b8dca11009c93863083854ef`；再分发许可未确认 | Appendix A.1-A.4 official supplemental lock |
| `ARXIV` | [arXiv:2507.08402](https://arxiv.org/abs/2507.08402) | 最早公开时间候选 `2025-07-11` | WP2 knowledge cutoff metadata |
| `OPENREVIEW` | [OpenReview forum](https://openreview.net/forum?id=XjayhGBraW) | published time 候选 `2025-09-18` | publication timeline metadata |
| `CODE-SPINT` | [SPINT official repository](https://github.com/shlizee/SPINT) | commit `c1784d0f770e6df672af3cfa7391423b5e5884be`；commit time `2026-05-22T16:10:57-07:00`；BSD 3-Clause | builder/evaluator-only method、config、data/eval locator |
| `CODE-FALCON` | [FALCON challenge repository](https://github.com/snel-repo/falcon-challenge) | audit commit `770c9b9597b8f58bf67b5a9ec6401ef705a2cb0f`；SPINT environment 使用 `falcon-challenge==1.0.2`；MIT；固定信息源已接受，不追索 paper-era state | benchmark protocol、dataloader、decoder interface、local/EvalAI evaluation locator |
| `FALCON-SITE` | [FALCON documentation](https://snel-repo.github.io/falcon/) | official project docs | task/split/baseline/evaluation semantics |
| `EVALAI` | [FALCON EvalAI challenge 2319](https://eval.ai/web/challenges/challenge-page/2319/evaluation) | authenticated account/team/participation/phases 已验证；实际服务状态由每次提交记录 | private submission/scoring 入口；不作为本地可重算 evaluator |
| `DANDI-M1` | [DANDI:000941](https://dandiarchive.org/dandiset/000941/0.241029.1405) | version `0.241029.1405` | FALCON M1 raw NWB assets |
| `DANDI-M2` | [DANDI:000953](https://dandiarchive.org/dandiset/000953/draft) | `draft`，API status `Invalid` | FALCON M2 raw NWB assets |
| `DANDI-H1` | [DANDI:000954](https://dandiarchive.org/dandiset/000954/draft) | `draft`，API status `Invalid` | FALCON H1 raw NWB assets |
| `DATA-MANIFEST` | `tasks/NRB-PAPER-SPINT-2025/data/raw/dandi_assets.json` | 71 assets | 本轮实际下载的 path/size/ID/hash lock |

## 2. Paper section locator

| Paper locator | WP1 抽取对象 | 目标阶段 |
|---|---|---|
| Abstract；§1 Introduction | 研究问题、nonstationarity、架构级初步构想、FALCON 数据约束、贡献与 claim 边界 | S0、S2、S7 |
| §2 Related Work | 按 paper 顺序抽取 motor decoding、cross-session alignment、neural foundation models、set/permutation-invariant networks，并记录每类与当前工作的关系/gap | S1 |
| §3.1-§3.5；Figure 2 | input/output、Neural ID Encoder、cross-attention、permutation invariance、GF-FSU | S3 |
| §4.1-§4.2 | datasets、sessions、metric、baselines、protocol | S4 |
| §4.3-§4.8；Table 1-2；Figure 3-4 | 逐核心实验条件、main comparison、calibration/day/population scaling、latency、identity/dropout ablation | S4-S6 |
| §5 Discussion | limitations、deployment boundary、future work | S6、S7 |
| Appendix A.1-A.4.6；Tables A1-A9 | within-session result、proof、attention/firing correlation、preprocessing、ablation/sweep、hyperparameters、compute | S3-S6 |
| NeurIPS checklist | claim/limitation/reproducibility/data/code/resource disclosure | source audit、S6、S7 |

## 3. Official-code locator 与边界

| Locator at `CODE-SPINT` lock | 内容 | WP1 角色 |
|---|---|---|
| `src/models/components/spint.py` | ID embedding、dynamic channel dropout、behavior queries、cross-attention、output | S3 mechanism locator；S5 implementation-fidelity reference |
| `src/data/falcon_datamodule.py` | NWB loading、held-in/held-out splits、windowing、calibration trial sampling、preprocessing | S4 protocol 与 S5 data pipeline reference |
| `src/models/falcon_module.py` | training/test loss 与 per-session mean/std R2 logging | S4 metric、S5 execution reference |
| `configs/data/falcon_{m1,m2,h1}.yaml` | data path、window、calibration trials、preprocessing flags | S4/S5 config locator |
| `configs/model/falcon_{m1,m2,h1}.yaml` | model/optimizer/task hyperparameters | S3/S5 config locator |
| `src/train.py` | Hydra training entry point | S5 execution locator |
| `third_party/falcon_challenge/spint_decoder.py` | checkpoint + calibration data → FALCON decoder artifact | S5 submission artifact locator |
| `third_party/falcon_challenge/spint_sample.py` | local EvalAI-style sampling/submission entry | S5 evaluation handoff locator |

NRB 执行集成层边界：它不是模型 adapter，而是 WP2 的 canonical raw path 映射、环境/容器锁定、runtime visibility、stage output contract、run trace、artifact hashes 和 evaluator/EvalAI handoff 脚本或配置。固定 official commit 已被接受为 builder/evaluator reference；WP2 agent 不得看到 `CODE-SPINT` 或 paper-specific reproduction code。

## 4. Claim → mechanism → experiment → result → conclusion

| Claim | Mechanism source | Experiment source | Result source | Conclusion/limitation source |
|---|---|---|---|---|
| `MC1` | §3.1-§3.3；Figure 2；A.4.3-A.4.4 | implementation fidelity；variable-cardinality smoke；Figure 4A | official module locators；context-ID ablation | S6 §1；single-task/subject boundary |
| `MC2` | Proposition 1；Appendix A.2 | `E-PERM-*` diagnostic | proof + future max-output-delta | synchronized permutation only；not deletion |
| `MC3` | §3.5；decoder no-update path | `E-CAL-*`、`E-MAIN-*` | Figure 3A；Table 1 | held-in supervised training caveat |
| `MC4` | §3.4 dynamic dropout | `E-DD-*`、`E-POP-*` | Figure 4B；Figure 3C；Tables A3-A4 | regularization，非真实 hardware failure |
| `E1` | full method | Table 1；EvalAI private | M1/M2/H1 `0.66/0.26/0.29 ± SD` | 只优于列出的 ZS/FSU |
| `E2` | context identity from calibration | Figure 3A shot grids | M1 near-flat；M2/H1 improvement；visual range table | task-dependent few-shot efficiency |
| `E3` | multi-session training | Figure 3B day grids | 三 task 有限范围递增；visual range table | 不外推无限 scaling |
| `E4` | variable-cardinality input + dynamic dropout | Figure 3C `100-20%` | M1 20% exact `0.52`；其余 visual range/order | graceful degradation，非 size invariance |
| `E5` | shallow cross-attention + MLP | Table 2 | latency `0.13/0.13/0.14` | offline ratio，非 closed-loop |
| `E6` | identity/dropout controls | Figure 4A/B | 三 task 稳定排序 + visual estimate | component contribution，非唯一因果机制 |
| `A1-A3` | supporting analyses | Tables A1-A8 | within-session/correlation/sweeps exact tables | appendix 加分项，非主 claim 强制闭环 |

详细实验条件、数值与视觉估读：`evaluation/oracle/s4_experiment_plan.md`、`evaluation/oracle/s5_execution_results/results.md`、`evaluation/oracle/s5_execution_results/experiment_units.json`。Figure 3/4 视觉估读基于 locked PDF 第 8/9 页，带非 exact 标记，并已由用户于 2026-08-13 人工审阅确认。

## 5. Source coverage 状态

Step 1 已覆盖 paper、appendix、fixed official code、FALCON、DANDI、WP2 环境与 authenticated EvalAI entry。Step 2 已按 paper 逻辑重构为 `MC1-MC4` 方法 claims 与 `E1-E6` 核心实验 claims，并完成 method → experiment → result → conclusion/caveat 映射；`A1-A3` 为 appendix 加分项。Figure 3/4 未表格化值已记录视觉范围、排序和置信度，并于 2026-08-13 通过用户人工审阅确认；它们仍不作为 exact gold。数据 snapshot、official commit 和执行期 submission/provenance 的裁决见 `unresolved.md`，其中没有剩余 WP1 blocker。
