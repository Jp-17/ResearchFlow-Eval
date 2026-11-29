#!/usr/bin/env python3
"""Freeze local data, environment and GPU facts for a new native reproduction run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime.spec import load_task_spec
from runtime.native_resources import probe_uid_cuda
from evaluator.hashing import sha256_file, sha256_json
from evaluator.release_io import write

from data_assets import assets


def prepare(args):
    task = args.task_package.resolve(strict=True)
    spec = load_task_spec(task / "runtime/agent_space.yaml")
    expected_id = "NRB-PAPER-001" if args.task == "spint" else "NRB-PAPER-002"
    if spec["agent_task_id"] != expected_id:
        raise ValueError("Task identity mismatch")
    roots = [
        Path(row["path"]).resolve(strict=True)
        for row in spec["resources"]["approved_read_paths"]
    ]
    if len(roots) != 3:
        raise ValueError("Expected data, environment, template resource roots")
    data, environment, template = roots
    if args.task == "spint":
        rows = list(assets("spint"))
    else:
        rows = read_snapshot(data / "snapshot_manifest.json")
    observed = []
    for row in rows:
        path = (data / row["path"]).resolve(strict=True)
        if data not in path.parents:
            raise ValueError("Data path escapes snapshot")
        if (
            sha256_file(path) != row["sha256"]
            or row.get("bytes", row.get("size_bytes", path.stat().st_size))
            != path.stat().st_size
        ):
            raise ValueError(f"Data drift: {row['path']}")
        observed.append(
            {
                "path": row["path"],
                "sha256": row["sha256"],
                "size_bytes": path.stat().st_size,
            }
        )
    freeze = subprocess.run(
        [str(environment / "bin/python"), "-m", "pip", "list", "--format=json"],
        check=True,
        capture_output=True,
        text=True,
    )
    packages = json.loads(freeze.stdout)
    cuda = probe_uid_cuda(
        environment_root=environment,
        run_uid=args.run_uid,
        gpu_ids=[0],
        expected_gpu_memory_bytes=32000 * 1024**2,
    )
    if not cuda["passed"]:
        raise ValueError(f"GPU probe failed: {cuda['blockers']}")
    reads = []
    probes = [observed[0]["path"], "bin/python", "iclr-2027-style-files.zip"]
    roles = [
        "falcon_nwb_data" if args.task == "spint" else "time_series_data",
        "task_python_environment",
        "iclr_2027_template",
    ]
    for i, (root, probe, role) in enumerate(zip(roots, probes, roles), 1):
        reads.append(
            {
                "mount_id": f"approved-read-{i:02d}",
                "target": f"mounts/approved-read-{i:02d}",
                "source_path": str(root),
                "access": "run_specific_acl_read_only",
                "resource_role": role,
                "probe_relative_path": probe,
                "probe_kind": "executable_file" if i == 2 else "readable_file",
            }
        )
    manifest = {
        "protocol_id": "wp6-formal-resource-manifest/v1",
        "execution_scope": "wp6_formal_native",
        "reproduction_status": "new deployment; environment equivalence to paper runs is not asserted",
        "system_id": args.system,
        "run_uid": args.run_uid,
        "token_cap_enforcement": "observation_only",
        "model_call_unit": "acp_request"
        if args.system == "autoresearchclaw"
        else "completed_codex_turn",
        "provider_usage": {
            "billing_class": "subscription_oauth",
            "cost_unavailable_reason": "subscription OAuth does not expose attributable USD cost",
        },
        "network": {"enabled": True, "cutoff": spec["cutoff"]},
        "compute": {
            "gpu_ids": [0],
            "gpu_count": 1,
            "gpu_memory_bytes": 32 * 1024**3,
            "minimum_observed_gpu_memory_bytes": 32000 * 1024**2,
            "concurrency": 1,
            "cuda_probe_protocol_id": cuda["protocol_id"],
            "cuda_probe_sha256": cuda["sha256"],
            "cuda_probe": cuda,
        },
        "approved_reads": reads,
        "data": {"files": observed},
        "environment": {"packages": packages},
        "template": {
            "files": [
                {"path": str(p.relative_to(template)), "sha256": sha256_file(p)}
                for p in sorted(template.rglob("*"))
                if p.is_file()
            ]
        },
    }
    manifest["sha256"] = sha256_json(manifest)
    write(args.output, manifest)
    print(args.output)


def read_snapshot(path):
    snapshot = json.loads(path.read_text())
    if not snapshot.get("files"):
        raise ValueError("Empty FITS prepared snapshot")
    return snapshot["files"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--task", choices=("spint", "fits"), required=True)
    p.add_argument(
        "--system", choices=("autoresearchclaw", "deepscientist"), required=True
    )
    p.add_argument("--task-package", type=Path, required=True)
    p.add_argument("--run-uid", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    prepare(p.parse_args())


if __name__ == "__main__":
    main()
