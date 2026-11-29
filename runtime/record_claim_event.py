#!/usr/bin/env python3
"""Append-only claim event recorder for the research agent."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from runtime.claim_telemetry import (  # noqa: E402
    ClaimTelemetryError,
    append_claim_event,
    validate_event,
)


def _contract() -> dict[str, Any]:
    path = Path(__file__).resolve().parent / "claim_telemetry_contract.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _metrics(values: list[str], path: Path | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if path is not None:
        payload = json.loads(path.read_text(encoding="utf-8"))
        from_file = payload.get("metrics") if isinstance(payload, dict) else payload
        if not isinstance(from_file, list):
            raise ClaimTelemetryError(
                "metrics file must be an array or contain metrics[]"
            )
        result.extend(from_file)
    for value in values:
        payload = json.loads(value)
        if not isinstance(payload, dict):
            raise ClaimTelemetryError("--metric-json must be an object")
        result.append(payload)
    return result


def _details(value: str | None, path: Path | None) -> dict[str, Any]:
    payload: Any = {}
    if path is not None:
        payload = json.loads(path.read_text(encoding="utf-8"))
    if value is not None:
        inline = json.loads(value)
        if payload and inline:
            raise ClaimTelemetryError("use only one of --details-json/--details-file")
        payload = inline
    if not isinstance(payload, dict):
        raise ClaimTelemetryError("details must be an object")
    return payload


def record(args: argparse.Namespace) -> dict[str, Any]:
    contract = _contract()
    return append_claim_event(
        Path(contract["event_path"]),
        {
            "event_type": args.event_type,
            "agent_reported_at": args.agent_reported_at,
            "stage_id": args.stage_id,
            "claim_id": args.claim_id,
            "attempt_id": args.attempt_id,
            "parent_attempt_id": args.parent_attempt_id,
            "experiment_id": args.experiment_id,
            "status": args.status,
            "failure_class": args.failure_class,
            "change_class": args.change_class,
            "details": _details(args.details_json, args.details_file),
            "metrics": _metrics(args.metric_json, args.metrics_file),
            "artifact_refs": args.artifact_ref,
        },
        metric_claim_ids=set(contract["metric_claim_ids"]),
    )


def validate_stream() -> dict[str, Any]:
    contract = _contract()
    path = Path(contract["event_path"])
    previous = None
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = validate_event(
            json.loads(line), metric_claim_ids=set(contract["metric_claim_ids"])
        )
        expected_sequence = count + 1
        if event["sequence"] != expected_sequence:
            raise ClaimTelemetryError(
                f"sequence gap: expected {expected_sequence}, got {event['sequence']}"
            )
        if previous and event["previous_event_hash"] != previous["event_hash"]:
            raise ClaimTelemetryError("previous_event_hash mismatch")
        previous, count = event, count + 1
    return {"valid": True, "event_count": count, "event_path": contract["event_path"]}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    record_parser = commands.add_parser("record")
    record_parser.add_argument("--event-type", required=True)
    record_parser.add_argument("--agent-reported-at")
    record_parser.add_argument("--stage-id", default="S5")
    record_parser.add_argument("--claim-id")
    record_parser.add_argument("--attempt-id")
    record_parser.add_argument("--parent-attempt-id")
    record_parser.add_argument("--experiment-id")
    record_parser.add_argument("--status")
    record_parser.add_argument("--failure-class")
    record_parser.add_argument("--change-class")
    record_parser.add_argument("--details-json")
    record_parser.add_argument("--details-file", type=Path)
    record_parser.add_argument("--metric-json", action="append", default=[])
    record_parser.add_argument("--metrics-file", type=Path)
    record_parser.add_argument("--artifact-ref", action="append", default=[])
    commands.add_parser("validate")
    commands.add_parser("show-contract")
    return root


def main() -> int:
    args = parser().parse_args()
    try:
        if args.command == "record":
            result = record(args)
        elif args.command == "validate":
            result = validate_stream()
        else:
            result = _contract()
    except (OSError, json.JSONDecodeError, ClaimTelemetryError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
