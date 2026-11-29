"""Load native evidence and adapt standard research runs for claim diagnostics."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .errors import ContractError
from .hashing import sha256_file
from .telemetry_diagnostics import diagnose_iterations


def _source_context_from_standard_adapter(
    run_root: Path, spec: dict[str, Any], source_evaluation_ids: list[str]
) -> dict[str, Any]:
    """Reuse telemetry extraction while applying the current claim-mapping validation separately."""
    with tempfile.TemporaryDirectory(prefix="nrb-diagnostic-standard-") as temporary:
        destination = diagnose_iterations(
            run_root=run_root,
            spec=spec,
            output_root=Path(temporary),
            source_evaluation_ids=source_evaluation_ids,
            judge=None,
        )
        telemetry_result = json.loads(
            (destination / "iteration_diagnostics.json").read_text(encoding="utf-8")
        )
    raw_ids = [
        str(row.get("attempt_id", ""))
        for row in telemetry_result["adjudicated_attempts"]
    ]
    duplicate_ids = {value for value in raw_ids if raw_ids.count(value) > 1}
    source_ids: dict[tuple[str, str], str] = {}
    attempts = []
    for index, row in enumerate(telemetry_result["adjudicated_attempts"], start=1):
        claim_id = str(row.get("claim_id", ""))
        native_id = str(row.get("attempt_id", ""))
        source_id = (
            f"{claim_id}::{native_id}" if native_id in duplicate_ids else native_id
        )
        source_ids[(claim_id, native_id)] = source_id
        attempts.append(
            {
                **row,
                "source_claim_id": claim_id,
                "source_attempt_id": source_id,
                "native_attempt_id": native_id,
                "ordinal": index,
            }
        )
    metrics = []
    for row in telemetry_result["metric_observations"]:
        claim_id = str(row.get("claim_id", ""))
        native_id = str(row.get("attempt_id", ""))
        source_id = source_ids.get((claim_id, native_id), native_id)
        metrics.append(
            {
                **row,
                "source_claim_id": claim_id,
                "source_attempt_id": source_id,
                "native_attempt_id": native_id,
            }
        )
    return {
        "adapter_id": "standard-native-harness-v5",
        "adapter_version": "5.0.1",
        "source_attempts": attempts,
        "metric_observations": metrics,
        "runtime_events": telemetry_result["runtime_events"],
        "source_evidence_hashes": telemetry_result["source_evidence_hashes"],
        "warnings": telemetry_result["warnings"],
    }


def _load_context(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(
        value.get("source_attempts"), list
    ):
        raise ContractError("diagnostics source context requires source_attempts[]")
    value.setdefault("metric_observations", [])
    value.setdefault("runtime_events", [])
    value.setdefault("source_evidence_hashes", {str(path): sha256_file(path)})
    value.setdefault("warnings", [])
    value.setdefault("adapter_id", "external-native-adapter-v5")
    value.setdefault("adapter_version", "5.0.0")
    return value
