"""Validate active claim-assessment states while allowing historical telemetry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evaluator.diagnostics import validate_handoff as _validate_frozen_handoff


def validate_handoff(bundle: Path, expected_contract_hash: str) -> dict[str, Any]:
    """Validate a handoff while ignoring state words in historical source telemetry."""
    result = _validate_frozen_handoff(bundle, expected_contract_hash)
    diagnostic = json.loads(
        (bundle / "iteration_diagnostics.json").read_text(encoding="utf-8")
    )
    assessments = [
        row for row in diagnostic.get("claim_assessments", []) if isinstance(row, dict)
    ]
    active_unresolved = any(
        row.get("criterion_status") == "unresolved" for row in assessments
    )
    active_fully_closed = "fully_closed" in diagnostic or any(
        "fully_closed" in row for row in assessments
    )
    errors = list(result.get("errors", []))
    if not active_unresolved:
        errors = [error for error in errors if error != "active_unresolved_forbidden"]
    if not active_fully_closed:
        errors = [error for error in errors if error != "active_fully_closed_forbidden"]
    return {**result, "accepted": not errors, "errors": errors}
