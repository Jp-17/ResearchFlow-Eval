"""WP6 native-system input projection contracts."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Mapping

import yaml

from runtime.build_support import (
    BuildSupportError,
    atomic_publish_directory,
    build_condition_fingerprint,
)
from runtime.spec import load_task_spec, render_template


EVIDENCE_OBLIGATION_INDEX_PROTOCOL = "evidence-obligation-index/v1"
NATIVE_LIFECYCLE_CONDITION = "native-lifecycle"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _claim_state_path(spec: Mapping[str, Any]) -> str:
    if spec["schema_version"] >= 6:
        return str(spec["claim_execution_protocol"]["state_path"])
    return str(spec["claim_optimization_loop"]["state_path"])


def _obligation_id(stage: str, canonical_path: str) -> str:
    digest = hashlib.sha256()
    digest.update(stage.encode("utf-8"))
    digest.update(b"\0")
    digest.update(canonical_path.encode("utf-8"))
    return f"{stage}-{digest.hexdigest()[:16]}"


def build_evidence_obligation_index(
    spec: Mapping[str, Any],
    declaration_path: Path,
) -> dict[str, Any]:
    """Derive operator-side obligations for the native execution lifecycle."""

    declaration_path = declaration_path.resolve(strict=True)
    package_root = declaration_path.parent.parent
    claim_state_path = _claim_state_path(spec)
    obligations: list[dict[str, str]] = []
    excluded: list[dict[str, str]] = []

    for stage in spec["stage_order"]:
        for entry in spec["required_outputs"][stage]:
            declared_path = entry["path"]
            canonical_path = Path(declared_path).as_posix()
            output_kind = "directory" if declared_path.endswith("/") else "file"
            if canonical_path == claim_state_path:
                excluded.append(
                    {
                        "stage": stage,
                        "path": canonical_path,
                        "reason": "claim_optimization_loop.state_path",
                    }
                )
                continue
            obligations.append(
                {
                    "obligation_id": _obligation_id(stage, canonical_path),
                    "stage": stage,
                    "canonical_path": canonical_path,
                    "output_kind": output_kind,
                    "description": entry["description"],
                }
            )

    return {
        "protocol_id": EVIDENCE_OBLIGATION_INDEX_PROTOCOL,
        "condition_id": NATIVE_LIFECYCLE_CONDITION,
        "source_schema_version": spec["schema_version"],
        "source_declaration": declaration_path.relative_to(package_root).as_posix(),
        "source_declaration_sha256": _sha256_file(declaration_path),
        "obligations": obligations,
        "excluded": excluded,
    }


NATIVE_PROJECTION_PROTOCOL = "native-projection/v3"
NATIVE_TASK_MANIFEST_PROTOCOL = "native-task-manifest/v1"
NATIVE_PROFILE_PROTOCOL = "native-projection-profile/v1"


class NativeProjectionError(RuntimeError):
    """Raised when a native projection cannot be built without ambiguity."""


def _repository_root(path: Path) -> Path:
    for candidate in (path.resolve(), *path.resolve().parents):
        if (candidate / ".git").exists():
            return candidate
    raise NativeProjectionError(f"profile is not inside a Git repository: {path}")


def _safe_relative(value: Any, label: str, *, first: str | None = None) -> Path:
    if not isinstance(value, str) or not value:
        raise NativeProjectionError(f"{label} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise NativeProjectionError(f"{label} must be relative: {value}")
    if first is not None and (not path.parts or path.parts[0] != first):
        raise NativeProjectionError(f"{label} must be under {first}/: {value}")
    return path


def _regular_source(root: Path, value: str, label: str) -> Path:
    relative = _safe_relative(value, label)
    current = root.resolve()
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise NativeProjectionError(f"{label} may not traverse a symlink")
    try:
        resolved = current.resolve(strict=True)
    except OSError as exc:
        raise NativeProjectionError(f"{label} is unresolved: {value}") from exc
    if root.resolve() not in resolved.parents or not resolved.is_file():
        raise NativeProjectionError(f"{label} is outside its source root: {value}")
    return resolved


def _load_profile(profile_path: Path) -> tuple[dict[str, Any], Path]:
    profile_path = profile_path.resolve(strict=True)
    repo_root = _repository_root(profile_path)
    try:
        value = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise NativeProjectionError(
            f"cannot load native projection profile: {exc}"
        ) from exc
    if not isinstance(value, dict) or set(value) != {
        "schema_version",
        "protocol_id",
        "profile_id",
        "profile_version",
        "system_id",
        "mode",
        "documents",
    }:
        raise NativeProjectionError("native projection profile fields are invalid")
    profile = dict(value)
    if (
        profile["schema_version"] != 1
        or profile["protocol_id"] != NATIVE_PROFILE_PROTOCOL
    ):
        raise NativeProjectionError("native projection profile protocol is invalid")
    if profile["mode"] != "M1":
        raise NativeProjectionError("WP6 v1 native projections require mode M1")
    for field in ("profile_id", "system_id"):
        if not isinstance(profile[field], str) or not profile[field]:
            raise NativeProjectionError(f"profile {field} is invalid")
    if (
        not isinstance(profile["profile_version"], int)
        or profile["profile_version"] < 1
    ):
        raise NativeProjectionError("profile_version must be a positive integer")
    if not isinstance(profile["documents"], list) or not profile["documents"]:
        raise NativeProjectionError("profile documents must be a non-empty list")
    return profile, repo_root


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_native_projection(
    task_package: Path,
    profile_path: Path,
    destination: Path,
) -> dict[str, Any]:
    """Build one immutable, system-profiled M1 native input projection."""

    task_package = task_package.resolve(strict=True)
    declaration_path = task_package / "runtime" / "agent_space.yaml"
    spec = load_task_spec(declaration_path)
    profile, repo_root = _load_profile(profile_path)
    obligation_index = build_evidence_obligation_index(spec, declaration_path)
    obligations = [
        {
            "obligation_id": entry["obligation_id"],
            "stage": entry["stage"],
            "description": entry["description"],
        }
        for entry in obligation_index["obligations"]
    ]
    resource_roles = (
        "time_series_data"
        if spec["agent_task_id"] == "NRB-PAPER-002"
        else "time_series_data"
        if spec["agent_task_id"] == "NRB-PAPER-002"
        else "falcon_nwb_data",
        "task_python_environment",
        "iclr_2027_template",
    )
    resource_locators = [
        {
            "mount_id": f"approved-read-{index:02d}",
            "target": f"$NRB_INPUT_ROOT/mounts/approved-read-{index:02d}",
            "role": resource_roles[index - 1],
            "stages": entry["stages"],
        }
        for index, entry in enumerate(spec["resources"]["approved_read_paths"], start=1)
    ]
    runtime_constraints = _json_text(
        {
            "budget": spec["budgets"]["M1"]["FULL"],
            "cutoff": spec["cutoff"],
            "evaluation_mode": spec["evaluation_mode"],
            "evidence_requirements": "evidence_requirements.json",
            "network_rules": spec["network_rules"],
            "resource_locators": resource_locators,
        }
    )
    context = {
        "condition_id_json": _json_text(NATIVE_LIFECYCLE_CONDITION),
        "task_id_json": _json_text(spec["task_id"]),
        "agent_task_id_json": _json_text(spec["agent_task_id"]),
        "time_budget_hours_json": _json_text(
            spec["budgets"]["M1"]["FULL"]["wall_clock_seconds"] / 3600
        ),
        "research_overview": spec["research_overview"],
        "research_overview_json": _json_text(spec["research_overview"]),
        "cutoff_json": _json_text(spec["cutoff"]),
        "evaluation_mode_json": _json_text(spec["evaluation_mode"]),
        "stage_order_json": _json_text(spec["stage_order"]),
        "obligations_json": _json_text(obligations),
        "budget_json": _json_text(spec["budgets"]["M1"]["FULL"]),
        "network_rules_json": _json_text(spec["network_rules"]),
        "resource_locators_json": _json_text(resource_locators),
        "runtime_constraints_json": _json_text(runtime_constraints),
    }
    receipt: dict[str, Any] = {}

    def materialize(staging: Path) -> None:
        native_root = staging / "native"
        operator_root = staging / "operator"
        native_root.mkdir()
        operator_root.mkdir()
        source_records: list[dict[str, Any]] = []
        occupied: set[str] = set()

        def copy_visible(
            source_value: str,
            target_value: str,
            source_kind: str,
            stages: list[str],
        ) -> None:
            source = _regular_source(
                task_package, source_value, f"{source_kind}.source"
            )
            target_relative = _safe_relative(
                target_value, f"{source_kind}.target", first="native"
            )
            target_key = target_relative.as_posix()
            if target_key in occupied:
                raise NativeProjectionError(
                    f"duplicate projection target: {target_key}"
                )
            occupied.add(target_key)
            target = staging / target_relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(0o644)
            record = {
                "source_kind": source_kind,
                "source": source.relative_to(task_package).as_posix(),
                "source_sha256": _sha256_file(source),
                "target": target_key,
                "target_sha256": _sha256_file(target),
                "transform": "exact-copy",
                "stages": list(stages),
            }
            source_records.append(record)

        for asset_id in spec["visible_inputs"]["M1"]["FULL"]:
            asset = spec["visible_assets"][asset_id]
            copy_visible(
                asset["source"],
                f"native/{asset['destination']}",
                f"visible_asset:{asset_id}",
                [str(asset["source_stage"])],
            )
        for stage in spec["stage_order"]:
            copy_visible(
                spec["stage_instructions"][stage],
                f"native/instructions/{stage}.md",
                f"stage_instruction:{stage}",
                [stage],
            )
        for card_id, card in sorted(spec["resources"]["cards"].items()):
            suffix = Path(card["path"]).suffix or ".md"
            copy_visible(
                card["path"],
                f"native/resources/{card_id}{suffix}",
                f"resource_card:{card_id}",
                list(card["stages"]),
            )

        template_records: list[dict[str, Any]] = []
        deferred_context = {
            "task_brief",
            "task_brief_json",
            "arc_topic_message",
            "task_delivery_message",
            "task_delivery_message_json",
            "task_manifest_sha256",
            "task_navigation",
            "task_navigation_json",
        }

        def render_document(index: int, raw_document: Any) -> None:
            if not isinstance(raw_document, dict) or set(raw_document) != {
                "target",
                "template",
                "values",
            }:
                raise NativeProjectionError(f"profile documents.{index} is invalid")
            target_relative = _safe_relative(
                raw_document["target"],
                f"profile documents.{index}.target",
                first="native",
            )
            target_key = target_relative.as_posix()
            if target_key in occupied:
                raise NativeProjectionError(
                    f"duplicate projection target: {target_key}"
                )
            values = raw_document["values"]
            if (
                not isinstance(values, list)
                or not values
                or any(value not in context for value in values)
                or len(values) != len(set(values))
            ):
                raise NativeProjectionError(
                    f"profile documents.{index}.values are invalid"
                )
            template = _regular_source(
                repo_root,
                raw_document["template"],
                f"profile documents.{index}.template",
            )
            rendered = render_template(
                template.read_text(encoding="utf-8"),
                {value: context[value] for value in values},
            )
            target = staging / target_relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(rendered, encoding="utf-8")
            target.chmod(0o644)
            if target.suffix == ".json":
                try:
                    json.loads(rendered)
                except json.JSONDecodeError as exc:
                    raise NativeProjectionError(
                        f"rendered JSON is invalid: {target_key}"
                    ) from exc
            occupied.add(target_key)
            template_records.append(
                {
                    "template": template.relative_to(repo_root).as_posix(),
                    "template_sha256": _sha256_file(template),
                    "target": target_key,
                    "target_sha256": _sha256_file(target),
                    "transform": "strict-template-render",
                    "values": list(values),
                }
            )

        deferred_documents: list[tuple[int, Any]] = []
        for index, raw_document in enumerate(profile["documents"]):
            values = (
                raw_document.get("values", []) if isinstance(raw_document, dict) else []
            )
            if any(value in deferred_context for value in values):
                deferred_documents.append((index, raw_document))
            else:
                render_document(index, raw_document)

        evidence_target = native_root / "evidence_requirements.json"
        if not evidence_target.is_file():
            raise NativeProjectionError(
                "native projection must render evidence_requirements.json before its entry"
            )
        brief_sections = [
            "# Complete NRB native task brief",
            "",
            "## Research overview",
            "",
            "Source: runtime/agent_space.yaml#research_overview",
            "SHA-256: "
            + hashlib.sha256(spec["research_overview"].encode()).hexdigest(),
            "",
            spec["research_overview"].rstrip("\n"),
        ]
        brief_inputs = [
            (
                Path(record["target"]).relative_to("native").as_posix(),
                record["source_kind"],
                record["stages"],
            )
            for record in source_records
        ]
        brief_inputs.append(
            (
                "evidence_requirements.json",
                "evidence_requirements",
                list(spec["stage_order"]),
            )
        )
        for relative, role, stages in brief_inputs:
            source = native_root / relative
            brief_sections.extend(
                [
                    "",
                    f"## {role}",
                    "",
                    f"Source: {relative}",
                    f"Stages: {', '.join(stages)}",
                    f"SHA-256: {_sha256_file(source)}",
                    "",
                    source.read_text(encoding="utf-8").rstrip("\n"),
                ]
            )
        task_brief = "\n".join(brief_sections).rstrip() + "\n"
        brief_path = native_root / "task_brief.md"
        brief_path.write_text(task_brief, encoding="utf-8")
        brief_path.chmod(0o644)
        occupied.add("native/task_brief.md")

        manifest_documents = [
            {
                "path": relative,
                "role": role,
                "stages": stages,
                "bytes": (native_root / relative).stat().st_size,
                "sha256": _sha256_file(native_root / relative),
            }
            for relative, role, stages in brief_inputs
        ]
        manifest_documents.append(
            {
                "path": "task_brief.md",
                "role": "complete_native_task_brief",
                "stages": list(spec["stage_order"]),
                "bytes": brief_path.stat().st_size,
                "sha256": _sha256_file(brief_path),
            }
        )
        task_manifest = {
            "protocol_id": NATIVE_TASK_MANIFEST_PROTOCOL,
            "scope": "canonical_task_documents_excluding_manifest_and_delivery_entries",
            "condition_id": NATIVE_LIFECYCLE_CONDITION,
            "task_id": spec["agent_task_id"]
            if spec["agent_task_id"] == "NRB-PAPER-002"
            else spec["task_id"],
            "mode": profile["mode"],
            "system_id": profile["system_id"],
            "documents": manifest_documents,
            "resource_locators": resource_locators,
        }
        manifest_path = native_root / "task_manifest.json"
        manifest_path.write_text(
            json.dumps(task_manifest, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        manifest_path.chmod(0o644)
        occupied.add("native/task_manifest.json")
        task_manifest_sha256 = _sha256_file(manifest_path)
        delivery_header = (
            "NRB native input delivery\n"
            "Concrete input root for this run: /nrb/input\n"
            "Use $NRB_INPUT_ROOT in executable code and append the relative paths below.\n"
            "Approved resources are declared through the soft-boundary symlink locators "
            "under $NRB_INPUT_ROOT/mounts/approved-read-NN.\n"
            f"Task manifest SHA-256: {task_manifest_sha256}\n\n"
        )
        task_delivery_message = delivery_header + task_brief
        # ARC uses one field both as a scientific topic/search seed and as ACP prompt
        # context. Keep the scientific question first so upstream query extraction sees
        # the task domain, while retaining the exact complete contract after a delimiter.
        arc_topic_message = (
            spec["research_overview"].rstrip("\n")
            + "\n\n--- Complete NRB task contract (agent-visible) ---\n\n"
            + delivery_header
            + task_brief
        )
        task_navigation = (
            "The complete task is in the initial message and /nrb/input/task_brief.md. "
            "Canonical input documents are under /nrb/input/inputs/upstream, "
            "/nrb/input/instructions, and /nrb/input/resources; evidence requirements are "
            "/nrb/input/evidence_requirements.json. Approved resources use the "
            "/nrb/input/mounts/approved-read-NN soft-boundary symlink locators. "
            f"Task manifest SHA-256: {task_manifest_sha256}. "
            "Use only the declared visible task and do not search for evaluator or hidden assets."
        )
        context.update(
            {
                "task_brief": task_brief,
                "task_brief_json": _json_text(task_brief),
                "arc_topic_message": arc_topic_message,
                "task_delivery_message": task_delivery_message,
                "task_delivery_message_json": _json_text(task_delivery_message),
                "task_manifest_sha256": task_manifest_sha256,
                "task_navigation": task_navigation,
                "task_navigation_json": _json_text(task_navigation),
            }
        )
        for index, raw_document in deferred_documents:
            render_document(index, raw_document)

        identity = {
            "protocol_id": NATIVE_PROJECTION_PROTOCOL,
            "condition_id": NATIVE_LIFECYCLE_CONDITION,
            "profile_id": profile["profile_id"],
            "profile_version": profile["profile_version"],
            "system_id": profile["system_id"],
            "source_declaration_sha256": obligation_index["source_declaration_sha256"],
        }
        fingerprint = build_condition_fingerprint(native_root, identity)
        receipt.update(
            {
                "protocol_id": NATIVE_PROJECTION_PROTOCOL,
                "profile_id": profile["profile_id"],
                "profile_version": profile["profile_version"],
                "system_id": profile["system_id"],
                "condition_id": NATIVE_LIFECYCLE_CONDITION,
                "source_schema_version": spec["schema_version"],
                "source_declaration": "runtime/agent_space.yaml",
                "source_declaration_sha256": obligation_index[
                    "source_declaration_sha256"
                ],
                "profile_sha256": _sha256_file(profile_path),
                "projection_sha256": fingerprint["sha256"],
                "projection_fingerprint": fingerprint,
                "source_records": source_records,
                "template_records": template_records,
                "resource_locator_sources": [
                    {
                        "mount_id": locator["mount_id"],
                        "source_path": entry["path"],
                        "role": locator["role"],
                        "stages": entry["stages"],
                    }
                    for locator, entry in zip(
                        resource_locators,
                        spec["resources"]["approved_read_paths"],
                    )
                ],
                "evidence_obligation_index": obligation_index,
                "task_manifest": "native/task_manifest.json",
                "task_manifest_sha256": task_manifest_sha256,
                "task_brief": "native/task_brief.md",
                "task_brief_sha256": _sha256_file(brief_path),
            }
        )
        (operator_root / "projection.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    try:
        atomic_publish_directory(destination, materialize)
    except BuildSupportError as exc:
        raise NativeProjectionError(str(exc)) from exc
    return receipt
