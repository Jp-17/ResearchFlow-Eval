#!/usr/bin/env python3
"""Run the exact claim-state validator materialized into an agent space."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    script = Path(__file__).resolve()
    runtime_input = script.parent
    agent_space = runtime_input.parents[1]
    sys.path.insert(0, str(runtime_input))
    from runtime.claim_validator import validate_claim_terminal

    contract = json.loads(
        (runtime_input / "claim_state_contract.json").read_text(encoding="utf-8")
    )
    result = validate_claim_terminal(agent_space, contract["build_contract"])
    result.pop("normalized_state", None)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
