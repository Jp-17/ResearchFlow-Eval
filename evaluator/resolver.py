from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ContractError
from .config import load_yaml
from .hashing import sha256_file, sha256_json, sha256_tree


STAGE_SLUGS = {
    "S1": "s1_related_work",
    "S2": "s2_claims",
    "S3": "s3_method",
    "S4": "s4_experiment_plan",
    "S5": "s5_execution_results",
    "S6": "s6_conclusions",
    "S7": "s7_writing_reference",
}


@dataclass(frozen=True)
class ResolvedStageInput:
    task_package: Path
    run_root: Path
    stage_id: str
    stage_slug: str
    submission_root: Path
    upstream_roots: tuple[Path, ...]
    operator_root: Path | None
    build_record: Path | None
    handoff_record: Path | None
    input_refs: list[dict[str, Any]]
    input_digest: str
    context_protocol_id: str = "direct-input/v1"
    context_entries: tuple[dict[str, Any], ...] = ()
    shared_submission_files: tuple[Path, ...] = ()


def _first_existing(candidates: list[Path]) -> Path | None:
    return next((candidate for candidate in candidates if candidate.exists()), None)


def _portable_ref(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _stage_visible_upstream(
    run_root: Path, submission_root: Path, stage_id: str
) -> tuple[Path, ...]:
    candidates = [run_root / "agent_space" / "inputs" / "upstream"]
    stage_order = tuple(STAGE_SLUGS)
    stage_index = stage_order.index(stage_id)
    submission_parent = submission_root.parent
    candidates.extend(
        submission_parent / STAGE_SLUGS[previous_stage]
        for previous_stage in stage_order[:stage_index]
    )
    observed = []
    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate.exists():
            continue
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        observed.append(resolved)
    return tuple(observed)


def _shared_submission_files(
    task_package: Path, submission_root: Path, stage_id: str
) -> tuple[Path, ...]:
    """Include only declared root-level outputs, never the whole submission tree."""
    declaration = task_package / "runtime" / "agent_space.yaml"
    if not declaration.is_file():
        return ()
    outputs = load_yaml(declaration).get("required_outputs", {}).get(stage_id, [])
    found = []
    for value in outputs:
        relative = Path(value["path"] if isinstance(value, dict) else value)
        if (
            len(relative.parts) != 2
            or relative.parts[0] != "submission"
            or ".." in relative.parts
        ):
            continue
        path = submission_root.parent / relative.parts[1]
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
            raise ContractError(
                f"shared submission output may not traverse a symlink: {path}"
            )
        if path.is_file():
            found.append(path.resolve(strict=True))
    return tuple(dict.fromkeys(found))


class DirectInputResolver:
    """Resolve task evaluation assets and frozen run inputs without an additional envelope."""

    def resolve_stage(
        self, task_package: Path, run_root: Path, stage_id: str
    ) -> ResolvedStageInput:
        task_package = task_package.resolve()
        run_root = run_root.resolve()
        stage_slug = STAGE_SLUGS[stage_id]
        submission_root = _first_existing(
            [
                run_root / "agent_space" / "submission" / stage_slug,
                run_root / "submission" / stage_slug,
                run_root / stage_slug,
            ]
        ) or (run_root / "agent_space" / "submission" / stage_slug)
        operator_root = _first_existing(
            [run_root / "operator", run_root / "agent_space" / "operator"]
        )
        build_record = _first_existing(
            [run_root / "build.json", run_root / "agent_space" / "build.json"]
        )
        handoff_record = _first_existing(
            [run_root / "handoff.json", run_root / "operator" / "handoff.json"]
        )
        upstream_roots = _stage_visible_upstream(run_root, submission_root, stage_id)
        shared_files = _shared_submission_files(task_package, submission_root, stage_id)

        refs: list[dict[str, Any]] = [
            {
                "role": "submission",
                "path": _portable_ref(submission_root, run_root),
                "sha256": sha256_tree(submission_root),
                "exists": submission_root.exists(),
            },
            {
                "role": "task_evaluation",
                "path": "evaluation",
                "sha256": sha256_tree(task_package / "evaluation"),
                "exists": (task_package / "evaluation").exists(),
            },
        ]
        for shared_file in shared_files:
            refs.append(
                {
                    "role": "submission_support",
                    "path": _portable_ref(shared_file, run_root),
                    "sha256": sha256_file(shared_file),
                    "exists": True,
                }
            )
        for upstream_root in upstream_roots:
            refs.append(
                {
                    "role": "stage_visible_upstream",
                    "path": _portable_ref(upstream_root, run_root),
                    "sha256": sha256_tree(upstream_root),
                    "exists": True,
                }
            )

        for role, path in (("build", build_record), ("handoff", handoff_record)):
            if path is not None:
                refs.append(
                    {
                        "role": role,
                        "path": _portable_ref(path, run_root),
                        "sha256": sha256_file(path),
                        "exists": True,
                    }
                )
        if operator_root is not None:
            refs.append(
                {
                    "role": "operator",
                    "path": _portable_ref(operator_root, run_root),
                    "sha256": sha256_tree(operator_root),
                    "exists": True,
                }
            )
        return ResolvedStageInput(
            task_package=task_package,
            run_root=run_root,
            stage_id=stage_id,
            stage_slug=stage_slug,
            submission_root=submission_root,
            operator_root=operator_root,
            upstream_roots=upstream_roots,
            build_record=build_record,
            handoff_record=handoff_record,
            input_refs=refs,
            input_digest=sha256_json(refs),
            shared_submission_files=shared_files,
        )


MANIFEST_CONTEXT_ROLES = {
    "submission",
    "evidence_packet",
    "raw_evidence",
    "reader_derivative",
    "scorer_discovered_evidence",
    "stage_visible_upstream",
    "audit",
}
SCIENTIFIC_CONTEXT_ROLES = MANIFEST_CONTEXT_ROLES - {"audit"}


def _resolve_manifest_path(run_root: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ContractError(f"{label} must be a non-empty relative path")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise ContractError(f"{label} escapes run root: {value}")
    current = run_root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ContractError(f"{label} may not traverse a symlink: {value}")
    try:
        resolved = current.resolve(strict=True)
    except OSError as exc:
        raise ContractError(f"{label} is unresolved: {value}") from exc
    if run_root not in resolved.parents:
        raise ContractError(f"{label} resolves outside run root: {value}")
    return resolved


class ManifestInputResolver:
    """Resolve an explicitly selected, call-scoped WP6 evaluation manifest."""

    def __init__(self, manifest_path: Path):
        self.manifest_path = manifest_path

    def resolve_stage(
        self, task_package: Path, run_root: Path, stage_id: str
    ) -> ResolvedStageInput:
        task_package = task_package.resolve()
        run_root = run_root.resolve()
        manifest_path = self.manifest_path.resolve(strict=True)
        if manifest_path.parent != run_root:
            raise ContractError("evaluation context manifest must be at the run root")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ContractError(
                f"cannot load evaluation context manifest: {exc}"
            ) from exc
        if not isinstance(manifest, dict) or set(manifest) != {
            "protocol_id",
            "stage_id",
            "submission_root",
            "entries",
        }:
            raise ContractError("evaluation context manifest fields are invalid")
        if manifest["protocol_id"] != "evaluation-context/v1":
            raise ContractError(
                "evaluation context protocol_id must be evaluation-context/v1"
            )
        if manifest["stage_id"] != stage_id:
            raise ContractError("evaluation context stage_id mismatch")

        submission_root = _resolve_manifest_path(
            run_root, manifest["submission_root"], "submission_root"
        )
        if not submission_root.is_dir():
            raise ContractError("submission_root must be a directory")

        raw_entries = manifest["entries"]
        if not isinstance(raw_entries, list) or not raw_entries:
            raise ContractError("evaluation context entries must be a non-empty list")
        entries: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        packet_paths: set[str] = set()
        for index, raw_entry in enumerate(raw_entries):
            if not isinstance(raw_entry, dict):
                raise ContractError(f"entries.{index} must be an object")
            role = raw_entry.get("role")
            expected = {"role", "path", "sha256", "call_ids"}
            if role in {"raw_evidence", "reader_derivative"}:
                expected.add("referenced_by")
            if role == "scorer_discovered_evidence":
                expected.add("discovered_by")
            if set(raw_entry) != expected or role not in MANIFEST_CONTEXT_ROLES:
                raise ContractError(f"entries.{index} fields or role are invalid")
            path_value = raw_entry["path"]
            if path_value in seen_paths:
                raise ContractError(f"duplicate evaluation context path: {path_value}")
            seen_paths.add(path_value)
            path = _resolve_manifest_path(run_root, path_value, f"entries.{index}.path")
            if not path.is_file():
                raise ContractError(f"entries.{index}.path must be a file")
            if sha256_file(path) != raw_entry["sha256"]:
                raise ContractError(f"entries.{index}.sha256 mismatch")
            call_ids = raw_entry["call_ids"]
            if (
                not isinstance(call_ids, list)
                or not call_ids
                or any(
                    not isinstance(call_id, str) or not call_id for call_id in call_ids
                )
                or len(call_ids) != len(set(call_ids))
            ):
                raise ContractError(f"entries.{index}.call_ids are invalid")
            if Path(path_value).parts[0] == "operator" and role != "audit":
                raise ContractError("operator paths may only use the audit role")
            if role == "audit" and Path(path_value).parts[0] != "operator":
                raise ContractError("audit entries must be under operator/")
            entry = dict(raw_entry)
            entry["resolved_path"] = path
            entries.append(entry)
            if role == "evidence_packet":
                packet_paths.add(path_value)

        audit_entries = {
            entry["path"]: entry for entry in entries if entry["role"] == "audit"
        }
        for index, entry in enumerate(entries):
            if entry["role"] in {"raw_evidence", "reader_derivative"}:
                if entry["referenced_by"] not in packet_paths:
                    raise ContractError(
                        f"entries.{index}.referenced_by is not an evidence packet"
                    )
            if entry["role"] == "scorer_discovered_evidence":
                discovered_by = entry["discovered_by"]
                if discovered_by not in audit_entries:
                    raise ContractError(
                        f"entries.{index}.discovered_by is not an audit receipt"
                    )
                if not set(entry["call_ids"]).issubset(
                    set(audit_entries[discovered_by]["call_ids"])
                ):
                    raise ContractError(
                        f"entries.{index}.call_ids exceed discovery receipt scope"
                    )

        refs = [
            {
                "role": "evaluation_context",
                "path": manifest_path.name,
                "sha256": sha256_file(manifest_path),
                "exists": True,
            },
            {
                "role": "task_evaluation",
                "path": "evaluation",
                "sha256": sha256_tree(task_package / "evaluation"),
                "exists": (task_package / "evaluation").exists(),
            },
        ]
        refs.extend(
            {
                "role": entry["role"],
                "path": entry["path"],
                "sha256": entry["sha256"],
                "exists": True,
            }
            for entry in entries
        )
        return ResolvedStageInput(
            task_package=task_package,
            run_root=run_root,
            stage_id=stage_id,
            stage_slug=STAGE_SLUGS[stage_id],
            submission_root=submission_root,
            upstream_roots=(),
            operator_root=None,
            build_record=None,
            handoff_record=None,
            input_refs=refs,
            input_digest=sha256_json(refs),
            context_protocol_id=manifest["protocol_id"],
            context_entries=tuple(entries),
        )

    def resolve_call(
        self, resolved: ResolvedStageInput, call_id: str
    ) -> dict[str, Any]:
        if resolved.context_protocol_id != "evaluation-context/v1":
            raise ContractError("resolved input is not a manifest context")
        selected = [
            entry for entry in resolved.context_entries if call_id in entry["call_ids"]
        ]
        return {
            "protocol_id": resolved.context_protocol_id,
            "call_id": call_id,
            "scientific_refs": tuple(
                {
                    "role": entry["role"],
                    "path": entry["resolved_path"],
                    "sha256": entry["sha256"],
                }
                for entry in selected
                if entry["role"] in SCIENTIFIC_CONTEXT_ROLES
            ),
            "audit_refs": tuple(
                {
                    "role": entry["role"],
                    "path": entry["resolved_path"],
                    "sha256": entry["sha256"],
                }
                for entry in selected
                if entry["role"] == "audit"
            ),
            "scientific_files": tuple(
                entry["resolved_path"]
                for entry in selected
                if entry["role"] in SCIENTIFIC_CONTEXT_ROLES
            ),
            "audit_files": tuple(
                entry["resolved_path"] for entry in selected if entry["role"] == "audit"
            ),
        }


def read_context_record(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}
