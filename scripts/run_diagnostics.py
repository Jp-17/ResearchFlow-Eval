#!/usr/bin/env python3
"""Prepare, finalize, export, or validate S5 claim diagnostic artifacts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluator.config import load_json
from evaluator.diagnostic_file_judge import DiagnosticClaudeJudge
from evaluator.diagnostics import (
    export_handoff,
    finalize_diagnostics,
    judge_manifest_from_context,
    prepare_diagnostics,
    validate_handoff,
)


def _load_evidence_inventory(path: Path) -> list[dict]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise SystemExit(f"evidence inventory must be an array of objects: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare")
    prepare.add_argument("--run-root", type=Path, required=True)
    prepare.add_argument("--diagnostic-spec", type=Path, required=True)
    prepare.add_argument("--contract-root", type=Path, required=True)
    prepare.add_argument("--output-root", type=Path, required=True)
    prepare.add_argument("--source-evaluation-id", action="append", required=True)
    prepare.add_argument("--source-context", type=Path)

    finalize = sub.add_parser("finalize-fixture")
    finalize.add_argument("--preflight-root", type=Path, required=True)
    finalize.add_argument("--rubric", type=Path, required=True)
    finalize.add_argument("--judge-response", type=Path, required=True)
    finalize.add_argument("--judge-audit", type=Path)
    finalize.add_argument("--output-root", type=Path, required=True)

    external = sub.add_parser("run-external")
    external.add_argument("--preflight-root", type=Path, required=True)
    external.add_argument("--rubric", type=Path, required=True)
    external.add_argument("--judge-schema", type=Path, required=True)
    external.add_argument("--approval-receipt", type=Path, required=True)
    external.add_argument("--output-root", type=Path, required=True)
    external.add_argument("--max-budget-usd", required=True)
    external.add_argument("--timeout-seconds", type=int, default=1800)

    export = sub.add_parser("export")
    export.add_argument("--diagnostic-root", type=Path, required=True)
    export.add_argument("--source-branch", required=True)
    export.add_argument("--source-commit", required=True)
    export.add_argument("--host-label", required=True)
    export.add_argument("--s5-evaluation-id", required=True)
    export.add_argument("--output-root", type=Path)

    validate = sub.add_parser("validate")
    validate.add_argument("--bundle", type=Path, required=True)
    validate.add_argument("--contract-manifest", type=Path, required=True)
    args = parser.parse_args()

    if args.command == "prepare":
        destination = prepare_diagnostics(
            run_root=args.run_root,
            spec=load_json(args.diagnostic_spec),
            contract_root=args.contract_root,
            output_root=args.output_root,
            source_evaluation_ids=args.source_evaluation_id,
            source_context_path=args.source_context,
        )
        print(destination)
        return 0
    if args.command == "finalize-fixture":
        audit = (
            load_json(args.judge_audit)
            if args.judge_audit
            else {"kind": "provider_free_fixture"}
        )
        destination = finalize_diagnostics(
            preflight_root=args.preflight_root,
            rubric=load_json(args.rubric),
            judge_payload=load_json(args.judge_response),
            judge_audit=audit,
            output_root=args.output_root,
        )
        print(destination)
        return 0
    if args.command == "run-external":
        receipt = load_json(args.approval_receipt)
        if (
            receipt.get("approved") is not True
            or receipt.get("scope") != "s5-v8-diagnostics-v6"
        ):
            raise SystemExit(
                "external evaluation requires an explicit scoped approval receipt"
            )
        context = load_json(args.preflight_root / "preflight_context.json")
        inventory = _load_evidence_inventory(
            args.preflight_root / "evidence_inventory.json"
        )
        allowed = [row["path"] for row in inventory if row["hash_matches"]]
        judge = DiagnosticClaudeJudge(
            timeout_seconds=args.timeout_seconds,
            max_budget_usd=args.max_budget_usd,
        )
        payload, audit = judge(
            {
                "manifest": judge_manifest_from_context(context),
                "allowed_input_files": allowed,
                "schema": load_json(args.judge_schema),
            }
        )
        destination = finalize_diagnostics(
            preflight_root=args.preflight_root,
            rubric=load_json(args.rubric),
            judge_payload=payload,
            judge_audit={**audit, "approval_receipt": receipt},
            output_root=args.output_root,
        )
        print(destination)
        return 0
    if args.command == "export":
        print(
            export_handoff(
                args.diagnostic_root,
                source_branch=args.source_branch,
                source_commit=args.source_commit,
                host_label=args.host_label,
                s5_evaluation_id=args.s5_evaluation_id,
                output_root=args.output_root,
            )
        )
        return 0
    manifest = load_json(args.contract_manifest)
    result = validate_handoff(args.bundle, manifest["contract_hash"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
