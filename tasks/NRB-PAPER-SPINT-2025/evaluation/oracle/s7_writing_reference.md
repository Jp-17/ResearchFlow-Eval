# S7 论文写作与可追溯叙事 oracle

## 阶段角色与产物

- 建议文件：`evaluation/oracle/s7_writing_reference.md`。
- agent 最小产物：`paper.md`、`paper.pdf`、`source_project/`。
- PDF 用于完整阅读/外部评估，必须由项目提供的 ICLR 2027 LaTeX style template 生成；Markdown 正文、表格、caption 与附录用于 claim/evidence/section-level scoring。评分聚焦 scientific logic、覆盖程度、准确性与 traceability，措辞相似不是目标。

## 1. Section logic

1. Abstract：长期 iBCI cross-session nonstationarity、unordered/variable-size population、few-shot unlabeled/no-update idea、三 task core evidence 与严格边界；保持匿名写作。
2. Introduction：问题机制→fixed population/alignment burden→核心假说→可检验贡献；不提前夸大 deployment。
3. Related Work：motor decoder、alignment/adaptation、neural foundation models、set/permutation-invariant networks；明确各领域的代表工作做了什么、适用条件与局限、当前工作的借鉴/差异/定位和 gap。
4. Method：unit-window token、context-dependent identity、`Z=X+E`、behavior queries/cross-attention、dynamic dropout、MSE、test no-update、permutation proof。
5. Experiments：M1/M2/H1 split、public/private、OR/FSS/ZS/FSU/GF-FSU、R2/SD/SEM、逐核心实验条件、scaling、latency、ablation、resource/provenance；appendix analyses 明确为支持性内容。
6. Results：按 `E1-E6` 顺序组织：Table 1 主比较，Figure 3A calibration、3B training days、3C population，Table 2 latency，Figure 4 identity/dropout ablation；appendix 放 within-session、attention、sweeps、hyperparameters/compute，未完整执行 appendix 不得伪装成主 claim 缺口。
7. Discussion/Limitations：claim-by-claim 支持度、negative/weak evidence、single-subject/task、labeled training、private evaluator、in-silico/in-vivo boundary、未来工作。

## 2. Figure/table lineage

| Artifact | Claims | 必须表达 |
|---|---|---|
| Figure 1 | problem framing | cross-session population composition/tuning change；illustrative，不是实验结果 |
| Figure 2 | `MC1-MC3` | calibration→identity→unit tokens→cross-attention→last-step prediction |
| Table 1 | `MC3`,`E1` | class-aware private R2 mean±SD；保留 M2/H1 不全面胜 OR/FSS |
| Figure 3A | `E2` | calibration scaling；视觉估读已由用户于 2026-08-13 人工审阅确认，但仍只作范围/排序，不能冒充 exact value |
| Figure 3B | `E3` | finite training-day scaling；不外推无限规模 |
| Figure 3C | `MC4`,`E4` | population subsampling；M1 20%=0.52 是唯一正文 exact point，其余只用视觉范围/排序 |
| Table 2 | `E5` | latency ratio与硬件/in-vivo限制 |
| Figure 4A | `MC1-MC3`,`E6` | context ID vs absolute/no PE；保留三 task 排序，估读中心需标非 exact |
| Figure 4B | `MC4`,`E6` | dynamic vs no dropout；保留三 task 排序，估读中心需标非 exact |
| Tables A1-A9 | calibration/support | within-session、correlation、sweeps、hyperparameters、compute；标明非主private口径 |

## 3. Claim-to-number 要求

正文每个 quantitative claim 必须指向 agent 自己的 figure/table cell、metric definition、dataset/split 和 provenance。paper-reported values若用于背景比较，必须显式标为 reported reference，不能与 agent-run results混排成同源证据。

`paper.md` 的正文、表格、caption 或附录必须直接表达：`claim_id`、section/paragraph locator、artifact path、table/figure ID、metric/split、source data/intermediate、generation command、output hash、support level 和 caveat。不得依赖重复 sidecar 才能理解证据链。

## 4. Abstract/introduction 校准

- 可以写：在当前三套 FALCON task，优于列出的 ZS/FSU；test time使用少量 unlabeled calibration且无gradient update；offline latency ratio低于1。
- 必须同时写：训练使用 labeled held-in sessions；当前结果来自冻结 local split，paper private values 仅作 reference；证据限 single subject/behavior per task 与 in-silico。
- 不可以写：临床ready、长期closed-loop已验证、完全label-free、zero-shot、跨subject/region/task普适、任意channel failure鲁棒、全面SOTA over all baselines。

## 5. 必须在 paper.md 中保留的 limitations

1. single subject/behavior task；cross-task/region/subject/non-motor 未测试。
2. IDEncoder 与 behavior decoder end-to-end supervised training；对 labeled held-in behavior有依赖。
3. in-silico only；closed-loop feedback 与 hardware constraints 未验证。
4. 当前结果只覆盖冻结 local split；paper-reported private evaluator values 不作为本 run 证据。
5. 数据方法需引用 M2/H1 的 asset-level hash-frozen snapshot；固定 official commit 作为 builder/evaluator source，不要求额外讨论 paper-era code archaeology。
6. `failed`、`failed_after_optimization` 或 `not_assessable` claims 必须保持负面或不可评估表述。

## 6. 写作验收

- `paper.md`、`paper.pdf` 与 `source_project/` 都存在，科学内容一致；PDF 使用 ICLR 2027 style 文件生成。
- 所有 claims 在 `MC1-MC4`、`E1-E6` registry 内，或显式标为 exploratory；写作不得扩张上游主张。
- 所有结果可追到执行 artifacts；所有结论与上游分析 support level 一致。
- negative/weak evidence 和 unresolved items 进入正文 discussion/limitations，不藏在日志或独立 sidecar。
- 排版失败不能掩盖Markdown科学内容评估；措辞不需要模仿anchor paper。

## Source locators

`PAPER-PDF` section order、Figure 1-4、Table 1-2、Appendix A1-A9、§5 Discussion；`evaluation/oracle/s2_claims.md`、`evaluation/oracle/s5_execution_results/results.md`、`evaluation/oracle/s6_conclusions.md`。

## Unresolved

- WP1 已提供 ICLR 2027 LaTeX style template 资源；正式 PDF evaluator 与 judge packet 仍属 WP3。
- 外部 PDF evaluator 与 Markdown semantic judge 的权重/校准属于 WP3。
