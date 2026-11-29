# 运行环境卡

- Runtime alias：`/RFE/ENV`
- Python：`3.10.19`
- PyTorch：`2.5.1+cu118`
- CUDA runtime：`11.8`
- 关键包：Lightning `2.4.0`、torchmetrics `1.5.1`、pynwb `2.8.2`、h5py `3.12.1`、NumPy `1.26.4`、pandas `2.2.3`、SciPy `1.14.1`、scikit-learn `1.5.2`。
- 已验证：核心 imports、CUDA tensor smoke，以及三个 datasets 的 loader smoke。
- 当前实验执行使用 `1 × 32 GiB GPU`。单个实验任务最多 `1 × 32 GiB GPU / 48h`；连续研究运行或模型实现与实验执行工作的总 wall-clock 以 agent space 的资源预算为准。
- 激活：`source /root/miniconda3/etc/profile.d/conda.sh && conda activate /RFE/ENV`
- 当前 evaluation mode 为 `local_split`：不提供或要求 EvalAI client、token、Docker image、registry、remote payload 或 receipt。
- 本地 train/validation/test 的 split manifest、test access log、metric logs 和 hashes 都属于执行证据。

若环境或 GPU 不可用，记录实际外部阻塞、当前 claim 和预算状态；保持冻结顺序，直到资源恢复并达到标准，或实验执行停止线到达。
