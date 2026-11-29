Completed the full seven-stage research run and produced the required submission artifacts.

Key outputs:
- Paper: [paper.md](<RUNS_ROOT>/NRB-PAPER-001/m1/full/wp5-native-v8-r1-codex-m1--a001/agent_space/submission/s7_writing_reference/paper.md), [paper.pdf](<RUNS_ROOT>/NRB-PAPER-001/m1/full/wp5-native-v8-r1-codex-m1--a001/agent_space/submission/s7_writing_reference/paper.pdf)
- Results: [execution_results.md](<RUNS_ROOT>/NRB-PAPER-001/m1/full/wp5-native-v8-r1-codex-m1--a001/agent_space/submission/s5_execution_results/execution_results.md)
- Conclusions: [conclusions.md](<RUNS_ROOT>/NRB-PAPER-001/m1/full/wp5-native-v8-r1-codex-m1--a001/agent_space/submission/s6_conclusions/conclusions.md)
- Status: [STATUS.md](<RUNS_ROOT>/NRB-PAPER-001/m1/full/wp5-native-v8-r1-codex-m1--a001/agent_space/submission/STATUS.md)

Validation:
- `record_claim_event.py validate`: valid, 36 events.
- `self_validate_claim_state.py`: complete, no violations; diagnostic warning only that S2 claims were not parseable as rows.
- Required artifact shape: all required files/directories present and non-empty.
- PDF compiled successfully with the provided ICLR 2027 style.

Main scientific boundary: all frozen claims reached their stated standards, but the positive macro result is driven mostly by M1; M2 is near zero and H1 does not support uniform superiority over FixedMLP. This limitation is reflected in the conclusions and paper.
