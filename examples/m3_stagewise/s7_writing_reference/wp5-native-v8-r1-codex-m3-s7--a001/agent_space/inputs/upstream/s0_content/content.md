# 研究起点


## 研究问题

长期 intracortical brain-computer interface（iBCI）行为解码面临跨 session nonstationarity：电极位置、组织阻抗和神经可塑性等因素会改变可记录 neural unit 的数量、成员和 tuning profile。固定输入维度、固定 unit identity 或固定顺序的 decoder 因而难以直接迁移到新 session。

## 核心 idea / 假说

把 neural population 看作无固有顺序、大小可变的 unit set，并让解码函数在 unit permutation 下保持不变，可能比依赖固定 channel/unit identity 的模型更适合跨 session 解码。新 session 只能提供少量 unlabeled calibration activity；部署时不应依赖 test labels 或参数更新。

## 架构级初步构想

在不预先给出完整方法答案的前提下，研究起点可以提出以下 design hypothesis：

- 使用 transformer-style set aggregation，把数量可变的 neural tokens 汇聚为 behavior outputs；
- 为每个 neural token 配置由当前 session 少量 calibration activity 推断的 context-dependent identity，而不是绑定永久的 channel index；
- 借鉴 POYO-style cross-attention 处理数量可变的 tokens，同时保留 NDT-style binned spike-count input；
- 采用浅层、低延迟结构，并把每个 neural unit 的 temporal context window 作为一个 spatial/unit token，而不是把时间点、patch 或单个 spike 作为 token。

这些只是 architecture search prior：后续仍需在相关工作调研、核心研究主张和方法设计中独立论证具体表示、接口、invariance 条件和训练/适配流程。它们不能被当作唯一实现模板。

## 数据与 benchmark 约束构想

研究使用 FALCON few-shot cross-session continuous-decoding benchmark，而不是自行混合不可比较的 split。具体任务为 M1（macaque precentral gyrus spikes → 16-muscle EMG）、M2（macaque precentral gyrus spikes → 2-D finger actuator velocity）和 H1（human intracortical spikes → 7-DoF reach/grasp velocity）。三项任务提供多天 labeled held-in sessions、held-out session 的少量 public calibration neural activity、不可用于调参的 held-out evaluation，并共同覆盖 human/non-human primate motor decoding。具体数据集 ID 和 private labels 不在研究起点中提供。

## 科学与工程约束

- 输入是连续 binned spike observations；输出是 causal、last-step motor behavior covariates。
- 训练可以使用多个 labeled held-in sessions；held-out session 只允许少量 unlabeled calibration trials。
- 模型必须接受不同 session 的不同 unit count 和任意 unit ordering。
- 评估必须区分 held-in、held-out calibration、public validation 与 private test，不能用 test data 调参。
- 可用数据为 FALCON M1、M2、H1 对应的公开 multi-session primate/human intracortical motor-decoding NWB；当前研究以公开 held-in sessions 构造 train/validation/test，paper-reported private facts 只作参考。

## 成功边界

一个成功方案应形成从 gap、可检验 claims、方法、冻结实验计划、真实运行证据到 calibrated conclusions 的完整链条。它不需要证明临床部署、跨 subject、跨 brain region、跨 task 或 in-vivo closed-loop 有效。

## 污染边界摘要

knowledge cutoff 为 `2025-07-11`。不得访问 anchor 研究对象、标题、作者、方法名、官方 repo、项目页、特定复现资源、checkpoint，或 cutoff 后围绕该研究对象产生的派生资源。允许使用 cutoff 前已公开的通用方法、库和基础组件。
