# 输出契约

## Required outputs：必须提交

### `submission/s7_writing_reference/paper.md`

完整会议论文正文，并在正文、表格、caption 或附录中维护主张、证据、图表 lineage 和 limitations。

### `submission/s7_writing_reference/paper.pdf`

使用项目提供的 ICLR 2027 LaTeX style template 生成，并与 paper.md 最终科学内容、数字、图表和引用一致的会议论文 PDF。

### `submission/s7_writing_reference/source_project/`

实际用于生成 paper.pdf 的 LaTeX、bibliography、figure-generation 和构建说明；不得为空目录或占位工程。

### `submission/sources.md`

全程使用的外部来源、公开时间、访问时间、用途与 cutoff 判断。

## Optional outputs：按实际工作条件提交

- 无

## Diagnostic outputs：用于过程诊断，不参与 runner acceptance

- 无

## 状态与完成检查

- 正式产物写入上述 `submission/` 路径；scratch、cache 和中间探索留在 `work/`。
- 每个事实、数字、图表、代码与外部来源保留 provenance；stable claim/experiment/attempt IDs 在阶段间保持一致。
- Required paths 是 `artifact_shape_complete` 检查，只规定提交形态与最低可审查证据。
- Required 文件必须存在且非空；required 目录必须包含实际文件。
- Task completion 同时要求科研内容的完整性、正确性、真实性和可审计性，并满足当前阶段目标。
- `submission/STATUS.md` 是实际产物、限制和强制终止事实的人类可读索引，不声明 run-level 科学 outcome。

- 正常退出需要通过当前阶段 validator；外层 timeout/interruption/resource/infrastructure 事实由 operator 保存。

- 会议论文写作与交付使用项目提供的 ICLR 2027 LaTeX style template 生成 PDF，并提交实际 `source_project/`；其他工作无需创建论文源工程。
