from __future__ import annotations

import argparse
import json
from pathlib import Path

from .judge import ClaudeCLIJudge, StaticFileJudge
from .runner import EvaluationRunner
from .validation import require_formal_scoring_ready, validate_task_package
from .workflow import aggregate_workflow_records, parse_stage_score_specs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ResearchFlow-Eval evaluator",
        epilog="For claim diagnostics use scripts/run_diagnostics.py.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    stage = subparsers.add_parser("evaluate-stage")
    stage.add_argument("--task-package", type=Path, required=True)
    stage.add_argument("--run-root", type=Path, required=True)
    stage.add_argument("--stage", choices=[f"S{i}" for i in range(1, 8)], required=True)
    stage.add_argument("--attempt-id", required=True)
    stage.add_argument("--output-root", type=Path)
    judges = stage.add_mutually_exclusive_group(required=True)
    judges.add_argument("--judge-response", type=Path)
    judges.add_argument("--claude", action="store_true")
    stage.add_argument("--claude-executable", default="claude")
    stage.add_argument("--claude-model")
    stage.add_argument("--timeout-seconds", type=int, default=1800)
    stage.add_argument("--max-budget-usd", default="5.00")
    validate = subparsers.add_parser("validate-task-package")
    validate.add_argument("--task-package", type=Path, required=True)
    aggregate = subparsers.add_parser("aggregate-workflow")
    aggregate.add_argument("--task-package", type=Path, required=True)
    aggregate.add_argument("--stage-score", action="append", required=True)
    aggregate.add_argument("--output-root", type=Path, required=True)
    aggregate.add_argument("--workflow-id", required=True)
    aggregate.add_argument("--mode", choices=["M1", "M2", "M3"], required=True)
    aggregate.add_argument("--topology", required=True)
    aggregate.add_argument("--attempt-id", required=True)
    for command in (stage, validate, aggregate):
        command.add_argument("--evaluation-assets", type=Path)
    aggregate.add_argument("--diagnostic-path", type=Path)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "validate-task-package":
        result = validate_task_package(args.task_package, args.evaluation_assets)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "aggregate-workflow":
        destination = aggregate_workflow_records(
            task_package=args.task_package,
            evaluation_assets=args.evaluation_assets,
            stage_score_paths=parse_stage_score_specs(args.stage_score),
            output_root=args.output_root,
            workflow_id=args.workflow_id,
            mode=args.mode,
            topology=args.topology,
            attempt_id=args.attempt_id,
            diagnostic_path=args.diagnostic_path,
        )
        print(destination)
        return 0

    if args.judge_response:
        judge = StaticFileJudge(args.judge_response)
    else:
        profile = require_formal_scoring_ready(
            args.task_package,
            requested_model=args.claude_model,
            evaluation_assets=args.evaluation_assets,
        )
        requested_model = args.claude_model or profile["judge"]["requested_model"]
        judge = ClaudeCLIJudge(
            executable=args.claude_executable,
            requested_model=requested_model,
            expected_model_id=profile["judge"]["exact_model_id"],
            allowed_auxiliary_model_ids=profile["judge"].get(
                "provider_auxiliary_models", []
            ),
            timeout_seconds=args.timeout_seconds,
            max_budget_usd=args.max_budget_usd,
        )
    destination = EvaluationRunner().evaluate_stage(
        task_package=args.task_package,
        evaluation_assets=args.evaluation_assets,
        run_root=args.run_root,
        stage_id=args.stage,
        judge=judge,
        attempt_id=args.attempt_id,
        output_root=args.output_root,
    )
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
