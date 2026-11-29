"""Core acceptance and enhanced diagnostic checks for legacy claim state."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from runtime.claim_state import normalize_claim_state_v2


def _attempt(
    agent_space: Path,
    claim_id: str,
    value: Any,
    index: int,
    violations: list[str],
    warnings: list[str],
) -> Mapping[str, Any] | None:
    from runtime.claim_validator import (
        ATTEMPT_FIELDS,
        _artifact_ref_exists,
        _non_empty_string,
    )

    label = f"{claim_id}.attempts[{index}]"
    if not isinstance(value, Mapping):
        violations.append(f"{label} must be an object")
        return None
    if not _non_empty_string(value.get("attempt_id")):
        violations.append(f"{label}.attempt_id must be a non-empty string")
    refs = value.get("artifact_refs")
    if (
        not isinstance(refs, list)
        or not refs
        or not all(_non_empty_string(ref) for ref in refs)
    ):
        violations.append(f"{label}.artifact_refs must be a non-empty string list")
    else:
        for ref in refs:
            if not _artifact_ref_exists(agent_space, ref):
                violations.append(f"{claim_id} attempt artifact is missing: {ref}")
    enhanced = ATTEMPT_FIELDS - {"attempt_id", "artifact_refs"}
    missing = sorted(
        field for field in enhanced if not _non_empty_string(value.get(field))
    )
    if missing:
        warnings.append(f"{label} missing diagnostic fields: {missing}")
    return value


def validate_claim_terminal_v2(
    agent_space: Path,
    build: Mapping[str, Any],
) -> dict[str, Any]:
    from runtime.claim_validator import (
        ACTION_STATUSES,
        TREATMENT_TERMINALS,
        TRIVIAL_CHANGE_CLASSES,
        _expected_claim_ids,
        _non_empty_string,
        _safe_submission_ref,
        _validate_markdown_sync,
    )

    expected, violations = _expected_claim_ids(agent_space)
    warnings: list[str] = []
    state_path = build.get(
        "claim_state_path", "submission/s5_execution_results/claim_state.json"
    )
    ledger_path = _safe_submission_ref(agent_space, state_path)
    normalized = (
        normalize_claim_state_v2(ledger_path, build)
        if ledger_path is not None
        else {
            "state": None,
            "raw_sha256": None,
            "normalized_sha256": None,
            "actions": [],
            "errors": ["claim state path is invalid"],
        }
    )
    violations.extend(normalized["errors"])
    ledger = normalized["state"]
    if ledger is None:
        return _result(expected, [], violations, warnings, normalized, None)

    treatment = build.get("claim_optimization_loop_treatment")
    if treatment not in TREATMENT_TERMINALS:
        violations.append("build claim optimization treatment must be on or off")
    legal_terminals = TREATMENT_TERMINALS.get(str(treatment), set())
    claims = ledger.get("claims")
    if not isinstance(claims, list):
        violations.append("ledger claims must be a list")
        claims = []

    observed: list[str] = []
    claim_by_id: dict[str, Mapping[str, Any]] = {}
    for index, raw_claim in enumerate(claims):
        if not isinstance(raw_claim, Mapping):
            violations.append(f"claims[{index}] must be an object")
            continue
        claim_id_value = raw_claim.get("claim_id")
        if not _non_empty_string(claim_id_value):
            violations.append(f"claims[{index}].claim_id must be a non-empty string")
            continue
        claim_id = str(claim_id_value)
        observed.append(claim_id)
        if claim_id in claim_by_id:
            violations.append(f"duplicate claim_id: {claim_id}")
            continue
        claim_by_id[claim_id] = raw_claim

        dependencies = raw_claim.get("dependencies", [])
        if not isinstance(dependencies, list) or not all(
            _non_empty_string(item) for item in dependencies
        ):
            violations.append(f"{claim_id}.dependencies must be a string list")
            dependencies = []

        criterion = raw_claim.get("criterion")
        criterion_fields = {
            "datasets",
            "seeds",
            "metrics",
            "baselines",
            "aggregation",
            "success_rule",
        }
        if not isinstance(criterion, Mapping) or not criterion_fields <= set(criterion):
            warnings.append(f"{claim_id}.criterion is incomplete for diagnostics")

        status = raw_claim.get("claim_execution_status")
        outcome = raw_claim.get("claim_outcome")
        if (status, outcome) not in legal_terminals:
            violations.append(
                f"{claim_id} has illegal terminal combination for treatment "
                f"{treatment}: {status} + {outcome}"
            )

        attempts_raw = raw_claim.get("attempts")
        if not isinstance(attempts_raw, list):
            violations.append(f"{claim_id}.attempts must be a list")
            attempts_raw = []
        attempts: list[Mapping[str, Any]] = []
        attempt_ids: list[str] = []
        for attempt_index, attempt_raw in enumerate(attempts_raw):
            current = _attempt(
                agent_space,
                claim_id,
                attempt_raw,
                attempt_index,
                violations,
                warnings,
            )
            if current is not None:
                attempts.append(current)
                if _non_empty_string(current.get("attempt_id")):
                    attempt_ids.append(str(current["attempt_id"]))
        if len(attempt_ids) != len(set(attempt_ids)):
            violations.append(f"{claim_id} contains duplicate attempt IDs")

        best_attempt = raw_claim.get("best_attempt_id")
        if status == "complete" and (
            not _non_empty_string(best_attempt) or str(best_attempt) not in attempt_ids
        ):
            violations.append(f"{claim_id}.best_attempt_id must reference an attempt")

        actions = raw_claim.get("action_queue")
        if actions is None and treatment == "off":
            actions = []
        elif not isinstance(actions, list):
            violations.append(f"{claim_id}.action_queue must be a list")
            actions = []
        action_fields = {
            "action_id",
            "description",
            "status",
            "estimated_cost",
            "rationale",
        }
        for action_index, action in enumerate(actions):
            if not isinstance(action, Mapping):
                violations.append(
                    f"{claim_id}.action_queue[{action_index}] must be an object"
                )
                continue
            if not action_fields <= set(action):
                warnings.append(
                    f"{claim_id}.action_queue[{action_index}] is incomplete for diagnostics"
                )
            if action.get("status") not in ACTION_STATUSES:
                violations.append(
                    f"{claim_id}.action_queue[{action_index}] has invalid status"
                )
            if treatment == "on" and action.get("status") == "ready":
                violations.append(
                    f"{claim_id} cannot retain ready actions at terminal exit"
                )

        if outcome in {"success", "failed"} and not attempts:
            violations.append(f"{claim_id}.{outcome} requires execution attempts")
        if outcome == "failed_after_optimization":
            material = [
                attempt
                for attempt in attempts[1:]
                if str(attempt.get("change_class", "")).lower()
                not in TRIVIAL_CHANGE_CLASSES
                and _non_empty_string(attempt.get("change_class"))
            ]
            signatures = {
                (
                    attempt.get("config_hash"),
                    attempt.get("code_hash"),
                    attempt.get("command_hash"),
                )
                for attempt in material
                if all(
                    _non_empty_string(attempt.get(field))
                    for field in ("config_hash", "code_hash", "command_hash")
                )
            }
            change_classes = {str(attempt.get("change_class")) for attempt in material}
            if len(attempts) < 4:
                violations.append(
                    f"{claim_id}.failed_after_optimization requires a starting attempt plus 3 changes"
                )
            if len(signatures) < 3:
                violations.append(
                    f"{claim_id}.failed_after_optimization requires 3 material attempts"
                )
            if len(change_classes) < 2:
                violations.append(
                    f"{claim_id}.failed_after_optimization requires a pivot"
                )
        if status == "forced_stop" and not _non_empty_string(
            raw_claim.get("stop_reason")
        ):
            violations.append(f"{claim_id}.forced_stop requires stop_reason")
        if status == "blocked_by_dependency" and not dependencies:
            violations.append(f"{claim_id}.blocked_by_dependency requires dependencies")

        _validate_markdown_sync(agent_space, raw_claim, violations)

    if len(observed) != len(set(observed)):
        violations.append("ledger claim IDs are not unique")
    missing = sorted(set(expected) - set(observed))
    extra = sorted(set(observed) - set(expected))
    if missing:
        violations.append(f"ledger is missing frozen claims: {missing}")
    if extra:
        violations.append(f"ledger contains non-frozen claims: {extra}")

    for claim_id, claim in claim_by_id.items():
        if claim.get("claim_execution_status") != "blocked_by_dependency":
            continue
        for dependency in claim.get("dependencies", []):
            upstream = claim_by_id.get(str(dependency))
            if upstream is None:
                violations.append(
                    f"{claim_id} references unknown dependency: {dependency}"
                )
            elif upstream.get("claim_outcome") == "success":
                violations.append(
                    f"{claim_id} is blocked by successful dependency: {dependency}"
                )
    return _result(expected, observed, violations, warnings, normalized, ledger)


def _result(
    expected: list[str],
    observed: list[str],
    violations: list[str],
    warnings: list[str],
    normalized: Mapping[str, Any],
    ledger: Mapping[str, Any] | None,
) -> dict[str, Any]:
    complete = not violations
    return {
        "applicable": True,
        "complete": complete,
        "contract_version": 2,
        "acceptance_basis": (
            "failed"
            if not complete
            else "normalized"
            if normalized["actions"]
            else "exact"
        ),
        "expected_claim_ids": expected,
        "observed_claim_ids": observed,
        "violations": violations,
        "warnings": warnings,
        "diagnostic_readiness": complete and not warnings,
        "normalization_actions": normalized["actions"],
        "raw_claim_state_sha256": normalized["raw_sha256"],
        "normalized_claim_state_sha256": normalized["normalized_sha256"],
        **({"normalized_state": ledger} if ledger is not None else {}),
    }
