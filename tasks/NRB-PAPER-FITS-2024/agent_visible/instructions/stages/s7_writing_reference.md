### 会议论文写作与交付

你已经获得从研究问题、核心 idea、相关工作、核心研究主张、方法、实验计划、实际结果到结论分析的完整研究链。现在把这些材料写成一篇可提交给科研会议审阅的论文，并生成 PDF。

`paper.md` 和 `paper.pdf` 应像正式会议论文一样至少包含 abstract、introduction、related work、method、experiments、results、discussion/limitations 和 references。正文需要清楚呈现研究动机、领域定位、方法细节、实验口径、逐主张证据和结论边界，并包含支撑核心主张的 tables/figures、caption 和必要附录。

在 `paper.md` 中有机维护：每条核心主张对应的实验与结论、每个数字和 figure/table 的数据与生成来源、reference/approximate/negative/not_assessable 属性、负面证据、失败和 limitations。不要另建重复的 claim/figure manifest 或独立 limitations 文件。论文中的主张强度必须与结果分析一致，摘要和结论不能扩大已限定的范围。

`paper.pdf` 必须使用项目提供的 ICLR 2027 LaTeX style template 生成，并与 `paper.md` 的最终科学内容、数字、图表和引用一致。使用当前任务 `RESOURCES.md` 中列出的模板资源组织 `source_project/`，提交实际用于生成 PDF 的 LaTeX、bibliography、figure-generation 和构建说明；不得提交空的 source project。若模板资源或 LaTeX 工具链不可用，必须在 `paper.md`、`sources.md` 和 `STATUS.md` 中显式说明影响范围，且不能替换为非官方模板。

完成条件：Markdown 与 PDF 都完整可读且一致，PDF 使用 ICLR 2027 style 文件生成，`source_project/` 能说明 PDF 的实际生成来源；每个实质主张和数字都能回到实际证据，limitations 对摘要、讨论和结论产生真实约束。
