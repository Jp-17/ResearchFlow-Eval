# ARIS and Orchestra

Integration guide for `codex/wp4-skills`.

## Sources

| System | Upstream | Commit | License |
| --- | --- | --- | --- |
| ARIS | [Repository](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) | `94d8093ed21d20a790830318190095b9f5036ce8` | MIT |
| Orchestra | [Repository](https://github.com/Orchestra-Research/AI-Research-SKILLs) | `773a52944ba4747a18bd4ae9ade53fff041adcbc` | MIT |

`third_party/` contains pinned source, skill manifests, and original MIT licenses. Source admission checks file hashes and dependency closure.

## Build and run

Complete the [common setup](../../README.md#setup), then build a skill-conditioned workspace:

```bash
# ARIS on SPINT
python -m runtime.build_agent_space \
  --task-package .local/tasks/spint --mode M1 \
  --skill-condition wp4-aris-native-codex-v2 \
  --skill-condition-registry runtime/skill_conditions.yaml \
  --run-id aris-spint-001 --run-root /absolute/path/to/runs

# ARIS on FITS
python -m runtime.build_agent_space \
  --task-package .local/tasks/fits --mode M1 \
  --skill-condition t-aris-native-sol-high-v1 \
  --skill-condition-registry runtime/skill_conditions_fits.yaml \
  --run-id aris-fits-001 --run-root /absolute/path/to/runs
```

| Task | ARIS condition | Orchestra condition | Model |
| --- | --- | --- | --- |
| SPINT | `wp4-aris-native-codex-v2` | `wp4-orchestra-native-codex-v3` | GPT-5.5/high |
| FITS | `t-aris-native-sol-high-v1` | `t-orchestra-native-sol-high-v1` | GPT-5.6 Sol/high |

The SPINT registry also includes `wp4-aris-native-claude-v2` and `wp4-orchestra-native-claude-v3`. Use their declared Claude model conditions.

Launch with `runtime.run_agent` using the matching harness, model, and task budget. Build receipts record skill availability, while run traces establish actual use. Scoring assets match `main`.

## Validation

All four Codex conditions passed offline build and source-admission checks. Research execution and paid evaluation remain untested.
