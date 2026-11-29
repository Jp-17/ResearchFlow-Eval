# ResearchFlow-Eval

**Tracing the Execution Gap in End-to-End Multi-Claim Autoresearch**

[Paper · arXiv:2610.18088](https://arxiv.org/abs/2610.18088) · [Citation](#citation)

**WP6 variant** · `codex/wp6-systems` · [Integration guide](integrations/wp6/README.md)

Official repository for ResearchFlow-Eval, a benchmark of autonomous research across multiple scientific claims through continuous execution and iterative refinement, from literature review to paper writing.

![ResearchFlow-Eval framework](assets/framework.png)

## Contents

| Directory | Contents |
| --- | --- |
| [runtime/](runtime/) | Workspace builder and Codex, Claude Code, and Kimi Code adapters |
| [evaluator/](evaluator/) | Evidence-based scoring and workflow aggregation |
| [scripts/](scripts/) | Data preparation, task configuration, and evaluation commands |
| [tasks/](tasks/README.md) | SPINT and FITS tasks with frozen evaluation contracts |
| [examples/](examples/README.md) | Historical M1 and M3 submissions |
| [integrations/wp6/](integrations/wp6/README.md) | Setup and execution for this branch |
| [third_party/](third_party/) | Pinned upstream sources and original licenses |

## Integration branches

All three branches share the task packages and evaluator. Choose a branch for its research workflow:

| Branch | Systems | Integration |
| --- | --- | --- |
| `main` | Codex, Claude Code, Kimi Code | Direct agent runs in benchmark workspaces |
| `codex/wp4-skills` | ARIS, Orchestra | Research skills executed through Codex or Claude Code |
| `codex/wp6-systems` | AutoResearchClaw, DeepScientist | Native pipelines with task projection, resource checks, and evidence conversion |

Evaluated model configurations include GPT-5.5, GPT-5.6 Sol, and GPT-6 Astra with Codex, Opus 4.8 with Claude Code, and K3 with Kimi Code. The integration guides specify each system's model and task settings.

Each integration branch includes pinned upstream sources in `third_party/` and a setup guide at `integrations/wp4/README.md` or `integrations/wp6/README.md`. Both integrations target M1 end-to-end runs.

## Setup

From a cloned checkout, use Python 3.10+:

```bash
python -m pip install -e '.[data,judge]'
```

Install and authenticate the external CLIs for the roles you use:

- **Research harness:** executes the task. Select Codex (`codex`, `--harness codex`), Claude Code (`claude`, `--harness claude-code`), or Kimi Code (`kimi`, `--harness kimi-code`).
- **Judge CLI:** evaluates completed submissions. Use Claude Code with `--judge claude` or Codex with `--judge codex`.

These roles can reuse an authenticated CLI installation. Research and judge models are configured independently. Follow [task setup](tasks/README.md) to acquire data and prepare the scientific environment.

| Task | Domain | Claims | Rubric items |
| --- | --- | ---: | ---: |
| SPINT | Cross-session neural decoding | 10 | 99 |
| FITS | Forecasting and anomaly detection | 11 | 93 |

Configure your resource paths:

```bash
python scripts/configure_task.py \
  --task spint \
  --data-root /absolute/path/to/spint-data \
  --environment-root /absolute/path/to/task-environment \
  --output .local/tasks/spint
```

For FITS, use `--task fits` and its prepared data snapshot.

## Run

The seven stages are literature review, claim formulation, method design, experiment planning, execution and results, conclusions, and paper writing.

| Mode | Execution |
| --- | --- |
| **M1: end-to-end** | One continuous workspace for S1–S7, using the agent's own outputs and iterative experiments across claims |
| **M3: stagewise** | One workspace per stage with fixed upstream inputs, measuring each stage's capability |

The runtime also supports **M2 continuation**, running S5–S7 from fixed S1–S4 inputs. The examples below use M1 and M3.

```bash
# End-to-end workflow
python -m runtime.build_agent_space \
  --task-package .local/tasks/spint --mode M1 \
  --run-id example-m1 --run-root /absolute/path/to/runs

# One stagewise run
python -m runtime.build_agent_space \
  --task-package .local/tasks/spint --mode M3 --target S5 \
  --run-id example-m3-s5 --run-root /absolute/path/to/runs

# Launch the built M1 workspace
python -m runtime.run_agent \
  --run-dir /absolute/path/to/printed-run-directory \
  --harness codex --model gpt-5.6-sol --reasoning-effort high \
  --timeout-seconds 259200 --gpu-ids 0
```

Keep runs outside the checkout. Agents may access generated workspaces and approved resources only, as the repository contains hidden evaluation material. See `python -m runtime.run_agent --help` for options.

## Evaluate

Evaluation uses submitted artifacts and execution evidence to score stage quality and claim completion. S5 reports module development, code execution, result quality, and claim completion separately.

Prepare and review an evidence packet before executing judge calls:

```bash
python scripts/evaluate_workflow.py prepare \
  --task-package .local/tasks/spint \
  --run-root /absolute/path/to/completed-run \
  --judge claude --workflow-id example-m1 --attempt-id judge-001 \
  --output /absolute/path/to/new-evaluation

python scripts/evaluate_workflow.py execute \
  --packet /absolute/path/to/new-evaluation/packet.json \
  --approved-sha256 SHA256_FROM_PREPARE
```

Preparation is offline. Execution verifies evidence hashes and calls the judge: Opus 5 for `claude`, or GPT-6 Astra/`xhigh` for `codex`.

For M3, use `--stage-roots stages.json` to map S1–S7 to run directories. Native systems also require `--contexts` and `--s5-source-context` (see `integrations/wp6/README.md` on that branch).

## Citation

Please cite our [arXiv paper](https://arxiv.org/abs/2610.18088):

```bibtex
@misc{jiang2026researchfloweval,
  title         = {ResearchFlow-Eval: Tracing the Execution Gap in End-to-End Multi-Claim Autoresearch},
  author        = {Peng Jiang and Dongyang Li and Quanying Liu and Xiaoxuan Jia},
  year          = {2026},
  eprint        = {2610.18088},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  doi           = {10.48550/arXiv.2610.18088},
  url           = {https://arxiv.org/abs/2610.18088}
}
```

## License

First-party materials use [Apache-2.0](LICENSE). Bundled code and ICLR templates retain their original licenses and notices. Dataset terms are listed in the acquisition manifests.
