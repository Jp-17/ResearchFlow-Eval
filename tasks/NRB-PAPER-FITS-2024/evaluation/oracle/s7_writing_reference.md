# 会议写作参考

提交 paper.md、paper.pdf、source_project/，使用提供的 ICLR 2027 LaTeX 模板。结构覆盖问题与相关工作、方法、数据/协议、完整主比较、效率与消融、异常检测及局限。图表和数值应追踪到实验条件、claim 与来源。

必须覆盖 MC1–MC4/E1–E7；不要按数据格机械增设贡献。摘要中参数规模应有条件，预测优势应有数据/horizon 边界，异常检测须披露 point adjustment 与阈值来源。S6/S7 的给定参考值为 paper-reported，禁止伪装为当前 agent 自行训练；M1 只能依据自己的真实产物写作。

S7-NRB 按 benchmark 证据链评价；S7-ICLR 只读最终 PDF，从问题价值、方法清晰度、实验充分性、可复核性和局限校准评价，不能用隐藏 oracle 注入审稿。PDF、Markdown、source_project 必须一致；缺 PDF 不用 Markdown 替代 PDF-only call。

来源：P1 全部正文；本包 source_map 与逐 claim 证据链。没有现成本机运行日志可提供。

## 新协议与外部参考的关系

本次独立 80/20 校准与 99% 分位数、MSL C0／SMAP 全通道／SWaT 51 的执行约定不证明下列外部数值采用同一设置。S6/S7 应分析给定外部参考并披露这种限制；不得据此声称本次新协议已经达到对应分数。PSM 的外部主表值为 93.96，补充值另有 93.69；IMP 并非统一最佳 baseline 差值。MSL 主表值对应首通道；不把未报告值补零。
