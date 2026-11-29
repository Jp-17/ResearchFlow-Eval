#!/usr/bin/env python3
"""Materialize a completed diagnostic result and immutable handoff."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluator.diagnostics import export_handoff
from evaluator.diagnostic_handoff import validate_handoff
from evaluator.hashing import sha256_file, sha256_json


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def materialize_result(
    *,
    diagnostic_root: Path,
    provider_audit_root: Path,
    run_root: Path,
    source_branch: str,
    source_commit: str,
    host_label: str,
    handoff_output: Path,
    result_audit_path: Path,
) -> dict:
    diagnostic = _load(diagnostic_root / "iteration_diagnostics.json")
    score_path = diagnostic_root / "score_s5_v8.json"
    score = _load(score_path)
    call = _load(provider_audit_root / "call_completed.json")
    judge_audit = _load(diagnostic_root / "judge_audit.json")

    if diagnostic.get("diagnostic_status") != "complete":
        raise ValueError("diagnostics result is not complete")
    if score.get("evaluation_status") != "complete":
        raise ValueError("S5 score is not complete")
    if call.get("call_status") != "complete":
        raise ValueError("provider call is not complete")
    if call.get("iteration_diagnostics_sha256") != sha256_file(
        diagnostic_root / "iteration_diagnostics.json"
    ):
        raise ValueError("iteration diagnostics hash mismatch")
    if call.get("score_s5_v8_sha256") != sha256_file(score_path):
        raise ValueError("S5 score hash mismatch")
    if run_root.name != diagnostic.get("source_run_id"):
        raise ValueError("run root does not match source_run_id")
    if set(judge_audit.get("resolved_model_ids", [])) != {"claude-opus-5"}:
        raise ValueError("formal result must resolve only claude-opus-5")

    evaluation_id = (
        "spint-s5-v8--"
        + sha256_json(
            {
                "contract_hash": diagnostic["contract_hash"],
                "diagnostic_id": diagnostic["diagnostic_id"],
                "run_id": diagnostic["source_run_id"],
            }
        )[:16]
    )
    evaluation_root = run_root / "evaluation" / evaluation_id
    score_sha = sha256_file(score_path)
    source_ref = {
        "contract_hash": diagnostic["contract_hash"],
        "diagnostic_id": diagnostic["diagnostic_id"],
        "diagnostic_output_sha256": sha256_file(
            diagnostic_root / "iteration_diagnostics.json"
        ),
        "diagnostic_root": str(diagnostic_root.resolve()),
        "provider_call_completed_sha256": sha256_file(
            provider_audit_root / "call_completed.json"
        ),
        "source_run_id": diagnostic["source_run_id"],
    }
    evaluation_manifest = {
        "evaluation_id": evaluation_id,
        "evaluation_status": "complete",
        "profile_id": "spint-s5-v8",
        "stage_id": "S5",
        "source_run_id": diagnostic["source_run_id"],
        "contract_hash": diagnostic["contract_hash"],
        "score_sha256": score_sha,
    }
    if evaluation_root.exists():
        if sha256_file(evaluation_root / "score.json") != score_sha:
            raise ValueError("existing materialized score differs")
        if _load(evaluation_root / "source_diagnostic_ref.json") != source_ref:
            raise ValueError("existing source diagnostic ref differs")
        existing_manifest = _load(evaluation_root / "evaluation_manifest.json")
        expected_without_ref = dict(evaluation_manifest)
        existing_without_ref = dict(existing_manifest)
        existing_ref_sha = existing_without_ref.pop(
            "source_diagnostic_ref_sha256", None
        )
        if (
            existing_without_ref != expected_without_ref
            or existing_ref_sha
            != sha256_file(evaluation_root / "source_diagnostic_ref.json")
        ):
            raise ValueError("existing evaluation manifest differs")
        evaluation_manifest = existing_manifest
    else:
        evaluation_root.mkdir(parents=True)
        shutil.copyfile(score_path, evaluation_root / "score.json")
        if sha256_file(evaluation_root / "score.json") != score_sha:
            raise ValueError("materialized score bytes changed")
        _write(evaluation_root / "source_diagnostic_ref.json", source_ref)
        evaluation_manifest["source_diagnostic_ref_sha256"] = sha256_file(
            evaluation_root / "source_diagnostic_ref.json"
        )
        _write(evaluation_root / "evaluation_manifest.json", evaluation_manifest)

    if handoff_output.exists():
        bundle = handoff_output
        existing_handoff = _load(bundle / "handoff_manifest.json")
        expected_binding = {
            "source_branch": source_branch,
            "source_commit": source_commit,
            "host_label": host_label,
            "s5_evaluation_id": evaluation_id,
        }
        if any(
            existing_handoff.get(key) != value
            for key, value in expected_binding.items()
        ):
            raise ValueError("existing handoff source binding differs")
    else:
        bundle = export_handoff(
            diagnostic_root,
            source_branch=source_branch,
            source_commit=source_commit,
            host_label=host_label,
            s5_evaluation_id=evaluation_id,
            output_root=handoff_output,
        )
    checked = validate_handoff(bundle, diagnostic["contract_hash"])
    if not checked["accepted"]:
        raise ValueError(f"handoff validation failed: {checked['errors']}")
    handoff_manifest = _load(bundle / "handoff_manifest.json")

    result = {
        "call_completed_sha256": sha256_file(
            provider_audit_root / "call_completed.json"
        ),
        "condition": judge_audit["formal_packet_binding"]["condition"],
        "contract_hash": diagnostic["contract_hash"],
        "diagnostic_id": diagnostic["diagnostic_id"],
        "evaluation_id": evaluation_id,
        "evaluation_manifest_sha256": sha256_file(
            evaluation_root / "evaluation_manifest.json"
        ),
        "handoff_id": handoff_manifest["handoff_id"],
        "handoff_manifest_sha256": sha256_file(bundle / "handoff_manifest.json"),
        "host_label": host_label,
        "model_usage": judge_audit["model_usage"],
        "retry_used": False,
        "run_id": diagnostic["source_run_id"],
        "s5_score_sha256": score_sha,
        "source_branch": source_branch,
        "source_commit": source_commit,
        "total_cost_usd": judge_audit["total_cost_usd"],
        "wp": judge_audit["formal_packet_binding"]["wp"],
    }
    _write(result_audit_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--diagnostic-root", type=Path, required=True)
    parser.add_argument("--provider-audit-root", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--source-branch", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--host-label", required=True)
    parser.add_argument("--handoff-output", type=Path, required=True)
    parser.add_argument("--result-audit", type=Path, required=True)
    args = parser.parse_args()
    result = materialize_result(
        diagnostic_root=args.diagnostic_root,
        provider_audit_root=args.provider_audit_root,
        run_root=args.run_root,
        source_branch=args.source_branch,
        source_commit=args.source_commit,
        host_label=args.host_label,
        handoff_output=args.handoff_output,
        result_audit_path=args.result_audit,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
