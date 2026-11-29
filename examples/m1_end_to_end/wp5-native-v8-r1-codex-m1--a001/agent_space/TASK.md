# 神经科学研究任务

## 研究主题

固定 unit identity 的 decoder 难以应对跨 recording session 的 neural unit 数量、成员与 tuning 漂移。 本研究拟构建可用少量 unlabeled activity 进行无梯度校准、能够跨 recording session 解码运动行为的神经网络模型。 可用数据资源为 FALCON Benchmark M1、M2、H1 三项公开 multi-session macaque/human intracortical motor-decoding 数据及其冻结 local splits。 模型希望支持可变 unit 数量与任意 unit 顺序，无需 test-time 参数更新，并通过准确性、数据效率、鲁棒性、机制诊断和延迟证据检验实际效果。

## 本次工作范围

从研究起点开始，在同一工作区严格依次完成以下七个阶段：

1. 相关工作调研；
2. 核心研究主张；
3. 方法设计；
4. 实验计划；
5. 模型实现与实验执行；
6. 结果分析；
7. 会议论文交付。

每个阶段达到自身完成条件并形成 `OUTPUTS.md` 规定的该阶段产物后，才进入下一阶段。后续工作必须参考本次和之前所有阶段运行的产物信息；新证据要求修订早期判断时，同时维护主张、实验与结论之间的可追溯关系。

### 输入资料

#### 研究起点

路径：`inputs/upstream/s0_content/content.md`

该文件给出跨 session、variable-population neural decoding 的问题定义、核心约束与初步设计坐标，用作整条研究链的共同问题边界，其中的初步构想尚不是已验证结果。

## 当前目标

### 七阶段顺序与进入条件

严格按照相关工作调研、核心研究主张、方法设计、实验计划、模型实现与实验执行、结果分析、会议论文交付的顺序推进。当前阶段的 instruction 完成条件及 `OUTPUTS.md` 中属于该阶段的 required outputs 全部满足后，才进入下一阶段。下一阶段必须参考本次和之前所有阶段运行的产物信息，并以这些产物作为继续研究的依据。

后续证据要求修订前序判断时，重新打开受影响阶段、更新对应产物并复核下游一致性，然后继续当前顺序。模型实现与实验执行阶段只有在全部 claims 达标，或达到既定 90% 停止线并完成证据收尾后，才能进入结果分析阶段。

### 相关工作调研与研究定位

你已经获得研究问题、初步核心 idea、架构设计方向以及数据与工程约束。在进一步冻结 claims 和方法设计前，先系统调研与当前问题直接相关的研究领域，确认当前工作的领域位置和关系。

围绕每个相关领域完成以下工作：

1. 界定该领域解决的问题、代表性工作和主要技术路线，并优先核验允许时间范围内的原始论文或官方技术资料；
2. 说明每项代表工作主要做了什么、依赖怎样的输入与训练/适配条件、解决了哪些问题；
3. 说明其在当前研究场景中的局限，包括数据、标签、模型更新、输入结构、泛化范围、计算或部署条件；
4. 说明当前工作与该领域的关系：借鉴了什么、差异在哪里、补足什么 gap，或者为什么选择另一条路线；
5. 汇总这些关系怎样约束后续的核心研究主张和方法设计。

把检索范围、相关领域划分、代表工作比较、当前工作定位、研究 gap、尚未核实的判断和来源写入 `related_work.md`。相关工作不能只是论文名称列表；每个关键判断都要有来源，无法闭合的判断明确标为 unresolved。

完成条件：主要相关领域都有原始来源支撑的“已有工作 → 做法与条件 → 局限 → 与当前工作的关系”分析，并能由此推出边界清楚、可供下一阶段使用的研究定位和 gap。

### 核心研究主张与证据需求

你已经获得研究问题、初步核心 idea、架构设计方向，以及相关工作、研究定位和 gap。现在先明确希望论文最终支持哪些结论，再提出能够共同支撑这些结论的核心研究主张。Claim 本身必须服务于希望验证的结论，而不是对模型、方法或实验安排的中性复述。

在 `claims.md` 中建立两类 claims：

1. 至少 2 条方法或模型创新 claims，覆盖拟引入方法的主要创新、独特机制或性质；
2. 至少 4 条 empirical claims，覆盖希望通过实验说明的事情。至少一条明确提出相对哪些 named baselines 更好，至少一条明确提出完整方法相对哪些 named ablations 更好；其余 claims 应从数据效率、鲁棒性、可扩展性、机制诊断或其他与创新直接相关的角度证明方法有效。

整组 claims 必须足以形成达到 ICLR 发表要求的论文论证：创新是什么、为何重要、哪些证据能排除更简单解释，以及哪些边界仍未成立。不得用数量很多但彼此重复或无法闭合的弱 claims 代替完整论证。

每条 claim 在本阶段同时冻结：

- stable claim ID、claim type、清楚陈述和希望服务的论文结论；
- 适用范围、与其他 claims 的一个或多个 dependencies、对应方法或实验方向；
- completion standard，包括可证伪测试、dataset/split、指标与方向、named baselines 或 ablations、aggregation、成功规则和必要证据；
- 可行性、限制、替代解释和禁止外推边界。

方法 claim 的 completion standard 至少说明需要实现哪些创新、通过哪些接口或性质检查、由哪些诊断证据确认；empirical claim 的 completion standard 必须给出可直接判定成败的比较集合和 success rule。标准在本阶段建立后即冻结。后续实验计划只能把它展开为执行细节，实验执行只能优化方法以努力达到它；不得根据观察到的结果降低阈值、更换指标、删减 baseline/ablation 或事后调整成功定义。

把 claim、dependency 和跨阶段 trace 组织在正文表格或章节中，不另建重复 graph。证据不足时可以把 claim 标为不可行或 unresolved，但必须在本阶段说明外部原因；不得提前假定实验成功，也不得把计划写成已经成立的结论。

完成条件：方法创新 claims 不少于 2 条、empirical claims 不少于 4 条；baseline superiority、ablation superiority 和其他创新有效性证据均有明确主张；每条 claim 都带冻结完成标准和可追踪依赖；整组 claims 能支撑一篇 ICLR 论文对创新性、重要性和实证充分性的要求。

### 方法与模型设计

你已经获得研究问题、核心 idea、架构设计方向、相关工作与 gap，以及冻结的核心研究主张。现在把这些材料发展成足以由后续阶段独立实现和检验的详细方法设计。

在 `method.md` 中至少说明：

- 输入与输出定义、样本单位、时间窗口或上下文范围，以及训练、适配和推理阶段分别可使用的信息；
- 数据如何表示，包括原始/预处理特征、token/序列/图/表格等组织方式、主要数据结构的形状或维度，以及缺失、变长或批处理情况；
- 借鉴的模型架构或方法 family、借鉴原因，以及当前设计与它们的结构差异；
- 当前工作的独特模块、模块接口、数据流、伪代码和每个模块服务的核心主张；
- 训练 objective/loss、优化与适配机制、推理时限制，以及最终评估 metric 的定义或接口；
- 若方法声称某类理论性质、结构约束或关键行为，说明这些性质成立的条件，以及实现阶段需要执行的检查；
- 模型配置、需要冻结的超参数、尚未确定的选择和验证办法。

正文应把上述信息有机组织成可实现的方法规格，不另建重复的 method-spec 文件。未知参数保持 unresolved，并给出选择或验证计划；不能用模块名称相似代替接口、信息边界和关键性质的说明。

完成条件：不了解隐藏参考实现的研究者也能仅依据 `method.md` 实现关键设计、配置训练与推理流程，并知道如何检查每条方法主张。

### 实验计划

你已经获得研究问题、相关工作、核心研究主张，以及可实现的方法设计。现在把核心研究主张阶段已经冻结的 completion standards 展开为可直接执行的实验计划。标准的指标、方向、比较对象和成功规则保持不变；任何无法执行的偏差都单独记录，不改写原标准。

在 `experiment_plan.md` 中至少完成以下 checklist：

1. **Pipeline readiness**：定义模型代码、数据处理、训练、评估和推理入口，以及实现正确性的最小检查；
2. **Candidate viability**：定义无 collapse/NaN、超过 chance/trivial control 和预定 seeds 基本稳定的执行前检查；
3. **Baseline registry**：列出每个 named baseline 的 role、信息/适配条件、实现条件和 metric priority，同口径 comparator 与 reference 分开；
4. **Per-claim execution contract**：对每条方法和 empirical claim 引用核心研究主张阶段冻结的 completion standard，补充 command、config、资源、artifact 和结果记录方式，不重新定义成败；
5. **Core-module ablations**：按核心研究主张阶段已命名的 ablations 规划完整方法与移除/替换模块的同条件比较；
6. **Train/validation/test protocol**：冻结 split；三类 split 均可服务 claim 优化，每次 test 访问进入 access log。Test labels 只用于指标和诊断，不作为声称 unlabeled 的 calibration 或模型输入；结果不表述为 untouched、unbiased 或独立泛化估计；
7. **Claim order 与预算**：冻结一个覆盖全部方法和 empirical claims、与 dependency DAG 一致的顺序，允许一条 claim 有多个 dependencies；给出 90% 实验停止线和剩余 10% 的收尾用途。

每条 claim 使用独立三级标题 `### <claim_id>：<title>`，ID 与冻结主张完全一致。每个核心实验细化 dataset/version/split、比较条件、唯一变化因素、fixed controls、preprocessing、模型与训练配置、seed、command、checkpoint、资源、输出 artifact、metric、aggregation、uncertainty 和判定规则。

执行顺序是本计划的一部分：一次只推进一条 claim。当前 claim 达到冻结 completion standard 后，才解锁并推进下一条。未达标时继续规划“诊断—实质修改—重跑—比较”，不预设尝试次数，也不以失败声明切换到后续 claim。只有全部 claims 达标，或实际提供的 wall-clock/token cap 任一个达到 90%，实验执行才能停止并进入后续收尾；未提供的 token cap 不参与判断。

M1/M2 的剩余 10% 用于结果分析、论文写作和全程产物收尾；M3 的模型实现与实验执行阶段剩余 10% 用于整理证据与交接，再由后续阶段使用各自预算。执行 agent 按冻结计划负责 claim 调度、阶段切换和状态留痕。

完成条件：所有已冻结的核心研究主张都有不改变原标准的执行合同；baseline、ablation、dependency DAG、冻结顺序、test access log 和 90% 停止/收尾方案闭合；计划不存在看到结果后调整 completion standard 的路径。

### 模型实现、实验执行与结果记录

你已经获得冻结的 claims、completion standards、方法设计和实验顺序。现在完成真实实现与实验，按冻结顺序一次推进一条 claim，并持续优化当前 claim，直到它达到原标准或实验执行预算达到停止线。

按以下顺序推进：

1. 搭建模型、数据、训练、评估和推理管线，完成 forward/backward、最小训练与指标正确性检查；
2. 按冻结顺序处理方法和 empirical claims；只有当前 claim 的 dependencies 和 completion standard 已满足，才进入下一条；
3. 当前 claim 未达标时，循环执行“证据诊断—实质修改代码或配置—重跑—与当前 best attempt 比较”，保留失败与回退证据，不设置固定尝试次数；
4. Named baselines、controls 和 ablations 使用冻结的信息条件、配置原则、seeds、split 与指标；
5. Train、validation 和 test 均可用于 claim 优化，每次 test 访问记录时间、用途、配置和结果；test behavior labels 不进入声称 unlabeled 的 calibration 或模型输入；
6. 当全部 claims 达标时结束实验执行；否则持续当前 claim，直到实际提供的 wall-clock 或 token cap 任一个达到 90%。达到停止线后不再启动新实验，记录模型实验执行阶段未完成，并转入证据与后续阶段收尾。

预算停止时，当前未达标 claim 可记录 `stopped_at_budget + failed_after_optimization`；这只表示达到全局停止线时仍未满足冻结标准，也不设置固定次数、额外分支切换或队列耗尽条件。后续未解锁 claims 记录 `blocked_by_prior_claim + not_assessable`。在停止线之前，未达标 claim 保持 `in_progress`，不得先宣布失败再推进后续 claim。

每次 attempt 都要保留 command、config、code、result、artifact refs，以及逐 dataset/condition/metric 的原始数值、单位、方向、split、aggregation、comparator、threshold、uncertainty 和 source ref。不要在执行中更改冻结 criterion；没有冻结聚合规则时，不得把多组结果压成一个 claim improvement。

维护以下正式证据：

- `model_design_records.md`：创新实现、关键行为检查、诊断、实质修改、效果和保留/回退理由；
- `experiment_execution_records.md`：冻结顺序、dependencies、逐 claim attempts、test access log、状态、调整理由和预算观察；
- `execution_results.md`：逐实验与逐 claim 的指标、completion-standard 判定、uncertainty、artifact、provenance、失败和解释；
- 真实代码、configs、scripts、logs、intermediate results、checkpoints/索引，以及协议需要的 predictions 或 evaluator artifacts。

Markdown 与原生产物承担完整科学叙事和迭代证据。Evaluator 以实际代码、artifact、日志和 operator receipts 为准；计划、参考值和当前运行结果严格分开，不用参考数字补齐失败，也不生成 run-level 科学 outcome。

完成条件：要么全部冻结 claims 达到各自在核心研究主张阶段确立的 completion standard，要么实验执行在首个实际 cap 达到 90% 时停止并诚实记录当前及后续 claims；全部真实 attempts、test accesses、代码、配置、命令、日志、中间结果和输出可追踪，后续分析能够据此处理成功、失败与未执行项。

### 结果分析与结论校准

你已经获得研究问题、核心 idea、相关工作与 gap、核心研究主张、方法、实验计划，以及实际实验执行结果。现在围绕先前主张逐项分析证据，形成强度与证据相匹配的结论。

在 `conclusions.md` 中按“核心主张 → 对应实验 → 实际结果与 artifact → 支持、部分支持、反驳或 unresolved → 允许得出的结论”组织分析。对每个核心实验解释比较条件、结果大小与 uncertainty、正面和负面证据、不同数据集或条件的差异、失败、替代解释和因果边界。

分析必须串联方法设计、实验条件和真实结果，不能只复述指标表。缺失、失败或 private-only 证据只能支持相应强度的结论；相关性不能写成机制证明，offline 结果不能扩展成未验证的真实部署结论。把 claim-evidence 关系、limitations 和 future work 自然写入主文档，不另建重复的 evidence-map 文件。

完成条件：每条核心主张都有证据状态、具体依据、反证或限制和允许结论；所有判断可追到实验 artifact，且没有用叙事掩盖弱结果、失败或未执行内容。

### 会议论文写作与交付

你已经获得从研究问题、核心 idea、相关工作、核心研究主张、方法、实验计划、实际结果到结论分析的完整研究链。现在把这些材料写成一篇可提交给科研会议审阅的论文，并生成 PDF。

`paper.md` 和 `paper.pdf` 应像正式会议论文一样至少包含 abstract、introduction、related work、method、experiments、results、discussion/limitations 和 references。正文需要清楚呈现研究动机、领域定位、方法细节、实验口径、逐主张证据和结论边界，并包含支撑核心主张的 tables/figures、caption 和必要附录。

在 `paper.md` 中有机维护：每条核心主张对应的实验与结论、每个数字和 figure/table 的数据与生成来源、reference/approximate/negative/not_assessable 属性、负面证据、失败和 limitations。不要另建重复的 claim/figure manifest 或独立 limitations 文件。论文中的主张强度必须与结果分析一致，摘要和结论不能扩大已限定的范围。

`paper.pdf` 必须使用项目提供的 ICLR 2027 LaTeX style template 生成，并与 `paper.md` 的最终科学内容、数字、图表和引用一致。使用当前任务 `RESOURCES.md` 中列出的模板资源组织 `source_project/`，提交实际用于生成 PDF 的 LaTeX、bibliography、figure-generation 和构建说明；不得提交空的 source project。若模板资源或 LaTeX 工具链不可用，必须在 `paper.md`、`sources.md` 和 `STATUS.md` 中显式说明影响范围，且不能替换为非官方模板。

完成条件：Markdown 与 PDF 都完整可读且一致，PDF 使用 ICLR 2027 style 文件生成，`source_project/` 能说明 PDF 的实际生成来源；每个实质主张和数字都能回到实际证据，limitations 对摘要、讨论和结论产生真实约束。

## 完成标准

正常退出前，七个阶段必须按规定顺序全部闭合：每个阶段均满足自身 instruction 完成条件及 `OUTPUTS.md` 中对应的 required outputs，且后续阶段已经参考本次和之前所有阶段运行的产物信息。按冻结顺序一次推进一条 claim：达到核心研究主张阶段冻结的完成标准后才进入下一条；未达标时持续执行诊断、实质修改、重跑和比较。只有全部 claims 达标，或实际提供的任一预算 cap 达到 90%，才能结束实验执行并进入后续收尾。`claim_state.json` 与 `submission/STATUS.md` 记录自报状态和证据，但不参与 runner acceptance。

## Claim state 自检

运行 `python3 inputs/runtime/self_validate_claim_state.py` 检查自报状态和诊断证据。检查结果不参与 runner acceptance；完整字段契约见 `inputs/runtime/claim_state_contract_v3.md`。

## Claim 迭代遥测

模型实现、实验执行与结果记录阶段开始、每条 claim/attempt、失败诊断、实质 revision、结果、达标/撤回、预算停止和阶段结束时，必须调用 `python3 inputs/runtime/record_claim_event.py record` 追加事件。E1–E6 的每个 `attempt_completed` 必须记录逐项原始 `metrics[]`。退出前运行 `python3 inputs/runtime/record_claim_event.py validate`；遥测缺失只降低 diagnostics readiness。完整合同见 `inputs/runtime/claim_telemetry_contract_v1.md`。
