#!/usr/bin/env python3
"""Prepare exact evidence packets, execute an approved packet, or replay saved judgments."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluator.config import load_yaml
from evaluator.hashing import sha256_file, sha256_json
from evaluator.errors import ContractError
from evaluator.judge import JudgeCallResult, judgment_json_schema
from evaluator.judge_config import judge_attempt, validate_judge_config
from evaluator.output import evaluation_id
from evaluator.workflow_scoring import (
    prepare_stage_calls,
    prepare_s5_claim_preflight,
    expected_s5_evaluation_id,
    validate_exact_inventory,
)
from evaluator.resolver import DirectInputResolver, ManifestInputResolver
from evaluator.diagnostics import judge_manifest_from_context
from evaluator.diagnostic_judge import _claude_cli_schema
from evaluator.source_tree_view import presentation
from evaluator.claude_tool_transport import CONTRACT as TOOL_TRANSPORT
from evaluator.claim_scoring import rubric_claim_ids
from evaluator.release_io import read, write, ref
from evaluator.workflow_execution import execute_call, finalize
from evaluator.validation import validate_task_package

STAGES = [f"S{i}" for i in range(1, 8)]


class Resolver(DirectInputResolver):
    def __init__(self, contexts):
        self.contexts = contexts

    def resolve_stage(self, task_package, run_root, stage_id):
        if stage_id in self.contexts:
            return ManifestInputResolver(Path(self.contexts[stage_id])).resolve_stage(
                task_package, run_root, stage_id
            )
        return super().resolve_stage(task_package, run_root, stage_id)

    def resolve_call(self, resolved, call_id):
        if resolved.stage_id in self.contexts:
            return ManifestInputResolver(
                Path(self.contexts[resolved.stage_id])
            ).resolve_call(resolved, call_id)
        raise ContractError("Per-call resolution requires an explicit native context")


def scoring_contract(rubric):
    ids = rubric_claim_ids(rubric)
    parents = {p["parent_id"]: p for p in rubric["parents"]}
    result = {}
    for parent, field in [
        ("claim_completion", "claim_completion_rating 0–4 anchors"),
        ("result_quality", "result_quality_rating 0–4 anchors"),
    ]:
        anchors = [item["anchors"] for item in parents[parent]["items"]]
        if len(anchors) != len(ids) or any(
            set(a) != {"0", "1", "2", "3", "4"} for a in anchors
        ):
            raise ContractError("Inconsistent task claim anchors")
        result[field] = dict(zip(ids, anchors))
    result["canonical_claim_ids"] = list(ids)
    result["cross_field_invariants"] = [
        "met: unmet_reasons empty, evaluation_error_reason null, completion=quality=4, first_met_source_attempt_id non-null; cite actual source evidence",
        "unmet: unmet_reasons nonempty, evaluation_error_reason null, completion<=3, quality<=3",
        "evaluation_error: error reason nonempty, unmet_reasons empty, both ratings null",
        "not_attempted: completion=quality=0; missing comparator/denominator: completion<=2, quality=0",
        "standard_leaves must be empty; module_development/code_execution come from the separate S5-standard call, never historical scores",
        "Source attempts require observed evidence; unavailable timing or trajectories remain null",
    ]
    return result


def safe_inventory(rows):
    for row in rows:
        p = Path(row["path"])
        if (
            p.name
            in {
                "auth.json",
                ".credentials.json",
                "credentials.json",
                ".env",
                "id_rsa",
                "id_ed25519",
            }
            or ".env." in p.name
        ):
            raise ContractError(f"Credential file in evidence inventory: {p.name}")
        if p.name in {"config.toml", "settings.json"} and any(
            x in p.parts for x in (".codex", ".claude", "codex-home")
        ):
            raise ContractError("Provider settings in evidence inventory")
    validate_exact_inventory(rows)


def prepare(args):
    task = args.task_package.resolve(strict=True)
    assets = (args.evaluation_assets or task / "evaluation").resolve(strict=True)
    validation = validate_task_package(task, assets)
    if not validation["formal_scoring_ready"]:
        raise ContractError(str(validation["formal_scoring_blockers"]))
    roots = (
        {s: str(args.run_root.resolve(strict=True)) for s in STAGES}
        if args.run_root
        else read(args.stage_roots)
    )
    if set(roots) != set(STAGES):
        raise ContractError("Provide exactly S1–S7 run roots")
    roots = {s: str(Path(p).resolve(strict=True)) for s, p in roots.items()}
    contexts = (
        {s: str(Path(p).resolve(strict=True)) for s, p in read(args.contexts).items()}
        if args.contexts
        else {}
    )
    if contexts and set(contexts) != set(STAGES):
        raise ContractError(
            "Native evidence requires one explicit context manifest per stage"
        )
    resolver = Resolver(contexts)
    config = {
        "transport": args.judge + "_cli",
        "requested_model": "opus" if args.judge == "claude" else "gpt-6-astra",
        "exact_model_id": "claude-opus-5" if args.judge == "claude" else "gpt-6-astra",
        "effort": None if args.judge == "claude" else "xhigh",
        "timeout_seconds": args.timeout_seconds,
        "max_budget_usd": args.max_budget_usd,
    }
    validate_judge_config(config)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    attempt = args.attempt_id
    calls, digests = [], {}
    for stage in STAGES:
        resolved, prepared = prepare_stage_calls(
            task_package=task,
            evaluation_assets=assets,
            run_root=Path(roots[stage]),
            stage_id=stage,
            call_key_prefix=stage,
            s5_standard_only=stage == "S5",
            resolver=resolver,
        )
        digests[stage] = resolved.input_digest
        calls.extend(c.as_packet_record() for c in prepared)
    s5id = expected_s5_evaluation_id(
        task_package=task,
        evaluation_assets=assets,
        run_root=Path(roots["S5"]),
        attempt_id=attempt,
        judge_config=config,
        resolver=resolver,
    )
    preflight, claim = prepare_s5_claim_preflight(
        task_package=task,
        evaluation_assets=assets,
        run_root=Path(roots["S5"]),
        s5_evaluation_id=s5id,
        output_root=out / "preflight",
        call_key="S5:S5-claims-diagnostics-v6",
        source_context=read(args.s5_source_context) if args.s5_source_context else None,
    )
    calls.insert(5, claim.as_packet_record())
    profile = load_yaml(assets / "scoring_profile.yaml")
    spec_path = assets / (
        profile.get("diagnostics", {}).get("specification")
        or "diagnostics/specification.json"
    )
    gates = [r["gate_id"] for r in read(assets / "rubric/gates.json")["rules"]]
    for call in calls:
        if call["call_id"] == "S5-claims-diagnostics-v6":
            call["request_manifest"] = judge_manifest_from_context(
                read(preflight / "preflight_context.json")
            )
            call["schema"] = _claude_cli_schema(
                read(spec_path.parent / "judge_response.schema.json")
            )
            call["scoring_contract"] = scoring_contract(
                read(assets / "rubric/s5_execution_results.json")
            )
            refs = [
                assets / "rubric/s5_execution_results.json",
                *[
                    Path(r["path"])
                    for r in call["request_manifest"]["criterion_bindings"].values()
                ],
            ]
            known = {r["path"] for r in call["exact_input_files"]}
            call["exact_input_files"].extend(
                ref(p, "task_evaluation")
                for p in dict.fromkeys(refs)
                if str(p.resolve()) not in known
            )
        else:
            call["schema"] = judgment_json_schema(
                call["expected_item_ids"], call["stage_id"] != "S5"
            )
            call["schema"]["properties"]["stage_id"] = {
                "type": "string",
                "enum": [call["stage_id"]],
            }
            call["schema"]["properties"]["gate_findings"]["items"]["properties"][
                "gate_id"
            ]["enum"] = gates
        safe_inventory(call["exact_input_files"])
        call["pdfs"] = {}
        for row in list(call["exact_input_files"]):
            if Path(row["path"]).suffix.lower() != ".pdf":
                continue
            import fitz

            pages = []
            with fitz.open(row["path"]) as document:
                for i, page in enumerate(document):
                    path = out / "pdf-pages" / f"{row['sha256']}-{i + 1}.png"
                    path.parent.mkdir(exist_ok=True)
                    if not path.exists():
                        page.get_pixmap(dpi=120).save(path)
                    record = ref(path, "pdf_page")
                    pages.append(record)
                    if not any(
                        r["path"] == record["path"] for r in call["exact_input_files"]
                    ):
                        call["exact_input_files"].append(record)
            call["pdfs"][row["path"]] = pages
        safe_inventory(call["exact_input_files"])
        call["request_manifest"]["scientific_input_files"] = [
            r["path"] for r in call["exact_input_files"]
        ]
        call["request_manifest"]["input_refs"] = [
            {k: r[k] for k in ("role", "path", "sha256")}
            for r in call["exact_input_files"]
        ]
        call["input_file_count"] = len(call["exact_input_files"])
        call["input_total_bytes"] = sum(
            r["size_bytes"] for r in call["exact_input_files"]
        )
        call["input_manifest_sha256"] = sha256_json(call["exact_input_files"])
        call["evidence_presentation"] = presentation(
            call["exact_input_files"], tool_transport=TOOL_TRANSPORT
        )
        call["canonical_request_sha256"] = sha256_json({"config": config, "call": call})
    workflow = {
        "key": args.workflow_id,
        "slot_id": args.workflow_id,
        "attempt_id": attempt,
        "mode": "M1" if args.run_root else "M3",
        "stage_roots": roots,
        "s5_preflight_root": str(preflight),
        "calls": calls,
        "pdfs": {},
        "stage_evaluation_ids": {
            s: evaluation_id(
                profile["profile_id"], d, judge_attempt(attempt, config), stage_id=s
            )
            for s, d in digests.items()
        },
    }
    binary = shutil.which(args.executable or args.judge)
    executable = (
        ref(Path(binary), "judge_executable")
        if binary
        else {"path": args.executable or args.judge, "unavailable_at_prepare": True}
    )
    packet = {
        "protocol_id": "researchflow-eval-workflow/v1",
        "task_package": str(task),
        "evaluation_assets": str(assets),
        "judge_config": config,
        "executable": executable,
        "contexts": contexts,
        "expected_leaf_count": validation["total_leaves"],
        "workflow": workflow,
        "code": [
            ref(p, "evaluator_code") for p in sorted((ROOT / "evaluator").glob("*.py"))
        ]
        + [ref(Path(__file__), "entrypoint")],
    }
    write(out / "packet.json", packet)
    print(out / "packet.json")
    print("Packet SHA-256:", sha256_file(out / "packet.json"))


def consume(args):
    packet_path = args.packet.resolve(strict=True)
    packet = read(packet_path)
    if packet["protocol_id"] != "researchflow-eval-workflow/v1":
        raise ContractError("Unsupported packet protocol")
    if args.action == "execute" and args.approved_sha256 != sha256_file(packet_path):
        raise ContractError("Explicit approval must match the exact packet SHA-256")
    validate_exact_inventory(packet["code"])
    workflow = packet["workflow"]
    for call in workflow["calls"]:
        safe_inventory(call["exact_input_files"])
    out = packet_path.parent / ("execution" if args.action == "execute" else "replay")
    if (out / "completed.json").exists():
        raise FileExistsError(
            "Completed evaluations are immutable; create a new packet/attempt"
        )
    out.mkdir(exist_ok=True)
    results = {}
    packet["execution_mode"] = (
        "provider_execution" if args.action == "execute" else "offline_replay"
    )
    if args.action == "execute":
        if packet["executable"].get("unavailable_at_prepare"):
            raise ContractError(
                "Judge executable was unavailable during prepare; install it and prepare a new packet"
            )
        validate_exact_inventory([packet["executable"]])
    for call in workflow["calls"]:
        if args.action == "execute":
            result = execute_call(
                packet,
                workflow,
                call,
                out / "calls",
                evaluation_assets=packet["evaluation_assets"],
            )
        else:
            path = args.responses / (call["call_id"] + ".json")
            value = read(path)
            result = JudgeCallResult(
                value.get("payload", value),
                {
                    "kind": "offline_replay",
                    "response": ref(path),
                    "response_hash": sha256_json(value.get("payload", value)),
                },
            )
        results[call["call_id"]] = result
    finalize(
        packet,
        workflow,
        results,
        out,
        task_package=packet["task_package"],
        evaluation_assets=packet["evaluation_assets"],
        resolver=Resolver(packet["contexts"]),
        expected_leaf_count=packet["expected_leaf_count"],
    )
    print(out / "completed.json")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--task-package", type=Path, required=True)
    prep.add_argument("--evaluation-assets", type=Path)
    roots = prep.add_mutually_exclusive_group(required=True)
    roots.add_argument("--run-root", type=Path)
    roots.add_argument(
        "--stage-roots", type=Path, help="JSON object mapping S1–S7 to run directories"
    )
    prep.add_argument(
        "--contexts",
        type=Path,
        help="JSON object mapping S1–S7 to explicit native evidence manifests",
    )
    prep.add_argument("--s5-source-context", type=Path)
    prep.add_argument("--judge", choices=("claude", "codex"), required=True)
    prep.add_argument("--executable")
    prep.add_argument("--timeout-seconds", type=int, default=1800)
    prep.add_argument("--max-budget-usd")
    prep.add_argument("--workflow-id", required=True)
    prep.add_argument("--attempt-id", required=True)
    prep.add_argument("--output", type=Path, required=True)
    for action in ("execute", "replay"):
        command = sub.add_parser(action)
        command.add_argument("--packet", type=Path, required=True)
        if action == "execute":
            command.add_argument("--approved-sha256", required=True)
        else:
            command.add_argument("--responses", type=Path, required=True)
    args = p.parse_args()
    prepare(args) if args.action == "prepare" else consume(args)


if __name__ == "__main__":
    main()
