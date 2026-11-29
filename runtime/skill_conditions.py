"""Strict loading and materialization of WP4 skill conditions."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

import yaml

from runtime.source_admission import SourceAdmissionError, admit_source_snapshot
from runtime.skill_dependency_closure import (
    SkillDependencyError,
    resolve_skill_dependency_contract,
)


class ConditionError(RuntimeError):
    """Raised when a skill condition cannot be materialized safely."""


REGISTRY_KEYS = {"schema_version", "conditions"}
CONDITION_STATUS_KEYS = {"status", "superseded_by", "status_note"}
CONDITION_KEYS = CONDITION_STATUS_KEYS | {
    "construct_label",
    "source_package",
    "entry_skills",
    "allowed_work_roots",
    "disabled_capabilities",
    "degradation_notes",
    "compatibility_policy",
    "model_normalization",
    "blank_state",
    "allowed_modes",
    "selected_overlays",
    "source_manifest",
    "native_contract",
    "reviewer_policy",
}
LEGACY_CONDITION_KEYS = (CONDITION_KEYS - CONDITION_STATUS_KEYS) | {
    "claim_optimization_loop_treatment"
}
CONDITION_STATUSES = {"formal", "candidate", "historical"}
SOURCE_KEYS = {
    "schema_version",
    "bundle_id",
    "scope_label",
    "upstream_url",
    "upstream_ref",
    "retrieved_at",
    "local_cache_path",
    "license",
    "license_file_sha256",
    "source_tree_sha256",
    "dependency_closure_sha256",
}
MANIFEST_KEYS = {
    "schema_version",
    "selected_paths",
    "allowed_executables",
    "projections",
    "required_instruction_files",
    "excluded_capability_paths",
    "dependency_reasons",
    "overlays",
    "dependency_closure_sha256",
    "skill_dependency_contract",
}
PROJECTION_KEYS = {"source", "destination"}
OVERLAY_KEYS = {
    "source",
    "base_source",
    "destination",
    "base_sha256",
    "result_sha256",
}
NATIVE_CONTRACT_KEYS = {
    "entry_name",
    "invocation",
    "projection_integrity",
    "overlays_allowed",
}
REVIEWER_POLICY = {
    "enabled": True,
    "required_when_requested_by_skill": True,
    "transport": "harness-native-subagent",
    "model_source": "inherit-executor-exact",
    "context": "independent",
    "cross_family_routing": "forbidden",
    "mcp_routing": "forbidden",
    "positive_assurance": "provisional",
}


def _load_yaml_mapping(path: Path, *, label: str) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConditionError(f"cannot load {label} {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ConditionError(f"{label} must be a mapping: {path}")
    return value


def _strict_keys(value: Mapping[str, Any], allowed: set[str], *, label: str) -> None:
    unknown = set(value) - allowed
    if unknown:
        raise ConditionError(f"unknown {label} keys: {', '.join(sorted(unknown))}")


def _safe_relative(value: str, *, label: str) -> PurePosixPath:
    if not isinstance(value, str):
        raise ConditionError(f"{label} must be a string")
    path = PurePosixPath(value)
    if not value or path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ConditionError(f"unsafe {label}: {value!r}")
    return path


def _source_package_path(registry_path: Path, value: Any) -> Path:
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise ConditionError(f"unsafe source_package: {value!r}")
    repository_root = registry_path.parent.parent.resolve(strict=True)
    try:
        package = (registry_path.parent / value).resolve(strict=True)
    except OSError as exc:
        raise ConditionError(f"cannot resolve source_package {value!r}: {exc}") from exc
    if package != repository_root and repository_root not in package.parents:
        raise ConditionError(f"source_package escapes repository root: {value!r}")
    return package


def _string_list(value: Any, *, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConditionError(f"{label} must be a list of strings")
    return list(value)


def _selected_covers(source: str, selected_paths: list[str]) -> bool:
    return any(
        source == item or source.startswith(f"{item}/") for item in selected_paths
    )


def _copy_projection(source: Path, destination: Path) -> None:
    if destination.exists():
        raise ConditionError(f"projection destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, copy_function=shutil.copy2)
    else:
        shutil.copy2(source, destination)


def _projection_files(
    source: Path,
    destination: Path,
    source_relative: str,
    destination_relative: str,
) -> list[dict[str, str]]:
    pairs: list[tuple[Path, Path, str, str]] = []
    if source.is_dir():
        for source_file in sorted(path for path in source.rglob("*") if path.is_file()):
            child = source_file.relative_to(source).as_posix()
            pairs.append(
                (
                    source_file,
                    destination / child,
                    f"{source_relative}/{child}",
                    f"{destination_relative}/{child}",
                )
            )
    else:
        pairs.append((source, destination, source_relative, destination_relative))
    records = []
    for source_file, destination_file, source_name, destination_name in pairs:
        source_hash = hashlib.sha256(source_file.read_bytes()).hexdigest()
        destination_hash = hashlib.sha256(destination_file.read_bytes()).hexdigest()
        if source_hash != destination_hash:
            raise ConditionError(f"native projection hash mismatch: {destination_name}")
        records.append(
            {
                "source": source_name,
                "destination": destination_name,
                "sha256": source_hash,
            }
        )
    return records


def materialize_skill_condition(
    agent_space: Path,
    condition_id: str,
    registry_path: Path,
    *,
    expected_status: str = "formal",
) -> dict[str, Any]:
    """Validate a registered source package and project its selected files."""

    agent_space = agent_space.resolve(strict=True)
    registry_path = registry_path.resolve(strict=True)
    registry = _load_yaml_mapping(registry_path, label="condition registry")
    _strict_keys(registry, REGISTRY_KEYS, label="registry")
    registry_schema_version = registry.get("schema_version")
    if registry_schema_version not in {1, 2}:
        raise ConditionError("condition registry schema_version must be 1 or 2")
    conditions = registry.get("conditions")
    if not isinstance(conditions, dict) or condition_id not in conditions:
        raise ConditionError(f"unknown skill condition: {condition_id}")
    condition = conditions[condition_id]
    if not isinstance(condition, dict):
        raise ConditionError(f"condition {condition_id} must be a mapping")
    condition_keys = (
        LEGACY_CONDITION_KEYS if registry_schema_version == 1 else CONDITION_KEYS
    )
    _strict_keys(condition, condition_keys, label=f"condition {condition_id}")

    required = {
        "construct_label",
        "source_package",
        "entry_skills",
        "allowed_work_roots",
        "disabled_capabilities",
        "degradation_notes",
        "allowed_modes",
    }
    if registry_schema_version == 1:
        required.add("claim_optimization_loop_treatment")
    else:
        required.add("status")
    missing = required - set(condition)
    if missing:
        raise ConditionError(
            f"condition {condition_id} missing keys: {', '.join(sorted(missing))}"
        )
    if not isinstance(condition["construct_label"], str):
        raise ConditionError("construct_label must be a string")
    condition_status = condition.get("status")
    if registry_schema_version == 2:
        if expected_status not in CONDITION_STATUSES:
            raise ConditionError(
                "expected skill condition status must be formal, candidate or historical"
            )
        if condition_status not in CONDITION_STATUSES:
            raise ConditionError(
                f"condition {condition_id} has invalid status: {condition_status!r}"
            )
        if condition_status != expected_status:
            raise ConditionError(
                f"condition {condition_id} status is {condition_status}; "
                f"caller requires {expected_status}"
            )
        superseded_by = condition.get("superseded_by")
        if superseded_by is not None and (
            not isinstance(superseded_by, str) or not superseded_by
        ):
            raise ConditionError("superseded_by must be a non-empty string")
        status_note = condition.get("status_note")
        if status_note is not None and (
            not isinstance(status_note, str) or not status_note.strip()
        ):
            raise ConditionError("status_note must be a non-empty string")
    if not isinstance(condition["entry_skills"], dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in condition["entry_skills"].items()
    ):
        raise ConditionError("entry_skills must be a string mapping")
    work_roots = _string_list(
        condition["allowed_work_roots"], label="allowed_work_roots"
    )
    disabled = _string_list(
        condition["disabled_capabilities"], label="disabled_capabilities"
    )
    degradations = _string_list(
        condition["degradation_notes"], label="degradation_notes"
    )
    allowed_modes = _string_list(condition["allowed_modes"], label="allowed_modes")
    selected_overlays = _string_list(
        condition.get("selected_overlays", []), label="selected_overlays"
    )
    if len(selected_overlays) != len(set(selected_overlays)):
        raise ConditionError("selected_overlays must not contain duplicates")

    native_contract = condition.get("native_contract")
    reviewer_policy = condition.get("reviewer_policy")
    if (native_contract is None) != (reviewer_policy is None):
        raise ConditionError(
            "native_contract and reviewer_policy must be declared together"
        )
    if native_contract is not None:
        if not isinstance(native_contract, dict):
            raise ConditionError("native_contract must be a mapping")
        _strict_keys(native_contract, NATIVE_CONTRACT_KEYS, label="native_contract")
        if set(native_contract) != NATIVE_CONTRACT_KEYS:
            raise ConditionError("native_contract is incomplete")
        entry_name = native_contract["entry_name"]
        invocation = native_contract["invocation"]
        if entry_name not in condition["entry_skills"]:
            raise ConditionError("native entry_name is absent from entry_skills")
        if invocation not in {f"${entry_name}", f"/{entry_name}"}:
            raise ConditionError("native invocation does not match entry_name")
        expected_prefix = (
            ".agents/skills/" if invocation.startswith("$") else ".claude/skills/"
        )
        entry_path = condition["entry_skills"][entry_name]
        if entry_path != f"{expected_prefix}{entry_name}/SKILL.md":
            raise ConditionError(
                "native entry is not in its harness discovery directory"
            )
        if native_contract["projection_integrity"] != "upstream-byte-identical":
            raise ConditionError(
                "native projection_integrity must be upstream-byte-identical"
            )
        if native_contract["overlays_allowed"] is not False or selected_overlays:
            raise ConditionError("native condition must not select overlays")
        if any("reviewer" in item.lower() for item in disabled):
            raise ConditionError(
                "native reviewer capability must not appear in disabled_capabilities"
            )
        if reviewer_policy != REVIEWER_POLICY:
            raise ConditionError(
                "native reviewer_policy must enable exact-model independent reviewers"
            )
        normalization = condition.get("model_normalization")
        if not isinstance(normalization, dict):
            raise ConditionError("native condition requires model_normalization")
        executor = normalization.get("executor")
        reviewer = normalization.get("reviewer")
        if (
            not isinstance(executor, str)
            or not isinstance(reviewer, str)
            or reviewer != executor
        ):
            raise ConditionError(
                "native reviewer must inherit the executor exact model/effort"
            )
        compatibility = condition.get("compatibility_policy")
        if not isinstance(compatibility, dict):
            raise ConditionError("native condition requires compatibility_policy")
        entry_name = native_contract["entry_name"]
        cadence = compatibility.get("cadence")
        if entry_name == "autoresearch":
            expected_mode = (
                "codex-queue-sidecar"
                if invocation.startswith("$")
                else "claude-native-loop"
            )
            if cadence is not None and (
                not isinstance(cadence, dict)
                or cadence.get("mode") != expected_mode
                or cadence.get("interval_seconds") != 1200
                or not isinstance(cadence.get("heartbeat"), str)
                or not cadence["heartbeat"].strip()
            ):
                raise ConditionError(
                    "declared native autoresearch cadence must match its historical harness contract"
                )
            loop_observation = compatibility.get("upstream_loop_observation")
            if loop_observation is not None and (
                invocation.startswith("$")
                or loop_observation != "telemetry-only"
                or cadence is not None
            ):
                raise ConditionError(
                    "upstream loop observation is Claude-only telemetry without NRB cadence"
                )
        elif cadence is not None:
            raise ConditionError("native ARIS must not receive an injected cadence")
        if (
            entry_name == "research-pipeline"
            and compatibility.get("reviewer_transport_mapping")
            != "harness-native-subagent"
        ):
            raise ConditionError(
                "native ARIS requires harness-native-subagent reviewer mapping"
            )
    legacy_loop_treatment = condition.get("claim_optimization_loop_treatment")
    if registry_schema_version == 1 and legacy_loop_treatment not in {
        "on",
        "off",
        "not_applicable",
    }:
        raise ConditionError("invalid legacy claim_optimization_loop_treatment")

    blank_directories: list[Path] = []
    if "blank_state" in condition:
        blank_state = condition["blank_state"]
        if not isinstance(blank_state, dict) or set(blank_state) != {"directories"}:
            raise ConditionError("blank_state must contain only directories")
        for index, relative in enumerate(
            _string_list(blank_state["directories"], label="blank_state.directories")
        ):
            safe = _safe_relative(relative, label=f"blank directory {index}")
            destination = agent_space / Path(*safe.parts)
            if destination.exists():
                raise ConditionError(
                    f"blank-state destination already exists: {relative}"
                )
            blank_directories.append(destination)

    source_admission = None
    closure_identity = None
    skill_dependency_audit = None
    native_skill_root = None
    projections: list[tuple[Path, Path, str, str]] = []
    overlays: list[dict[str, Any]] = []
    selected_manifest_name = "MANIFEST.yaml"
    package_reference = condition["source_package"]
    if package_reference is not None:
        package = _source_package_path(registry_path, package_reference)
        if not package.is_dir():
            raise ConditionError(f"source_package is not a directory: {package}")
        source = _load_yaml_mapping(package / "SOURCE.yaml", label="source manifest")
        raw_manifest_name = condition.get("source_manifest", "MANIFEST.yaml")
        safe_manifest_name = _safe_relative(raw_manifest_name, label="source_manifest")
        manifest_path = package / Path(*safe_manifest_name.parts)
        try:
            resolved_manifest_path = manifest_path.resolve(strict=True)
        except OSError as exc:
            raise ConditionError(f"cannot resolve source_manifest: {exc}") from exc
        if (
            manifest_path.is_symlink()
            or not resolved_manifest_path.is_file()
            or (
                resolved_manifest_path != package
                and package not in resolved_manifest_path.parents
            )
        ):
            raise ConditionError(
                "source_manifest must be a repository-local regular file"
            )
        selected_manifest_name = safe_manifest_name.as_posix()
        manifest = _load_yaml_mapping(resolved_manifest_path, label="closure manifest")
        _strict_keys(source, SOURCE_KEYS, label="source manifest")
        _strict_keys(manifest, MANIFEST_KEYS, label="closure manifest")
        if source.get("schema_version") != 1 or manifest.get("schema_version") not in {
            1,
            2,
        }:
            raise ConditionError(
                "source schema_version must be 1 and closure manifest schema_version "
                "must be 1 or 2"
            )

        selected_paths = _string_list(
            manifest.get("selected_paths"), label="selected_paths"
        )
        allowed_executables = _string_list(
            manifest.get("allowed_executables"), label="allowed_executables"
        )
        cache_value = source.get("local_cache_path")
        commit = source.get("upstream_ref")
        if not isinstance(cache_value, str) or not isinstance(commit, str):
            raise ConditionError(
                "source manifest needs local_cache_path and upstream_ref"
            )
        cache_value = (
            str((package / cache_value).resolve())
            if not Path(cache_value).is_absolute()
            else cache_value
        )
        expected_license_hash = source.get("license_file_sha256")
        if not isinstance(expected_license_hash, str):
            raise ConditionError("source manifest needs license_file_sha256")
        for label, license_path in (
            ("upstream", Path(cache_value) / "LICENSE"),
            ("vendored", package / "LICENSE"),
        ):
            if license_path.is_symlink() or not license_path.is_file():
                raise ConditionError(
                    f"{label} LICENSE must be a regular non-symlink file"
                )
            observed_license_hash = hashlib.sha256(
                license_path.read_bytes()
            ).hexdigest()
            if observed_license_hash != expected_license_hash:
                raise ConditionError(
                    f"{label} LICENSE hash mismatch: expected {expected_license_hash}, "
                    f"observed {observed_license_hash}"
                )
        try:
            source_admission = admit_source_snapshot(
                Path(cache_value),
                expected_commit=commit,
                selected_paths=selected_paths,
                allowed_executables=allowed_executables,
            )
        except SourceAdmissionError as exc:
            raise ConditionError(str(exc)) from exc
        for key in ("source_tree_sha256", "dependency_closure_sha256"):
            expected = source.get(key)
            if key == "dependency_closure_sha256":
                expected = manifest.get(key, expected)
            if not isinstance(expected, str) or source_admission[key] != expected:
                raise ConditionError(
                    f"{key} mismatch: expected {expected}, observed {source_admission[key]}"
                )
        closure_identity = source_admission["dependency_closure_sha256"]

        raw_projections = manifest.get("projections")
        if not isinstance(raw_projections, list):
            raise ConditionError("projections must be a list")
        raw_projections = list(raw_projections)
        dependency_contract = manifest.get("skill_dependency_contract")
        if manifest.get("schema_version") == 2 and dependency_contract is None:
            raise ConditionError(
                "closure manifest schema_version 2 requires skill_dependency_contract"
            )
        if dependency_contract is not None:
            if native_contract is None:
                raise ConditionError(
                    "skill_dependency_contract requires a native condition"
                )
            if not isinstance(dependency_contract, dict):
                raise ConditionError("skill_dependency_contract must be a mapping")
            native_skill_root = (
                ".agents/skills"
                if native_contract["invocation"].startswith("$")
                else ".claude/skills"
            )
            try:
                generated, skill_dependency_audit = resolve_skill_dependency_contract(
                    Path(cache_value),
                    dependency_contract,
                    selected_paths=selected_paths,
                    disabled_capabilities=disabled,
                    native_skill_root=native_skill_root,
                )
            except SkillDependencyError as exc:
                raise ConditionError(str(exc)) from exc
            raw_projections.extend(generated)
        destinations: dict[str, str] = {}
        for index, raw_projection in enumerate(raw_projections):
            if not isinstance(raw_projection, dict):
                raise ConditionError(f"projection {index} must be a mapping")
            _strict_keys(raw_projection, PROJECTION_KEYS, label=f"projection {index}")
            if set(raw_projection) != PROJECTION_KEYS:
                raise ConditionError(f"projection {index} needs source and destination")
            source_relative = _safe_relative(
                raw_projection["source"], label=f"projection {index} source"
            ).as_posix()
            destination_relative = _safe_relative(
                raw_projection["destination"], label=f"projection {index} destination"
            ).as_posix()
            if not _selected_covers(source_relative, selected_paths):
                raise ConditionError(
                    f"projection source not covered by selected_paths: {source_relative}"
                )
            if destination_relative in destinations:
                raise ConditionError(
                    f"duplicate projection destination: {destination_relative}"
                )
            destinations[destination_relative] = source_relative
            source_path = Path(cache_value) / Path(
                *PurePosixPath(source_relative).parts
            )
            destination_path = agent_space / Path(
                *PurePosixPath(destination_relative).parts
            )
            if destination_path.exists():
                raise ConditionError(
                    f"projection destination already exists: {destination_relative}"
                )
            projections.append(
                (source_path, destination_path, source_relative, destination_relative)
            )

        if native_contract is not None:
            required_instruction_files = _string_list(
                manifest.get("required_instruction_files"),
                label="required_instruction_files",
            )
            if not required_instruction_files:
                raise ConditionError("native manifest requires instruction files")
            for index, relative in enumerate(required_instruction_files):
                safe = _safe_relative(relative, label=f"required instruction {index}")
                value = safe.as_posix()
                if not _selected_covers(value, selected_paths):
                    raise ConditionError(
                        f"required instruction is outside selected closure: {value}"
                    )
                if not (Path(cache_value) / Path(*safe.parts)).is_file():
                    raise ConditionError(f"required instruction is missing: {value}")
            entry_destination = condition["entry_skills"][native_contract["entry_name"]]
            if not any(
                entry_destination == destination
                or entry_destination.startswith(f"{destination}/")
                for _, _, _, destination in projections
            ):
                raise ConditionError("native entry is absent from projection map")
        raw_overlays = manifest.get("overlays", {})
        if not isinstance(raw_overlays, dict) or not all(
            isinstance(key, str) and isinstance(value, dict)
            for key, value in raw_overlays.items()
        ):
            raise ConditionError("overlays must be a mapping of mappings")
        for overlay_id in selected_overlays:
            if overlay_id not in raw_overlays:
                raise ConditionError(f"unknown selected overlay: {overlay_id}")
            raw_overlay = raw_overlays[overlay_id]
            _strict_keys(raw_overlay, OVERLAY_KEYS, label=f"overlay {overlay_id}")
            if set(raw_overlay) != OVERLAY_KEYS:
                raise ConditionError(f"overlay {overlay_id} is incomplete")
            source_relative = _safe_relative(
                raw_overlay["source"], label=f"overlay {overlay_id} source"
            )
            base_relative = _safe_relative(
                raw_overlay["base_source"], label=f"overlay {overlay_id} base_source"
            ).as_posix()
            destination_relative = _safe_relative(
                raw_overlay["destination"], label=f"overlay {overlay_id} destination"
            ).as_posix()
            destination_matches_base = any(
                (
                    destination_relative == projected_destination
                    and base_relative == projected_source
                )
                or (
                    destination_relative.startswith(f"{projected_destination}/")
                    and base_relative
                    == projected_source
                    + destination_relative[len(projected_destination) :]
                )
                for projected_destination, projected_source in destinations.items()
            )
            if not destination_matches_base:
                raise ConditionError(
                    f"overlay {overlay_id} destination is not projected from its base_source"
                )
            overlay_path = package / Path(*source_relative.parts)
            try:
                resolved_overlay = overlay_path.resolve(strict=True)
            except OSError as exc:
                raise ConditionError(
                    f"cannot resolve overlay {overlay_id} source: {exc}"
                ) from exc
            if (
                overlay_path.is_symlink()
                or not resolved_overlay.is_file()
                or (
                    resolved_overlay != package
                    and package not in resolved_overlay.parents
                )
            ):
                raise ConditionError(
                    f"overlay {overlay_id} source must be a repository-local regular file"
                )
            base_path = Path(cache_value) / Path(*PurePosixPath(base_relative).parts)
            expected_base_hash = raw_overlay["base_sha256"]
            expected_result_hash = raw_overlay["result_sha256"]
            if not isinstance(expected_base_hash, str) or not isinstance(
                expected_result_hash, str
            ):
                raise ConditionError(f"overlay {overlay_id} hashes must be strings")
            observed_base_hash = hashlib.sha256(base_path.read_bytes()).hexdigest()
            observed_result_hash = hashlib.sha256(
                resolved_overlay.read_bytes()
            ).hexdigest()
            if observed_base_hash != expected_base_hash:
                raise ConditionError(
                    f"overlay {overlay_id} base_sha256 mismatch: expected "
                    f"{expected_base_hash}, observed {observed_base_hash}"
                )
            if observed_result_hash != expected_result_hash:
                raise ConditionError(
                    f"overlay {overlay_id} result_sha256 mismatch: expected "
                    f"{expected_result_hash}, observed {observed_result_hash}"
                )
            overlays.append(
                {
                    "overlay_id": overlay_id,
                    "source_path": resolved_overlay,
                    "destination_path": agent_space
                    / Path(*PurePosixPath(destination_relative).parts),
                    "destination": destination_relative,
                    "base_sha256": expected_base_hash,
                    "result_sha256": expected_result_hash,
                }
            )
    elif condition["entry_skills"]:
        raise ConditionError(
            "condition without source_package cannot declare entry_skills"
        )
    elif selected_overlays:
        raise ConditionError("condition without source_package cannot select overlays")

    card = {
        "protocol_id": (
            "skill-condition-card/v3"
            if skill_dependency_audit is not None
            else "skill-condition-card/v2"
            if native_contract is not None
            else "skill-condition-card/v1"
        ),
        "condition_id": condition_id,
        "construct_label": condition["construct_label"],
        "selected_closure_identity": closure_identity,
        "entry_skills": dict(condition["entry_skills"]),
        "allowed_work_roots": work_roots,
        "disabled_capabilities": disabled,
        "degradation_notes": degradations,
    }
    if registry_schema_version == 2:
        card["status"] = condition_status
        for key in ("superseded_by", "status_note"):
            if condition.get(key) is not None:
                card[key] = condition[key]
    if selected_overlays:
        card["selected_overlays"] = selected_overlays
    for key in ("compatibility_policy", "model_normalization", "blank_state"):
        if key in condition:
            card[key] = condition[key]
    if native_contract is not None:
        card["native_contract"] = native_contract
        card["reviewer_policy"] = reviewer_policy
    if skill_dependency_audit is not None:
        assert native_skill_root is not None
        discovered = {
            name: f"{native_skill_root}/{name}/SKILL.md"
            for name in skill_dependency_audit["required_skills"]
        }
        root_name = native_contract["entry_name"]
        card["native_discovery"] = {
            "protocol_id": "native-skill-discovery/v1",
            "root_entry": {"name": root_name, "path": discovered[root_name]},
            "skills": discovered,
            "skill_count": len(discovered),
            "policy": skill_dependency_audit["policy"],
            "compatibility_skill_roots": skill_dependency_audit[
                "compatibility_skill_roots"
            ],
        }
    for source_path, destination_path, _, _ in projections:
        _copy_projection(source_path, destination_path)
    native_projection_files: list[dict[str, str]] = []
    if native_contract is not None:
        for (
            source_path,
            destination_path,
            source_relative,
            destination_relative,
        ) in projections:
            native_projection_files.extend(
                _projection_files(
                    source_path,
                    destination_path,
                    source_relative,
                    destination_relative,
                )
            )
    applied_overlays = []
    for overlay in overlays:
        destination_path = overlay["destination_path"]
        observed_base_hash = hashlib.sha256(destination_path.read_bytes()).hexdigest()
        if observed_base_hash != overlay["base_sha256"]:
            raise ConditionError(
                f"overlay {overlay['overlay_id']} projected base hash mismatch"
            )
        shutil.copy2(overlay["source_path"], destination_path)
        applied_overlays.append(
            {
                "overlay_id": overlay["overlay_id"],
                "base_sha256": overlay["base_sha256"],
                "result_sha256": overlay["result_sha256"],
                "destination": overlay["destination"],
            }
        )
    for directory in blank_directories:
        directory.mkdir(parents=True)
        directory.chmod(0o755)
    card_path = agent_space / "CONDITION.json"
    if card_path.exists():
        raise ConditionError("CONDITION.json already exists")
    card_path.write_text(
        json.dumps(card, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    constraints = {"allowed_modes": allowed_modes}
    if registry_schema_version == 1:
        constraints["claim_optimization_loop_treatment"] = legacy_loop_treatment
    receipt = {
        "protocol_id": f"skill-condition-materialization/v{registry_schema_version}",
        "condition_id": condition_id,
        "dependency_closure_sha256": closure_identity,
        "source_admission": source_admission,
        "condition_card": card,
        "constraints": constraints,
    }
    if registry_schema_version == 2:
        receipt["status"] = condition_status
        for key in ("superseded_by", "status_note"):
            if condition.get(key) is not None:
                receipt[key] = condition[key]
    if native_contract is not None:
        entry_destination = condition["entry_skills"][native_contract["entry_name"]]
        entry_record = next(
            item
            for item in native_projection_files
            if item["destination"] == entry_destination
        )
        receipt["applied_overlays"] = []
        receipt["native_projection_manifest"] = {
            "protocol_id": "native-projection-manifest/v1",
            "source_commit": source_admission["commit"],
            "entry_source": entry_record["source"],
            "entry_destination": entry_destination,
            "entry_sha256": entry_record["sha256"],
            "files": sorted(
                native_projection_files, key=lambda item: item["destination"]
            ),
        }
        if skill_dependency_audit is not None:
            receipt["skill_dependency_audit"] = skill_dependency_audit
    if applied_overlays:
        receipt["applied_overlays"] = applied_overlays
    if selected_manifest_name != "MANIFEST.yaml":
        receipt["source_manifest"] = selected_manifest_name
    return receipt
