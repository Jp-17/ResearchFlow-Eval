#!/usr/bin/env python3
"""Verify, project, preflight, or launch the frozen native system integrations."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime.native_projection import build_native_projection
from runtime.specialized_adapter import SpecializedAgentAdapter
from runtime.specialized_backend import (
    LocalOSUserExecutionBackend,
    RuntimeEntrypointProbe,
    FORMAL_CAPTURE_LIMITS,
)
from runtime.specialized_usage import (
    CodexRolloutUsageCollector,
    DeepScientistUsageCollector,
)
from runtime.vendored_source import verify_snapshot
from evaluator.release_io import read, write
from evaluator.hashing import sha256_json


def profiles(task, system):
    return (
        ROOT / "runtime/native_profiles" / f"{system}-{task}.yaml",
        ROOT / "runtime/specialized_profiles" / f"{system}-{task}.yaml",
    )


def launch(args):
    settings = read(args.settings)
    system = settings["system"]
    if system not in ("autoresearchclaw", "deepscientist") or settings["task"] not in (
        "spint",
        "fits",
    ):
        raise ValueError("Unsupported system/task")
    _, execution = profiles(settings["task"], system)
    adapter = SpecializedAgentAdapter(execution)
    projection = Path(settings["projection"]).resolve(strict=True)
    receipt = read(projection / "operator/projection.json")
    resources = read(Path(settings["resources"]))
    digest = resources.pop("sha256")
    if digest != sha256_json(resources):
        raise ValueError("Resource manifest hash mismatch")
    resources["sha256"] = digest
    if resources["run_uid"] != settings["run_uid"] or resources["system_id"] != system:
        raise ValueError("Resource manifest identity mismatch")
    paths = {
        k: Path(v).resolve(strict=True) for k, v in settings["system_paths"].items()
    }
    paths["source"] = ROOT / "third_party" / system
    if system == "autoresearchclaw":
        paths["sandbox-python"] = ROOT / "runtime/arc_sandbox_python"
    module = "researchclaw.cli" if system == "autoresearchclaw" else "deepscientist.cli"
    environment = {
        "PATH": "/nrb/system/node/node_modules/.bin:/nrb/system/node/bin:/nrb/system/python/bin:/usr/local/bin:/usr/bin:/bin",
        "PYTHONPATH": "/nrb/system/source:/nrb/system/source/src",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    if system == "autoresearchclaw":
        environment["PYTHONPATH"] += ":/nrb/system/science"
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
    ):
        if key in os.environ:
            environment[key] = os.environ[key]
    secret_values = {}
    if args.action == "launch":
        for reference, env_name in settings["secret_files_from_env"].items():
            secret_values[reference] = Path(os.environ[env_name]).read_text()
        for reference, env_name in settings.get("secret_values_from_env", {}).items():
            secret_values[reference] = os.environ[env_name]
    backend = LocalOSUserExecutionBackend(
        run_uid=settings["run_uid"],
        run_gid=settings["run_uid"],
        system_paths=paths,
        secret_values=secret_values,
        base_environment=environment,
        execution_parent=Path(settings["execution_parent"]),
        capture_symlink_roots={
            k: Path(v) for k, v in settings.get("capture_symlink_roots", {}).items()
        },
        usage_collector=(
            CodexRolloutUsageCollector
            if system == "autoresearchclaw"
            else DeepScientistUsageCollector
        )(adapter.profile["model"]["model_id"]),
        runtime_probe=RuntimeEntrypointProbe(
            ("/nrb/system/python/bin/python", "-B", "-c", f"import {module}"),
            "/nrb/system/source",
        ),
    )
    preflight = adapter.preflight(
        source_root=paths["source"],
        projection_root=projection,
        projection_receipt=receipt,
        backend_capability=backend.capability_receipt(),
    )
    if args.action == "preflight":
        print(json.dumps(preflight, indent=2))
        return 0 if preflight["passed"] else 1
    if not preflight["passed"]:
        raise ValueError(f"Native preflight failed: {preflight['blockers']}")
    result = adapter.launch(
        backend=backend,
        preflight=preflight,
        projection_root=projection,
        projection_receipt=receipt,
        destination=Path(settings["capture"]),
        attempt_id=settings["attempt_id"],
        capture_limits=FORMAL_CAPTURE_LIMITS,
        wall_clock_seconds=259200,
        model_call_cap=1000,
        token_cap=None,
        cost_cap_usd=None,
        resource_manifest=resources,
        secret_manifest=settings["secrets"],
    )
    print(json.dumps(result, indent=2))
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("verify-source", "project"):
        c = sub.add_parser(action)
        c.add_argument("--task", choices=("spint", "fits"), required=True)
        c.add_argument(
            "--system", choices=("autoresearchclaw", "deepscientist"), required=True
        )
        if action == "project":
            c.add_argument("--task-package", type=Path, required=True)
            c.add_argument("--output", type=Path, required=True)
    for action in ("preflight", "launch"):
        c = sub.add_parser(action)
        c.add_argument("--settings", type=Path, required=True)
    args = p.parse_args()
    if args.action in ("preflight", "launch"):
        return launch(args)
    native, execution = profiles(args.task, args.system)
    adapter = SpecializedAgentAdapter(execution)
    snapshot = verify_snapshot(
        ROOT / "third_party" / args.system,
        adapter.profile["source"]["commit"],
        adapter.profile["source"]["tree"],
    )
    if args.action == "verify-source":
        print(
            f"{args.system}: {snapshot['commit']}, {len(snapshot['published_paths'])} verified files"
        )
    else:
        receipt = build_native_projection(args.task_package, native, args.output)
        print(receipt["projection_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
