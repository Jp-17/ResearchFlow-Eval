"""Execute frozen workflow calls and aggregate task-specific rubric scores."""

from __future__ import annotations

import json
from pathlib import Path

from evaluator.config import load_yaml
from evaluator.hashing import sha256_file, sha256_json
from evaluator.errors import ContractError
from evaluator.judge import ClaudeCLIJudge, JudgeCallResult, judgment_json_schema
from evaluator.judge_config import judge_attempt, validate_judge_config
from evaluator.claude_tool_transport import CONTRACT as TOOL_TRANSPORT
from evaluator.provider_auth import (
    claude_auth_contract,
    claude_environment,
    claude_effort_status,
)
from evaluator.diagnostic_judge import (
    DiagnosticClaudeJudge,
    _claude_cli_schema,
)
from evaluator.codex_judge import CodexCLIJudge
from evaluator.diagnostics import judge_manifest_from_context
from evaluator.workflow_scoring import (
    prepare_stage_calls,
    prepare_s5_claim_preflight,
    expected_s5_evaluation_id,
    finalize_s5_bridge,
    verify_s5_bridge,
    validate_exact_inventory,
)
from evaluator.runner import EvaluationRunner
from evaluator.resolver import DirectInputResolver, ManifestInputResolver
from evaluator.output import evaluation_id
from evaluator.workflow import aggregate_workflow_records
from evaluator.contracts import validate_judge_payload
from evaluator.claim_scoring import validate_claim_assessments, rubric_claim_ids

from evaluator.release_io import read, write, ref, now, retryable


def execute_call(packet, w, c, out, *, evaluation_assets):
    ASSETS = Path(evaluation_assets)
    path = out / c["call_key"].replace(":", "--")
    path.mkdir(parents=True, exist_ok=True)
    completed = path / "completed.json"
    if completed.exists():
        r = read(completed)
        validate_exact_inventory([r["response"], r["audit"]])
        if (
            "evidence_presentation" in c
            and r.get("request_sha256") != c["canonical_request_sha256"]
        ):
            raise ContractError("completed call configuration mismatch")
        return JudgeCallResult(read(r["response"]["path"]), read(r["audit"]["path"]))
    cfg = packet["judge_config"]
    validate_exact_inventory(c["exact_input_files"])
    request = {
        "manifest": c["request_manifest"],
        "expected_item_ids": c["expected_item_ids"],
        "allowed_input_files": [r["path"] for r in c["exact_input_files"]],
        "allowed_input_dirs": [],
        "exact_input_files": c["exact_input_files"],
        "working_directory": "/tmp",
        "exact_view_directory": str(path / "evidence-view"),
        "include_iteration_scoring": c["stage_id"] != "S5",
        "schema": c["schema"],
        "pdfs": c.get("pdfs", w["pdfs"]),
        "scoring_contract": c.get("scoring_contract"),
        **(
            {"evidence_presentation": c["evidence_presentation"]}
            if "evidence_presentation" in c
            else {}
        ),
    }
    for number in [1, 2]:
        attempt = path / f"attempt-{number}"
        if attempt.exists():
            error = attempt / "failure.json"
            if not error.exists():
                raise ContractError(
                    "uncertain previous provider invocation; explicit reconciliation required"
                )
            if not read(error)["retryable"] or number == 2:
                raise ContractError("previous call stopped; no retry available")
            continue
        request["transport_directory"] = str(attempt / "provider")
        if cfg.get("auth_contract"):
            request["provider_environment"] = claude_environment(cfg["auth_contract"])
        attempt.mkdir()
        write(
            attempt / "started.json",
            {
                "at": now(),
                "request_sha256": c["canonical_request_sha256"],
                "judge_config": cfg,
            },
        )
        try:
            effort_observation = None
            if cfg.get("auth_contract"):
                effort_observation = claude_effort_status(
                    packet["executable"]["path"],
                    request["provider_environment"],
                    attempt,
                )
                write(attempt / "effort-status.json", effort_observation)
            if cfg["transport"] == "codex_cli":
                result = CodexCLIJudge(
                    packet["executable"]["path"], cfg, attempt
                ).judge(request)
            elif c["call_id"] == "S5-claims-diagnostics-v6":
                payload, audit = DiagnosticClaudeJudge(
                    executable=packet["executable"]["path"],
                    timeout_seconds=cfg["timeout_seconds"],
                    max_budget_usd=cfg["max_budget_usd"],
                )(request)
                result = JudgeCallResult(payload, audit)
            else:
                result = ClaudeCLIJudge(
                    executable=packet["executable"]["path"],
                    requested_model="opus",
                    expected_model_id="claude-opus-5",
                    allowed_auxiliary_model_ids=load_yaml(
                        ASSETS / "scoring_profile.yaml"
                    )["judge"].get("provider_auxiliary_models", []),
                    timeout_seconds=cfg["timeout_seconds"],
                    max_budget_usd=cfg["max_budget_usd"],
                ).judge(request)
            if effort_observation:
                result.audit["effort_observation"] = effort_observation
            write(attempt / "response.json", result.payload)
            write(attempt / "audit.json", result.audit)
            import jsonschema

            jsonschema.validate(result.payload, c["schema"])
            rubric = read(
                ASSETS
                / "rubric"
                / __import__(
                    "evaluator.runner", fromlist=["RUBRIC_FILES"]
                ).RUBRIC_FILES[c["stage_id"]]
            )
            if c["call_id"] == "S5-claims-diagnostics-v6":
                assessments = validate_claim_assessments(
                    result.payload.get("claim_assessments"), rubric_claim_ids(rubric)
                )
                if any(
                    a["criterion_status"] == "evaluation_error" for a in assessments
                ):
                    raise ContractError("S5 evaluation_error blocks workflow")
            else:
                validate_judge_payload(result.payload, rubric, c["parent_ids"])
                from evaluator.workflow_scoring import _validate_gate_findings

                _validate_gate_findings(
                    result.payload.get("gate_findings", []),
                    read(ASSETS / "rubric/gates.json"),
                    {
                        leaf["item_id"]
                        for parent in rubric["parents"]
                        for leaf in parent["items"]
                    },
                )
            write(
                completed,
                {
                    "response": ref(attempt / "response.json"),
                    "audit": ref(attempt / "audit.json"),
                    "completed_at": now(),
                    "request_sha256": c["canonical_request_sha256"],
                },
            )
            return result
        except Exception as exc:
            retry = retryable(exc)
            write(
                attempt / "failure.json",
                {
                    "error": str(exc),
                    "type": type(exc).__name__,
                    "retryable": retry,
                    "at": now(),
                },
            )
            if not retry or number == 2:
                raise
    raise ContractError("retry exhausted")


class CachedJudge:
    def __init__(self, results):
        self.results = results

    def judge(self, request):
        return self.results[request["manifest"]["call_id"]]


def finalize(
    packet,
    w,
    results,
    out,
    *,
    task_package,
    evaluation_assets,
    resolver,
    expected_leaf_count,
    judgment_provenance=None,
    historical_gate_registry=None,
):
    TASK, ASSETS = Path(task_package), Path(evaluation_assets)
    cfg = packet["judge_config"]
    roots = {k: Path(v) for k, v in w["stage_roots"].items()}
    scores = {}
    for stage in ["S1", "S2", "S3", "S4", "S6", "S7"]:
        expected = out / "evaluation" / w["stage_evaluation_ids"][stage]
        if not expected.exists():
            expected = EvaluationRunner(resolver=resolver).evaluate_stage(
                task_package=TASK,
                evaluation_assets=ASSETS,
                run_root=roots[stage],
                stage_id=stage,
                judge=CachedJudge(results),
                attempt_id=w["attempt_id"],
                output_root=out,
                judge_config=cfg,
                judgment_provenance=(
                    [p for p in judgment_provenance if p["stage_id"] == stage]
                    if judgment_provenance is not None
                    else None
                ),
            )
        if read(expected / "score.json")["evaluation_status"] != "complete":
            raise ContractError("stage evaluation failed")
        scores[stage] = expected / "score.json"
    s5 = out / "evaluation" / w["stage_evaluation_ids"]["S5"]
    if not s5.exists():
        s5, diagnostic = finalize_s5_bridge(
            task_package=TASK,
            evaluation_assets=ASSETS,
            run_root=roots["S5"],
            attempt_id=w["attempt_id"],
            preflight_root=Path(w["s5_preflight_root"]),
            standard_payload=results["S5-standard"].payload,
            standard_audit=results["S5-standard"].audit,
            claim_payload=results["S5-claims-diagnostics-v6"].payload,
            claim_audit=results["S5-claims-diagnostics-v6"].audit,
            output_root=out,
            diagnostics_output_root=out / "diagnostics",
            judge_config=cfg,
            resolver=resolver,
            judgment_provenance=(
                [p for p in judgment_provenance if p["stage_id"] == "S5"]
                if judgment_provenance is not None
                else None
            ),
            historical_gate_registry=historical_gate_registry,
        )
    else:
        candidates = list((out / "diagnostics").glob("*/iteration_diagnostics.json"))
        if len(candidates) != 1:
            raise ContractError("ambiguous diagnostics on resume")
        diagnostic = candidates[0].parent
    scores["S5"] = s5 / "score.json"
    verified = verify_s5_bridge(
        score_path=scores["S5"],
        diagnostic_root=diagnostic,
        expected_run_id=roots["S5"].name,
    )
    if not verified["accepted"]:
        raise ContractError(str(verified))
    aggregate = aggregate_workflow_records(
        task_package=TASK,
        evaluation_assets=ASSETS,
        stage_score_paths=scores,
        output_root=out / "aggregate",
        workflow_id=w["key"],
        mode=w["mode"],
        topology="stagewise" if w["mode"] == "M3" else "end_to_end",
        attempt_id=w["attempt_id"],
        diagnostic_path=diagnostic / "iteration_diagnostics.json",
        judge_config=cfg,
    )
    score = read(aggregate / "score.json")
    if judgment_provenance is not None:
        score.update(
            judgment_origin="resumed_verified_calls",
            actual_judge_requests=judgment_provenance,
            mixed_request_conditions=any(
                p["action"] == "reuse" for p in judgment_provenance
            ),
        )
        # This new aggregate is not published/bound until the completion receipt below.
        (aggregate / "score.json").write_text(
            json.dumps(score, ensure_ascii=False, indent=2) + "\n"
        )
    if packet.get("execution_mode") == "offline_replay":
        score.update(judgment_origin="offline_replay", provider_calls_made=False)
        (aggregate / "score.json").write_text(
            json.dumps(score, ensure_ascii=False, indent=2) + "\n"
        )
    if score["coverage"]["leaf_count"] != expected_leaf_count:
        raise ContractError("incomplete declared task coverage")
    write(
        out / "completed.json",
        {
            "execution_mode": packet.get("execution_mode", "provider_execution"),
            "slot_id": w["slot_id"],
            "score": ref(aggregate / "score.json"),
            "diagnostic": ref(diagnostic / "iteration_diagnostics.json"),
            "verification": verified,
        },
    )
