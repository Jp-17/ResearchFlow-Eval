#!/usr/bin/env python3
"""Run one native agent harness with the common NRB record lifecycle."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from runtime.adapters import ClaudeCodeAdapter, CodexAdapter, KimiCodeAdapter
from runtime.runner import RunnerError, RunRequest, probe_adapter, run_with_adapter


ADAPTERS = {
    "codex": (CodexAdapter, "gpt-5.5", "codex"),
    "claude-code": (ClaudeCodeAdapter, "claude-opus-4-8", "claude"),
    "kimi-code": (KimiCodeAdapter, "kimi-code/k3", "kimi"),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--harness", choices=sorted(ADAPTERS), required=True)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", default="high")
    parser.add_argument("--context-class", default="1m", choices=["1m"])
    parser.add_argument("--timeout-seconds", type=int, default=3600)
    parser.add_argument("--allow-soft-fallback", action="store_true")
    parser.add_argument(
        "--live-output",
        nargs="?",
        const="messages",
        choices=["messages", "raw"],
    )
    parser.add_argument("--binary")
    parser.add_argument("--gpu-ids")
    parser.add_argument("--batch-id")
    parser.add_argument("--protocol-id")
    parser.add_argument("--slot-id")
    parser.add_argument("--attempt-id")
    parser.add_argument("--probe-only", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    adapter_type, default_model, default_binary = ADAPTERS[args.harness]
    request = RunRequest(
        run_dir=args.run_dir,
        model=args.model or default_model,
        reasoning_effort=args.reasoning_effort,
        timeout_seconds=args.timeout_seconds,
        context_class=args.context_class,
        allow_soft_fallback=args.allow_soft_fallback,
        live_output=args.live_output,
        binary=args.binary or default_binary,
        gpu_ids=args.gpu_ids,
        batch_id=args.batch_id,
        protocol_id=args.protocol_id,
        slot_id=args.slot_id,
        attempt_id=args.attempt_id,
    )
    try:
        if args.probe_only:
            result = probe_adapter(request, adapter_type())
        else:
            result = run_with_adapter(request, adapter_type())
    except (OSError, RunnerError, subprocess.SubprocessError) as exc:
        print(f"runner failed: {exc}", file=sys.stderr)
        return 2
    if args.live_output != "messages":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if args.probe_only:
        return 0 if result.get("probe_status") == "passed" else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
