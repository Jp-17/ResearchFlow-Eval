# 实现与数据来源

P1：ICLR 正式版本，SHA256 `8f48dfdbb2bc4462a9c178f0eab16ed33fd1ccc51a8d3dd16232e1167588bee0`。
C1：`https://github.com/VEWOXIC/FITS`，固定 commit `d040bb015b6299da26d879b90dd19c80fb72c160`，Apache-2.0。方法：models/FITS.py、AD/FITS.py；预测数据：data_provider/data_loader.py、data_factory.py；异常：AD/data_loader.py、AD/solver_recon.py；配置：scripts/FITS/etth2_best.sh。README 标注测试 drop_last 修复；现版本已使用 False。

所有源码只用于 builder/evaluator 审计，本地 source lock 保存逐文件 hash。baseline 作者代码与论文数据入口从官方引用追踪；本轮没有运行或复现这些代码。AD 协议差异不能静默用当前代码覆盖正文。

数据实际状态见 data/raw/asset_manifest.json；payload 在仓库 data/nrb-task-t1，源码及 PDF 在独立隐藏 /root/autodl-tmp/NeuroResearchBench-private/c-T1/frozen_sources/fits-2024。两者不可作为同一个可见资源挂载。
