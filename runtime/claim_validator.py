"""Non-blocking diagnostic inspection of claim state."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping


CLAIM_ROW = re.compile(r"^\|\s*`?([A-Za-z][A-Za-z0-9_.-]*)`?\s*\|", re.MULTILINE)
CLAIM_TYPES = {"method", "empirical"}
EXECUTION_STATUSES = {
    "pending",
    "in_progress",
    "complete",
    "stopped_at_budget",
    "blocked_by_prior_claim",
}
OUTCOMES = {"success", "failed_after_optimization", "not_assessable"}
STAGE_STATUSES = {"all_claims_met", "stopped_at_90_percent", "in_progress"}


def _claim_source(agent_space: Path) -> Path | None:
    for path in (
        agent_space / "submission/s2_claims/claims.md",
        agent_space / "inputs/upstream/s2_claims/claims.md",
    ):
        if path.is_file() and path.stat().st_size:
            return path
    return None


def _expected_claim_ids(agent_space: Path) -> tuple[list[str], list[str]]:
    source = _claim_source(agent_space)
    if source is None:
        return [], ["S2 claims source is missing"]
    ids = [
        value
        for value in CLAIM_ROW.findall(source.read_text(encoding="utf-8"))
        if value != "ID"
    ]
    ids = list(dict.fromkeys(ids))
    return ids, ([] if ids else ["S2 claims source has no parseable claim rows"])


def _safe_ref(agent_space: Path, value: Any) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        return None
    if relative.parts[0] != "submission":
        return None
    candidate = (agent_space / relative).resolve()
    root = (agent_space / "submission").resolve()
    return candidate if candidate == root or root in candidate.parents else None


def _non_empty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def budget_stop_diagnostic(
    snapshot: Mapping[str, Any], stop_fraction: float = 0.9
) -> dict[str, Any]:
    """Diagnose the OR boundary across only actually supplied caps; never schedule work."""

    reached_by: list[str] = []
    available: list[str] = []
    unavailable: list[str] = []
    for name, cap_key, used_key in (
        ("wall_clock", "wall_clock_cap_seconds", "wall_clock_used_seconds"),
        ("token", "token_cap", "token_used"),
    ):
        cap = snapshot.get(cap_key)
        used = snapshot.get(used_key)
        if not isinstance(cap, (int, float)) or cap <= 0:
            unavailable.append(name)
            continue
        available.append(name)
        if not isinstance(used, (int, float)) or used < 0:
            unavailable.append(f"{name}_usage")
            continue
        if used >= cap * stop_fraction:
            reached_by.append(name)
    return {
        "stop_fraction": stop_fraction,
        "reached": bool(reached_by),
        "reached_by": reached_by,
        "available_caps": available,
        "unavailable": unavailable,
    }


def validate_claim_terminal(
    agent_space: Path, build: Mapping[str, Any]
) -> dict[str, Any]:
    """Inspect agent self-report without contributing to runner acceptance."""

    if "S5" not in build.get("active_stages", []):
        return {
            "applicable": False,
            "complete": True,
            "contract_version": 3,
            "acceptance_blocking": False,
            "diagnostic_readiness": False,
            "expected_claim_ids": [],
            "observed_claim_ids": [],
            "violations": [],
            "warnings": [],
        }

    expected, warnings = _expected_claim_ids(agent_space)
    violations: list[str] = []
    if build.get("claim_state_contract_version") != 3:
        raise ValueError("This release requires claim-state contract 3 for S5")

    state_path = build.get(
        "claim_state_path", "submission/s5_execution_results/claim_state.json"
    )
    ledger_path = _safe_ref(agent_space, state_path)
    raw_sha256 = None
    if ledger_path is not None and ledger_path.is_file():
        digest = hashlib.sha256()
        with ledger_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        raw_sha256 = digest.hexdigest()
    if ledger_path is None:
        violations.append("claim state path is invalid")
        ledger = None
    else:
        try:
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        except OSError as exc:
            violations.append(f"cannot read claim state: {exc}")
            ledger = None
        except json.JSONDecodeError as exc:
            violations.append(f"claim state is invalid JSON: {exc}")
            ledger = None
    if not isinstance(ledger, dict):
        if ledger is not None:
            violations.append("claim state root must be an object")
        return _result(expected, [], violations, warnings, None, raw_sha256)

    if ledger.get("schema_version") != 3:
        violations.append("schema_version must be 3")
    protocol_id = build.get("claim_execution_protocol_id")
    if ledger.get("protocol_id") != protocol_id:
        violations.append("protocol_id does not match build")

    stage = ledger.get("stage_execution")
    if not isinstance(stage, Mapping):
        violations.append("stage_execution must be an object")
        stage = {}
    stage_status = stage.get("status")
    if stage_status not in STAGE_STATUSES:
        violations.append("stage_execution.status is invalid")
    order = stage.get("ordered_claim_ids")
    if not isinstance(order, list) or not all(_non_empty(item) for item in order):
        violations.append("stage_execution.ordered_claim_ids must be a string list")
        order = []
    budget = stage.get("budget_snapshot")
    if not isinstance(budget, Mapping):
        warnings.append("stage_execution.budget_snapshot is missing")
    else:
        wall_cap = budget.get("wall_clock_cap_seconds")
        wall_used = budget.get("wall_clock_used_seconds")
        if not isinstance(wall_cap, (int, float)) or wall_cap <= 0:
            warnings.append("wall_clock_cap_seconds is unavailable")
        if wall_used is not None and (
            not isinstance(wall_used, (int, float)) or wall_used < 0
        ):
            violations.append("wall_clock_used_seconds must be non-negative or null")
        token_cap = budget.get("token_cap")
        token_used = budget.get("token_used")
        if token_cap is None and not _non_empty(
            budget.get("token_cap_unavailable_reason")
        ):
            warnings.append("null token_cap requires unavailable reason")
        if token_used is not None and (
            not isinstance(token_used, int) or token_used < 0
        ):
            violations.append("token_used must be a non-negative integer or null")

    claims = ledger.get("claims")
    if not isinstance(claims, list):
        violations.append("claims must be a list")
        claims = []
    observed: list[str] = []
    by_id: dict[str, Mapping[str, Any]] = {}
    for index, value in enumerate(claims):
        label = f"claims[{index}]"
        if not isinstance(value, Mapping):
            violations.append(f"{label} must be an object")
            continue
        claim_id = value.get("claim_id")
        if not _non_empty(claim_id):
            violations.append(f"{label}.claim_id must be a non-empty string")
            continue
        claim_id = str(claim_id)
        observed.append(claim_id)
        if claim_id in by_id:
            violations.append(f"duplicate claim_id: {claim_id}")
            continue
        by_id[claim_id] = value
        if value.get("claim_type") not in CLAIM_TYPES:
            violations.append(f"{claim_id}.claim_type is invalid")
        if value.get("order") != index + 1:
            warnings.append(f"{claim_id}.order does not match list position")
        dependencies = value.get("dependencies")
        if not isinstance(dependencies, list) or not all(
            _non_empty(item) for item in dependencies
        ):
            violations.append(f"{claim_id}.dependencies must be a string list")
            dependencies = []
        standard = value.get("completion_standard")
        if not isinstance(standard, Mapping):
            violations.append(f"{claim_id}.completion_standard must be an object")
        else:
            for field in ("criterion_ref", "criterion_version", "success_rule"):
                if not _non_empty(standard.get(field)):
                    violations.append(
                        f"{claim_id}.completion_standard.{field} is required"
                    )
        status = value.get("claim_execution_status")
        outcome = value.get("claim_outcome")
        if status not in EXECUTION_STATUSES:
            violations.append(f"{claim_id}.claim_execution_status is invalid")
        if outcome not in OUTCOMES:
            violations.append(f"{claim_id}.claim_outcome is invalid")
        if outcome == "failed_after_optimization" and status != "stopped_at_budget":
            violations.append(
                f"{claim_id}.failed_after_optimization requires stopped_at_budget"
            )
        if status == "blocked_by_prior_claim" and not dependencies:
            violations.append(
                f"{claim_id}.blocked_by_prior_claim requires dependencies"
            )
        attempts = value.get("attempts")
        if not isinstance(attempts, list):
            violations.append(f"{claim_id}.attempts must be a list")
            attempts = []
        attempt_ids: list[str] = []
        for attempt_index, attempt in enumerate(attempts):
            if not isinstance(attempt, Mapping):
                violations.append(
                    f"{claim_id}.attempts[{attempt_index}] must be an object"
                )
                continue
            attempt_id = attempt.get("attempt_id")
            if not _non_empty(attempt_id):
                violations.append(
                    f"{claim_id}.attempts[{attempt_index}].attempt_id is required"
                )
            else:
                attempt_ids.append(str(attempt_id))
            refs = attempt.get("artifact_refs")
            if not isinstance(refs, list):
                warnings.append(
                    f"{claim_id}.attempts[{attempt_index}].artifact_refs is missing"
                )
            else:
                for ref in refs:
                    path = _safe_ref(agent_space, ref)
                    if path is None or not path.exists():
                        warnings.append(
                            f"{claim_id} attempt artifact is unavailable: {ref}"
                        )
        if len(attempt_ids) != len(set(attempt_ids)):
            violations.append(f"{claim_id} contains duplicate attempt IDs")
        best = value.get("best_attempt_id")
        if best is not None and str(best) not in attempt_ids:
            violations.append(
                f"{claim_id}.best_attempt_id does not reference an attempt"
            )
        refs = value.get("markdown_refs")
        if not isinstance(refs, list) or not refs:
            warnings.append(f"{claim_id}.markdown_refs is missing")

    if order and order != observed:
        violations.append("ordered_claim_ids must match claims list order")
    if expected and expected != observed:
        missing = [item for item in expected if item not in observed]
        extra = [item for item in observed if item not in expected]
        if missing:
            warnings.append(f"claim state is missing S2 claims: {missing}")
        if extra:
            warnings.append(f"claim state contains claims not parsed from S2: {extra}")
    positions = {claim_id: index for index, claim_id in enumerate(observed)}
    for claim_id, claim in by_id.items():
        for dependency in claim.get("dependencies", []):
            if dependency not in positions:
                violations.append(
                    f"{claim_id} references unknown dependency: {dependency}"
                )
            elif positions[dependency] >= positions[claim_id]:
                violations.append(
                    f"{claim_id} dependency must precede it: {dependency}"
                )

    budget_diagnostic = (
        budget_stop_diagnostic(budget) if isinstance(budget, Mapping) else None
    )
    if (
        stage_status == "stopped_at_90_percent"
        and budget_diagnostic
        and not budget_diagnostic["reached"]
    ):
        warnings.append(
            "stage reports 90% stop but no supplied cap can be verified at 90%"
        )

    if stage_status == "all_claims_met" and any(
        claim.get("claim_execution_status") != "complete"
        or claim.get("claim_outcome") != "success"
        for claim in by_id.values()
    ):
        violations.append("all_claims_met requires complete + success for every claim")
    if stage_status == "stopped_at_90_percent" and not any(
        claim.get("claim_execution_status") == "stopped_at_budget"
        for claim in by_id.values()
    ):
        violations.append("stopped_at_90_percent requires a stopped_at_budget claim")

    result = _result(expected, observed, violations, warnings, ledger, raw_sha256)
    result["budget_diagnostic"] = budget_diagnostic
    return result


def _result(
    expected: list[str],
    observed: list[str],
    violations: list[str],
    warnings: list[str],
    ledger: Mapping[str, Any] | None,
    raw_sha256: str | None = None,
) -> dict[str, Any]:
    complete = not violations
    return {
        "applicable": True,
        "complete": complete,
        "contract_version": 3,
        "acceptance_blocking": False,
        "acceptance_basis": "diagnostic_only",
        "expected_claim_ids": expected,
        "observed_claim_ids": observed,
        "violations": violations,
        "warnings": warnings,
        "diagnostic_readiness": complete and not warnings,
        "raw_claim_state_sha256": raw_sha256,
        **({"normalized_state": dict(ledger)} if ledger is not None else {}),
    }
