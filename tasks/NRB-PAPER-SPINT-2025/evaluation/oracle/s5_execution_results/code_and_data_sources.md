# S5 code and data sources

> 当前执行边界：`local_split` 只使用公开数据与本地训练/评估环境。下文 EvalAI/Docker locator 是 paper/source audit 与未来 `falcon_private` condition 的 hidden reference，不是当前 agent input、required artifact 或 completion gate。

本文件记录 builder/evaluator 侧的执行来源与边界。它不是未来 S5 agent 的可见 source pack。

## 1. Official source lock

- Repository：`https://github.com/shlizee/SPINT`
- Branch at audit：`main`
- Commit：`c1784d0f770e6df672af3cfa7391423b5e5884be`
- Commit timestamp：`2026-05-22T16:10:57-07:00`
- Commit subject：`Initial public release`
- Repository license：BSD 3-Clause；本轮 `LICENSE` SHA-256 为 `23d624b39f3a001136782a647d204f7ee3b129de122245e760823b8ffa6dd795`
- Acknowledged third-party boundaries：`third_party/falcon_challenge/` 基于 FALCON challenge（MIT）；`third_party/catalyst/` 来自 Catalyst v21.5（Apache-2.0）；repo scaffold 基于 lightning-hydra-template（MIT）。

该 commit 晚于知识 cutoff `2025-07-11`，只供 WP1 builder/evaluator 取证。后续 agent 既不能读取本 lock，也不能通过网络访问该 official repo。

## 2. Model and training locators

| 路径 | 作用 |
|---|---|
| `src/models/components/spint.py` | `SpintModel`、Neural ID、dynamic dropout、cross-attention、behavior query/output |
| `src/models/falcon_module.py` | Lightning training/validation/test、loss、held-in/held-out R2 aggregation |
| `src/data/falcon_datamodule.py` | FALCON NWB 载入、session split、calibration trial feature、window sampler |
| `configs/data/falcon_m1.yaml` | M1：window 100、10 calibration trials 等 |
| `configs/data/falcon_m2.yaml` | M2：window 50、33 calibration trials 等 |
| `configs/data/falcon_h1.yaml` | H1：window 700、2 calibration trials 等 |
| `configs/model/falcon_{m1,m2,h1}.yaml` | task-specific model 与 optimizer 参数 |
| `src/train.py` | `python src/train.py data=falcon_<task> model=falcon_<task>` 入口 |

### 2.1 S3 模型架构搭建的 implementation groundtruth

| S3 机制 | official locator | evaluator 应核对的行为 |
|---|---|---|
| Cross-attention block | `src/models/components/spint.py:CrossAttentionLayer`、`MultiLayerCrossAttention` | behavior queries 作 query；unit representations 同时作 key/value；pre-LN、residual、FFN |
| 完整模型与 behavior queries | `src/models/components/spint.py:SpintModel` | variable `N` input、unit-wise read-in、identity addition、cross-attention、behavior output |
| Neural ID inference | `SpintModel.forward` 中 calibration feature → shared trial MLP/mean pooling/ID projection 路径 | calibration trial order invariance、unit-wise sharing、输出维度与 window 对齐 |
| Dynamic channel dropout | `SpintModel.forward` 的 `random.uniform(low,high)` 与 population mask | training only；同一 unit 的完整 temporal window 同步 mask；`[0,1]` 配置 |
| Loss/metric wrapper | `src/models/falcon_module.py:FalconLitModule` | MSE training、per-session variance-weighted R2、held-in/held-out 分开聚合、behavior scaling |

以上是 hidden evaluator reference；agent 可以采用不同代码组织和命名，只要行为与接口语义一致。

### 2.2 S4 实验执行的 official-code groundtruth

| 执行部分 | official locator | 覆盖内容 |
|---|---|---|
| 数据处理/split/window | `src/data/falcon_datamodule.py:FalconDataset`、`FalconDataModule` | NWB load、eval mask、`W-1` zero-pad、last-step selection、calibration trial sampling/interpolation、session batch |
| 训练入口 | `src/train.py:train/main` + `configs/train.yaml` | Hydra instantiate、seed、trainer、logging、checkpoint lifecycle |
| task/model config | `configs/data/falcon_{m1,m2,h1}.yaml`、`configs/model/falcon_{m1,m2,h1}.yaml` | window、shot、interpolation、hidden dim、LR、dropout、behavior scaling |
| local evaluation | `src/eval.py`、`FalconLitModule.test_*` | checkpoint evaluation 与 held-in/held-out R2 aggregation |
| decoder packaging | `third_party/falcon_challenge/spint_decoder.py` | 从 checkpoint/config 读取 calibration NWB、插值、生成 FALCON `BCIDecoder` artifact |
| remote handoff | `third_party/falcon_challenge/spint_sample.py`、`spint_sample.Dockerfile` | task/phase runner 与 EvalAI image entry |

固定 commit 中没有发现专门生成 Figure 3/4 或 Tables A3-A8 的独立 sweep/plot script。S4 已从 paper 冻结条件；WP2 若执行这些实验，应以显式 config matrix/analysis script 实现并记录为 agent-created artifact，不能声称它来自 official repo。

### 2.3 S5 结果整理 groundtruth

Official code 提供 per-session metric logging 与 decoder submission 路径，但没有完整 paper figure-table generation pipeline。S5 evaluator 因此分三层比较：

1. 模型代码是否满足 S3 mechanism fidelity；
2. experiment scripts/configs 是否逐项实现 S4 条件且产生真实 logs/intermediate/provenance；
3. metrics/figure tables 是否可从 per-session intermediate 或 remote receipt 回溯，且与 `results.md` 的 exact table values、visual range/order 和 claim direction 对齐。

## 3. Evaluation and submission locators

| 路径/入口 | 作用 | 边界 |
|---|---|---|
| `third_party/falcon_challenge/spint_decoder.py` | 把 checkpoint 和 calibration data 打包为 decoder pickle | 需要记录 checkpoint/config/calibration provenance |
| `third_party/falcon_challenge/spint_sample.py` | local/minival evaluation 与 EvalAI submission sample | local minival 不等于 private held-out score |
| `https://eval.ai/web/challenges/challenge-page/2319/evaluation` | FALCON private evaluation | 账号/team/challenge participation 已只读验证；真实 submission 留给 WP2 |
| `https://github.com/snel-repo/falcon-challenge` | upstream challenge implementation | WP1 固定 audit commit `770c9b...` 与 SPINT 指定的 `falcon-challenge==1.0.2`；用户接受该固定信息源，不要求继续还原 paper-era upstream state |

## 4. Raw data locators

| task | DANDI | 本轮 lock | 本地 canonical path |
|---|---|---|---|
| M1 | `000941` | `0.241029.1405` | `data/spint/dandi/000941/` |
| M2 | `000953` | `draft` asset-level lock | `data/spint/dandi/000953/` |
| H1 | `000954` | `draft` asset-level lock | `data/spint/dandi/000954/` |

逐文件记录见 `tasks/NRB-PAPER-SPINT-2025/data/raw/dandi_assets.json`。本轮不运行 preprocessing、不派生 split、不下载 private labels。

## 5. WP2 execution environment lock

- 训练环境：`/root/autodl-tmp/envs/spint-wp1`；由既有 `benchmark-env` 隔离克隆后按 SPINT commit `c1784d0f...` 的 `environment.yaml` 对齐，官方文件 SHA-256 为 `ff88434c2def146ea56455f92ef2e802caed37864bccc7fc7db63f8965d5d780`。
- 官方 pip lock 共 110 条，当前 missing=`0`、mismatch=`0`；`pip check`、PyTorch CUDA tensor 和 M1/M2/H1 FALCON loader smoke 均通过。
- 实际 CPython 为 `3.10.19`，官方为 `3.10.15`；属于同一 3.10 ABI 的 patch-level deviation，必须在 run provenance 中保留，不能声称 byte-identical reproduction。
- EvalAI 环境：`/root/autodl-tmp/envs/evalai-falcon`，Python `3.8.20`、`evalai==1.3.18`；因 CLI 锁定旧版 `lxml/click` 而与训练环境隔离。
- 机器可读移交：`data/raw/environment/wp2_environment.json`；完整 `pip freeze` 与 Conda explicit 清单在同目录。凭据值不在这些文件中。
- 存储约束：`/root/miniconda3/envs` 是到 `/root/autodl-tmp/envs` 的软链接；上述两个 prefix 的 resolved path 与实际 payload 都位于 `/root/autodl-tmp/envs/`。

## 6. Official code 与 NRB 执行集成层边界

“NRB 执行集成层”是早期文档中 “NRB adapter” 的准确展开。它不是模型层或替代实现，而是 WP2/S5 按需提供的轻量脚本、配置和 manifest：

- Official boundary：paper method implementation、task configs、NWB loader、training loop、decoder packaging、FALCON local/EvalAI invocation。固定 commit `c1784d0f...` 已被接受为 WP1 builder/evaluator 信息源；除非发现与 paper 实质冲突，不再追索 paper-era exact state。
- NRB execution boundary：映射 canonical raw path、锁定环境/容器、执行 runtime visibility、记录 command/seed/runtime/hardware/hashes、封存 submission，并把 artifact 交给 evaluator/EvalAI。
- 禁止：把执行集成层做成隐藏的 paper-specific model implementation；复制 official 核心实现给 agent；把 local minival 当 private test；把 paper-reported number 当 agent 实际运行结果。

## 7. WP2/S5 执行期检查项（非 WP1 unresolved）

- M2/H1 没有 published DOI；用户已接受本轮 asset-level hash-frozen draft snapshot，WP2 必须使用该 manifest，不静默追随 draft。
- WP1 已固定 SPINT/FALCON source 与 Python 环境，不要求证明 paper-era exact environment；当前 WP2 记录实际 local environment、split/config/code/checkpoint/output hashes。
- 当前 WP2/S5 不执行 remote queue、Docker push、private evaluation 或 receipt；这些 locator 只供未来独立 `falcon_private` condition 重新 preflight。
