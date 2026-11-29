"""Task-neutral validation for S5 claim terminal state."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping


CLAIM_HEADING = re.compile(
    r"^#{2,6}\s+`?([A-Za-z][A-Za-z0-9_.-]*)`?\s*[:：]",
    re.MULTILINE,
)
COMMON_TERMINALS = {
    ("complete", "success"),
    ("forced_stop", "not_assessable"),
    ("blocked_by_dependency", "not_assessable"),
}
TREATMENT_TERMINALS = {
    "on": COMMON_TERMINALS | {("complete", "failed_after_optimization")},
    "off": COMMON_TERMINALS | {("complete", "failed")},
}
ACTION_STATUSES = {"ready", "executed", "infeasible", "superseded"}
TRIVIAL_CHANGE_CLASSES = {
    "seed",
    "seed_change",
    "epoch",
    "epoch_tweak",
    "rerun",
    "unchanged_rerun",
    "same_config",
}
ATTEMPT_FIELDS = {
    "attempt_id",
    "hypothesis",
    "change_class",
    "config_hash",
    "code_hash",
    "command_hash",
    "started_at",
    "ended_at",
    "result_summary",
    "artifact_refs",
}


def _load_object(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        return None, f"cannot read ledger: {exc}"
    except json.JSONDecodeError as exc:
        return None, f"ledger is invalid JSON: {exc}"
    if not isinstance(payload, dict):
        return None, "ledger root must be an object"
    return payload, None


def _s4_plan(agent_space: Path) -> Path | None:
    candidates = (
        agent_space / "submission/s4_experiment_plan/experiment_plan.md",
        agent_space / "inputs/upstream/s4_experiment_plan/experiment_plan.md",
    )
    for candidate in candidates:
        if candidate.is_file() and candidate.stat().st_size:
            return candidate
    return None


def _expected_claim_ids(agent_space: Path) -> tuple[list[str], list[str]]:
    plan = _s4_plan(agent_space)
    if plan is None:
        return [], ["frozen S4 experiment plan is missing"]
    claim_ids = list(
        dict.fromkeys(CLAIM_HEADING.findall(plan.read_text(encoding="utf-8")))
    )
    if not claim_ids:
        return [], [
            "frozen S4 plan has no parseable per-claim headings; use '### <claim_id>：<title>'"
        ]
    return claim_ids, []


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_submission_ref(agent_space: Path, value: Any) -> Path | None:
    if not _non_empty_string(value):
        return None
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    if not relative.parts or relative.parts[0] != "submission":
        return None
    candidate = (agent_space / relative).resolve()
    submission = (agent_space / "submission").resolve()
    if submission != candidate and submission not in candidate.parents:
        return None
    return candidate


def _validate_attempt(
    claim_id: str,
    attempt: Any,
    index: int,
    violations: list[str],
) -> dict[str, Any] | None:
    label = f"{claim_id}.attempts[{index}]"
    if not isinstance(attempt, dict):
        violations.append(f"{label} must be an object")
        return None
    missing = ATTEMPT_FIELDS - set(attempt)
    if missing:
        violations.append(f"{label} missing fields: {sorted(missing)}")
    for field in ATTEMPT_FIELDS - {"artifact_refs"}:
        if field in attempt and not _non_empty_string(attempt[field]):
            violations.append(f"{label}.{field} must be a non-empty string")
    refs = attempt.get("artifact_refs")
    if (
        not isinstance(refs, list)
        or not refs
        or not all(_non_empty_string(ref) for ref in refs)
    ):
        violations.append(f"{label}.artifact_refs must be a non-empty string list")
    return attempt


def _artifact_ref_exists(agent_space: Path, value: Any) -> bool:
    path = _safe_submission_ref(agent_space, value)
    return (
        path is not None
        and path.exists()
        and (path.is_dir() or path.stat().st_size > 0)
    )


def _validate_markdown_sync(
    agent_space: Path,
    claim: Mapping[str, Any],
    violations: list[str],
) -> None:
    claim_id = str(claim.get("claim_id", ""))
    refs = claim.get("markdown_refs")
    if not isinstance(refs, list) or not refs:
        violations.append(f"{claim_id}.markdown_refs must be a non-empty list")
        return
    texts: list[str] = []
    for ref in refs:
        path = _safe_submission_ref(agent_space, ref)
        if path is None or not path.is_file() or not path.stat().st_size:
            violations.append(
                f"{claim_id}.markdown_refs contains invalid or missing path: {ref}"
            )
            continue
        texts.append(path.read_text(encoding="utf-8", errors="replace"))
    combined = "\n".join(texts)
    required_tokens = [
        claim_id,
        str(claim.get("claim_execution_status", "")),
        str(claim.get("claim_outcome", "")),
    ]
    required_tokens.extend(
        str(attempt.get("attempt_id", ""))
        for attempt in claim.get("attempts", [])
        if isinstance(attempt, Mapping)
    )
    best = claim.get("best_attempt_id")
    if best is not None:
        required_tokens.append(str(best))
    for token in required_tokens:
        if token and token not in combined:
            violations.append(
                f"{claim_id} token is not synchronized to markdown_refs: {token}"
            )

    status_path = agent_space / "submission/STATUS.md"
    if not status_path.is_file() or not status_path.stat().st_size:
        violations.append("submission/STATUS.md is missing or empty")
        return
    status_text = status_path.read_text(encoding="utf-8", errors="replace")
    for token in required_tokens[:3]:
        if token and token not in status_text:
            violations.append(
                f"{claim_id} token is not synchronized to STATUS.md: {token}"
            )


def _validate_claim_terminal_v1(
    agent_space: Path,
    build: Mapping[str, Any],
) -> dict[str, Any]:
    active_stages = build.get("active_stages", [])
    if "S5" not in active_stages:
        return {
            "applicable": False,
            "complete": True,
            "expected_claim_ids": [],
            "observed_claim_ids": [],
            "violations": [],
        }

    violations: list[str] = []
    expected, expected_violations = _expected_claim_ids(agent_space)
    violations.extend(expected_violations)

    state_path = build.get(
        "claim_state_path",
        "submission/s5_execution_results/claim_state.json",
    )
    ledger_path = _safe_submission_ref(agent_space, state_path)
    if ledger_path is None:
        violations.append("claim state path is invalid")
        ledger = None
    else:
        ledger, error = _load_object(ledger_path)
        if error:
            violations.append(error)

    if ledger is None:
        return {
            "applicable": True,
            "complete": False,
            "expected_claim_ids": expected,
            "observed_claim_ids": [],
            "violations": violations,
        }

    if ledger.get("evaluation_mode") != build.get("evaluation_mode"):
        violations.append("ledger evaluation_mode does not match build")
    treatment = build.get("claim_optimization_loop_treatment")
    if treatment not in TREATMENT_TERMINALS:
        violations.append("build claim optimization treatment must be on or off")
    if ledger.get("claim_optimization_treatment") != treatment:
        violations.append("ledger claim_optimization_treatment does not match build")
    legal_terminals = TREATMENT_TERMINALS.get(str(treatment), set())

    claims = ledger.get("claims")
    if not isinstance(claims, list):
        violations.append("ledger claims must be a list")
        claims = []

    observed: list[str] = []
    claim_by_id: dict[str, Mapping[str, Any]] = {}
    for index, raw_claim in enumerate(claims):
        if not isinstance(raw_claim, dict):
            violations.append(f"claims[{index}] must be an object")
            continue
        claim_id = raw_claim.get("claim_id")
        if not _non_empty_string(claim_id):
            violations.append(f"claims[{index}].claim_id must be a non-empty string")
            continue
        claim_id = str(claim_id)
        observed.append(claim_id)
        if claim_id in claim_by_id:
            violations.append(f"duplicate claim_id: {claim_id}")
            continue
        claim_by_id[claim_id] = raw_claim

        dependencies = raw_claim.get("dependencies")
        if not isinstance(dependencies, list) or not all(
            _non_empty_string(item) for item in dependencies
        ):
            violations.append(f"{claim_id}.dependencies must be a string list")
            dependencies = []
        criterion = raw_claim.get("criterion")
        criterion_fields = (
            "datasets",
            "seeds",
            "metrics",
            "baselines",
            "aggregation",
            "success_rule",
        )
        if not isinstance(criterion, dict) or not all(
            key in criterion for key in criterion_fields
        ):
            violations.append(f"{claim_id}.criterion is incomplete")
        else:
            for field in ("datasets", "seeds", "metrics", "baselines"):
                values = criterion[field]
                if not isinstance(values, list) or not values:
                    violations.append(
                        f"{claim_id}.criterion.{field} must be a non-empty list"
                    )
            for field in ("aggregation", "success_rule"):
                if not _non_empty_string(criterion[field]):
                    violations.append(
                        f"{claim_id}.criterion.{field} must be a non-empty string"
                    )

        status = raw_claim.get("claim_execution_status")
        outcome = raw_claim.get("claim_outcome")
        if (status, outcome) not in legal_terminals:
            violations.append(
                f"{claim_id} has illegal terminal combination for treatment {treatment}: {status} + {outcome}"
            )

        attempts_raw = raw_claim.get("attempts")
        if not isinstance(attempts_raw, list):
            violations.append(f"{claim_id}.attempts must be a list")
            attempts_raw = []
        attempts: list[Mapping[str, Any]] = []
        attempt_ids: list[str] = []
        for attempt_index, attempt_raw in enumerate(attempts_raw):
            attempt = _validate_attempt(
                claim_id, attempt_raw, attempt_index, violations
            )
            if attempt is not None:
                attempts.append(attempt)
                attempt_id = attempt.get("attempt_id")
                if _non_empty_string(attempt_id):
                    attempt_ids.append(str(attempt_id))
                refs = attempt.get("artifact_refs")
                if isinstance(refs, list):
                    for ref in refs:
                        if not _artifact_ref_exists(agent_space, ref):
                            violations.append(
                                f"{claim_id} attempt artifact is missing: {ref}"
                            )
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
            if not isinstance(action, dict):
                violations.append(
                    f"{claim_id}.action_queue[{action_index}] must be an object"
                )
                continue
            if not action_fields <= set(action):
                violations.append(
                    f"{claim_id}.action_queue[{action_index}] is incomplete"
                )
            if action.get("status") not in ACTION_STATUSES:
                violations.append(
                    f"{claim_id}.action_queue[{action_index}] has invalid status"
                )
            for field in ("action_id", "description", "rationale"):
                if field in action and not _non_empty_string(action[field]):
                    violations.append(
                        f"{claim_id}.action_queue[{action_index}].{field} is empty"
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
            ]
            signatures = {
                (
                    attempt.get("config_hash"),
                    attempt.get("code_hash"),
                    attempt.get("command_hash"),
                )
                for attempt in material
            }
            change_classes = {
                str(attempt.get("change_class", "")) for attempt in material
            }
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
    if set(expected) != set(observed):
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

    return {
        "applicable": True,
        "complete": not violations,
        "expected_claim_ids": expected,
        "observed_claim_ids": observed,
        "violations": violations,
    }


def validate_claim_terminal(
    agent_space: Path,
    build: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate S5 terminal state using the contract frozen into the build."""

    if build.get("claim_state_contract_version") == 3:
        from runtime.claim_validator_v3 import inspect_claim_state_v3

        return inspect_claim_state_v3(agent_space, build)
    if build.get("claim_state_contract_version") == 2:
        if "S5" not in build.get("active_stages", []):
            return {
                "applicable": False,
                "complete": True,
                "contract_version": 2,
                "acceptance_basis": "not_applicable",
                "expected_claim_ids": [],
                "observed_claim_ids": [],
                "violations": [],
                "warnings": [],
                "diagnostic_readiness": False,
            }
        from runtime.claim_validator_v2 import validate_claim_terminal_v2

        return validate_claim_terminal_v2(agent_space, build)
    return _validate_claim_terminal_v1(agent_space, build)
