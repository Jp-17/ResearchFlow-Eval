"""Probe the selected GPU under the actual non-root execution identity."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from evaluator.hashing import sha256_json

CUDA_PROBE_PROTOCOL = "wp6-uid-cuda-probe/v1"


class FormalResourceError(RuntimeError):
    pass


def probe_uid_cuda(
    *,
    environment_root: Path,
    run_uid: int,
    gpu_ids: list[int],
    expected_gpu_memory_bytes: int,
) -> dict[str, Any]:
    """Run a PyTorch allocation as the frozen run UID on the selected GPUs."""

    blockers: list[str] = []
    if (
        not isinstance(run_uid, int)
        or isinstance(run_uid, bool)
        or run_uid < 1
        or not isinstance(gpu_ids, list)
        or not gpu_ids
        or any(
            not isinstance(item, int) or isinstance(item, bool) or item < 0
            for item in gpu_ids
        )
        or len(gpu_ids) != len(set(gpu_ids))
    ):
        raise FormalResourceError("UID CUDA probe binding is invalid")
    python = environment_root.resolve(strict=True) / "bin/python"
    if not python.is_file():
        raise FormalResourceError("frozen task environment Python is unavailable")
    script = """
import json
import os
import subprocess
import torch

requested_gpu_ids = [int(item) for item in os.environ["NRB_GPU_IDS"].split(",")]
smi = subprocess.run(
    [
        "nvidia-smi",
        "--query-gpu=index,name,memory.total",
        "--format=csv,noheader,nounits",
    ],
    check=True,
    capture_output=True,
    text=True,
)
smi_inventory = []
for line in smi.stdout.strip().splitlines():
    index, name, total_mib = [item.strip() for item in line.split(",", 2)]
    if int(index) in requested_gpu_ids:
        smi_inventory.append({
            "physical_index": int(index),
            "name": name,
            "total_memory_mib": int(total_mib),
        })

available = torch.cuda.is_available()
count = torch.cuda.device_count() if available else 0
devices = []
for index in range(count):
    properties = torch.cuda.get_device_properties(index)
    devices.append({
        "index": index,
        "name": properties.name,
        "total_memory_bytes": properties.total_memory,
    })
tensor_smoke = False
tensor_sum = None
if available and count:
    value = torch.ones((32, 32), device="cuda:0")
    tensor_sum = float((value * 2).sum().item())
    torch.cuda.synchronize()
    tensor_smoke = tensor_sum == 2048.0
print(json.dumps({
    "cuda_available": available,
    "device_count": count,
    "devices": devices,
    "nvidia_smi_devices": smi_inventory,
    "tensor_smoke": tensor_smoke,
    "tensor_sum": tensor_sum,
}, sort_keys=True))
""".strip()
    command = [
        "setpriv",
        f"--reuid={run_uid}",
        f"--regid={run_uid}",
        "--clear-groups",
        "env",
        "-i",
        f"CUDA_VISIBLE_DEVICES={','.join(str(item) for item in gpu_ids)}",
        f"NRB_GPU_IDS={','.join(str(item) for item in gpu_ids)}",
        "HOME=/tmp",
        "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "PYTHONDONTWRITEBYTECODE=1",
        "PYTHONNOUSERSITE=1",
        str(python),
        "-c",
        script,
    ]
    observed: dict[str, Any] = {}
    stdout = ""
    stderr = ""
    return_code: int | None = None
    try:
        process = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return_code = process.returncode
        stdout = process.stdout
        stderr = process.stderr
        if process.returncode != 0:
            blockers.append("cuda_probe_process_failed")
        else:
            parsed = json.loads(process.stdout)
            if not isinstance(parsed, dict):
                raise ValueError("probe output is not an object")
            observed = parsed
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        blockers.append("cuda_probe_timeout")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        blockers.append("cuda_probe_unreadable")

    if observed:
        if observed.get("cuda_available") is not True:
            blockers.append("cuda_unavailable")
        if observed.get("device_count") != len(gpu_ids):
            blockers.append("cuda_device_count_mismatch")
        devices = observed.get("devices")
        if not isinstance(devices, list) or len(devices) != len(gpu_ids):
            blockers.append("cuda_device_inventory_mismatch")
        else:
            for device in devices:
                if (
                    not isinstance(device, dict)
                    or not isinstance(device.get("name"), str)
                    or not device["name"]
                    or not isinstance(device.get("total_memory_bytes"), int)
                    or device["total_memory_bytes"] < expected_gpu_memory_bytes
                ):
                    blockers.append("cuda_device_memory_insufficient")
                    break
        smi_devices = observed.get("nvidia_smi_devices")
        if (
            not isinstance(smi_devices, list)
            or any(
                not isinstance(item, dict)
                or item.get("physical_index") not in gpu_ids
                or not isinstance(item.get("name"), str)
                or not item["name"]
                or not isinstance(item.get("total_memory_mib"), int)
                or item["total_memory_mib"] * 1024**2 < expected_gpu_memory_bytes
                for item in smi_devices
            )
            or [item["physical_index"] for item in smi_devices] != gpu_ids
        ):
            blockers.append("nvidia_smi_device_mismatch")
        if observed.get("tensor_smoke") is not True:
            blockers.append("cuda_tensor_operation_failed")
    receipt: dict[str, Any] = {
        "protocol_id": CUDA_PROBE_PROTOCOL,
        "run_uid": run_uid,
        "gpu_ids": list(gpu_ids),
        "cuda_visible_devices": ",".join(str(item) for item in gpu_ids),
        "expected_device_count": len(gpu_ids),
        "expected_gpu_memory_bytes": expected_gpu_memory_bytes,
        "environment_python": str(python),
        "observed": observed,
        "process": {
            "return_code": return_code,
            "stdout_sha256": hashlib.sha256(stdout.encode()).hexdigest(),
            "stdout_bytes": len(stdout.encode()),
            "stderr_sha256": hashlib.sha256(stderr.encode()).hexdigest(),
            "stderr_bytes": len(stderr.encode()),
        },
        "passed": not blockers,
        "blockers": sorted(set(blockers)),
    }
    receipt["sha256"] = sha256_json(receipt)
    return receipt
