"""WP6 evidence-packet validation and deterministic submission materialization."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Mapping, Sequence

from evaluator.hashing import sha256_file, sha256_json
from runtime.build_support import atomic_publish_directory, build_condition_fingerprint


EVIDENCE_PACKET_PROTOCOL = "evidence-packet/v1"
EXTRACTED_EVIDENCE_PACKET_PROTOCOL = "evidence-packet/v2"
MATERIALIZATION_PROTOCOL = "native-evidence-materialization/v1"
SUBMISSION_VIEW_PROTOCOL = "evaluation-submission-view/v1"
PACKET_STATUSES = {
    "present",
    "missing",
    "ambiguous",
    "unreadable_system_artifact",
}
LOCATOR_REQUIRED_FIELDS = {
    "whole_artifact": set(),
    "text_span": {"start_line", "end_line"},
    "json_pointer": {"pointer"},
    "table_range": {"rows", "columns"},
    "pdf_region": {"page", "region"},
    "image_region": {"region"},
    "git_commit_diff": {"base_commit", "head_commit"},
}


class NativeBridgeError(RuntimeError):
    """Raised when native evidence cannot be validated or materialized safely."""


def _exact_keys(value: Mapping[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise NativeBridgeError(
            f"{label} keys mismatch: missing={sorted(expected - set(value))}, "
            f"extra={sorted(set(value) - expected)}"
        )


def _relative_path(value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise NativeBridgeError(f"{label} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise NativeBridgeError(f"{label} escapes its root: {value}")
    return path


def _bundle_file(bundle_root: Path, value: Any, label: str) -> tuple[Path, Path]:
    relative = _relative_path(value, label)
    current = bundle_root.resolve(strict=True)
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise NativeBridgeError(
                f"{label} traverses a symlink: {relative.as_posix()}"
            )
    try:
        resolved = current.resolve(strict=True)
    except OSError as exc:
        raise NativeBridgeError(f"{label} is missing: {relative.as_posix()}") from exc
    root = bundle_root.resolve(strict=True)
    if root not in resolved.parents or not resolved.is_file():
        raise NativeBridgeError(f"{label} is not a regular bundle file")
    return relative, resolved


def _validate_extraction(value: Any) -> None:
    if not isinstance(value, Mapping):
        raise NativeBridgeError("extraction must be an object")
    _exact_keys(
        value,
        {"protocol_id", "model", "prompt_sha256", "schema_sha256", "call_ref"},
        "extraction",
    )
    for field in ("protocol_id", "model", "call_ref"):
        if not isinstance(value[field], str) or not value[field]:
            raise NativeBridgeError(f"extraction.{field} must be non-empty")
    for field in ("prompt_sha256", "schema_sha256"):
        digest = value[field]
        if not isinstance(digest, str) or len(digest) != 64:
            raise NativeBridgeError(f"extraction.{field} must be a sha256 digest")


def validate_raw_locator(locator: Any, bundle_root: Path, label: str) -> dict[str, Any]:
    if not isinstance(locator, Mapping):
        raise NativeBridgeError(f"{label} must be an object")
    locator_type = locator.get("type")
    if locator_type not in LOCATOR_REQUIRED_FIELDS:
        raise NativeBridgeError(f"{label}.type is unsupported: {locator_type}")
    required = {"type", "path", "sha256"} | LOCATOR_REQUIRED_FIELDS[locator_type]
    if set(locator) != required:
        raise NativeBridgeError(
            f"{label} fields mismatch: missing={sorted(required - set(locator))}, "
            f"extra={sorted(set(locator) - required)}"
        )
    relative, resolved = _bundle_file(bundle_root, locator["path"], f"{label}.path")
    expected_hash = locator["sha256"]
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise NativeBridgeError(f"{label}.sha256 must be a sha256 digest")
    if sha256_file(resolved) != expected_hash:
        raise NativeBridgeError(f"{label} raw artifact hash mismatch")
    if locator_type == "text_span":
        start, end = locator["start_line"], locator["end_line"]
        if (
            not isinstance(start, int)
            or not isinstance(end, int)
            or start < 1
            or end < start
        ):
            raise NativeBridgeError(f"{label} has invalid text span")
    if locator_type == "json_pointer":
        pointer = locator["pointer"]
        if not isinstance(pointer, str) or (pointer and not pointer.startswith("/")):
            raise NativeBridgeError(f"{label} has invalid JSON pointer")
    if locator_type == "table_range":
        for field in ("rows", "columns"):
            span = locator[field]
            if (
                not isinstance(span, list)
                or len(span) != 2
                or any(
                    not isinstance(value, int) or isinstance(value, bool)
                    for value in span
                )
                or span[0] < 0
                or span[1] < span[0]
            ):
                raise NativeBridgeError(f"{label} has invalid table range")
    if locator_type in {"pdf_region", "image_region"}:
        region = locator["region"]
        if (
            not isinstance(region, list)
            or len(region) != 4
            or not all(
                isinstance(coordinate, (int, float))
                and not isinstance(coordinate, bool)
                for coordinate in region
            )
            or region[2] <= region[0]
            or region[3] <= region[1]
        ):
            raise NativeBridgeError(f"{label}.region must contain an ordered rectangle")
    if locator_type == "pdf_region" and (
        not isinstance(locator["page"], int)
        or isinstance(locator["page"], bool)
        or locator["page"] < 1
    ):
        raise NativeBridgeError(f"{label}.page must be a positive integer")
    if locator_type == "git_commit_diff":
        for field in ("base_commit", "head_commit"):
            commit = locator[field]
            if (
                not isinstance(commit, str)
                or len(commit) not in {40, 64}
                or any(character not in "0123456789abcdef" for character in commit)
            ):
                raise NativeBridgeError(f"{label} has invalid Git commit")
        if locator["base_commit"] == locator["head_commit"]:
            raise NativeBridgeError(f"{label} Git commit range is empty")
    normalized = dict(locator)
    normalized["path"] = relative.as_posix()
    return normalized


def validate_evidence_packet(
    packet: Mapping[str, Any],
    obligations: Sequence[Mapping[str, Any]],
    bundle_root: Path,
) -> dict[str, Any]:
    """Validate one stage packet against the effective obligation contract."""

    if (
        isinstance(packet, Mapping)
        and packet.get("protocol_id") == EXTRACTED_EVIDENCE_PACKET_PROTOCOL
    ):
        from evaluator.evidence_packet import validate_extracted_evidence_packet

        return validate_extracted_evidence_packet(packet, obligations, bundle_root)

    if not isinstance(packet, Mapping):
        raise NativeBridgeError("packet must be an object")
    _exact_keys(
        packet, {"protocol_id", "run_id", "stage", "extraction", "entries"}, "packet"
    )
    if packet["protocol_id"] != EVIDENCE_PACKET_PROTOCOL:
        raise NativeBridgeError("unsupported evidence packet protocol")
    if not isinstance(packet["run_id"], str) or not packet["run_id"]:
        raise NativeBridgeError("packet.run_id must be non-empty")
    if not isinstance(packet["stage"], str) or not packet["stage"]:
        raise NativeBridgeError("packet.stage must be non-empty")
    _validate_extraction(packet["extraction"])
    if not isinstance(packet["entries"], list):
        raise NativeBridgeError("packet.entries must be an array")

    obligation_index = {item["obligation_id"]: dict(item) for item in obligations}
    expected = {
        obligation_id: item
        for obligation_id, item in obligation_index.items()
        if item["stage"] == packet["stage"]
    }
    normalized_entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    entry_keys = {
        "obligation_id",
        "stage",
        "canonical_path",
        "output_kind",
        "description",
        "status",
        "raw_locators",
        "facts",
    }
    for index, entry in enumerate(packet["entries"]):
        label = f"entries.{index}"
        if not isinstance(entry, Mapping):
            raise NativeBridgeError(f"{label} must be an object")
        _exact_keys(entry, entry_keys, label)
        obligation_id = entry["obligation_id"]
        if obligation_id not in expected:
            raise NativeBridgeError(f"{label} has unknown obligation_id")
        if obligation_id in seen:
            raise NativeBridgeError(f"{label} duplicates obligation_id")
        seen.add(obligation_id)
        for field in (
            "obligation_id",
            "stage",
            "canonical_path",
            "output_kind",
            "description",
        ):
            if entry[field] != expected[obligation_id][field]:
                raise NativeBridgeError(
                    f"{label}.{field} differs from obligation index"
                )
        status = entry["status"]
        if status not in PACKET_STATUSES:
            raise NativeBridgeError(f"{label}.status is unsupported")
        locators = entry["raw_locators"]
        if not isinstance(locators, list):
            raise NativeBridgeError(f"{label}.raw_locators must be an array")
        if status == "missing" and locators:
            raise NativeBridgeError(f"{label} missing status forbids locators")
        if status != "missing" and not locators:
            raise NativeBridgeError(f"{label} status {status} requires a raw locator")
        normalized_locators = [
            validate_raw_locator(
                locator, bundle_root, f"{label}.raw_locators.{locator_index}"
            )
            for locator_index, locator in enumerate(locators)
        ]
        facts = entry["facts"]
        if not isinstance(facts, list) or not all(
            isinstance(fact, Mapping) for fact in facts
        ):
            raise NativeBridgeError(f"{label}.facts must be an array of objects")
        for fact_index, fact in enumerate(facts):
            if set(fact) != {"kind", "value"} or any(
                not isinstance(fact[field], str) or not fact[field]
                for field in ("kind", "value")
            ):
                raise NativeBridgeError(
                    f"{label}.facts.{fact_index} must contain non-empty kind/value"
                )
        normalized_entries.append({**dict(entry), "raw_locators": normalized_locators})

    if seen != set(expected):
        raise NativeBridgeError(
            f"packet obligation coverage mismatch: missing={sorted(set(expected) - seen)}"
        )
    return {**dict(packet), "entries": normalized_entries}


def _load_packet(path: Path) -> dict[str, Any]:
    try:
        if path.is_symlink() or not path.is_file():
            raise NativeBridgeError(f"packet is not a regular non-symlink file: {path}")
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise NativeBridgeError(f"cannot load packet {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise NativeBridgeError(f"packet must contain an object: {path}")
    return value


def read_locator_text(locator: Mapping[str, Any], bundle_root: Path) -> str | None:
    """Read a validated raw slice without executing native artifacts."""
    if "locator_id" in locator:
        locator = {key: value for key, value in locator.items() if key != "locator_id"}
    locator = validate_raw_locator(locator, bundle_root, "raw locator")
    _, source = _bundle_file(bundle_root, locator["path"], "raw locator")
    try:
        text = source.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
    kind = locator["type"]
    if kind == "text_span":
        lines = text.splitlines()
        if locator["end_line"] > len(lines):
            raise NativeBridgeError("text span exceeds raw artifact")
        return "\n".join(lines[locator["start_line"] - 1 : locator["end_line"]])
    if kind == "json_pointer":
        try:
            value = json.loads(text)
            if locator["pointer"]:
                for key in locator["pointer"].split("/")[1:]:
                    key = key.replace("~1", "/").replace("~0", "~")
                    value = value[int(key)] if isinstance(value, list) else value[key]
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise NativeBridgeError("JSON pointer does not resolve") from exc
    if kind == "table_range":
        import csv
        import io

        rows = list(csv.reader(io.StringIO(text)))
        lo, hi = locator["rows"]
        left, right = locator["columns"]
        if hi >= len(rows) or any(right >= len(row) for row in rows[lo : hi + 1]):
            raise NativeBridgeError("table range exceeds raw artifact")
        output = io.StringIO()
        csv.writer(output).writerows(row[left : right + 1] for row in rows[lo : hi + 1])
        return output.getvalue()
    if kind in {"pdf_region", "image_region"}:
        return None
    return text


def _render_dossier(entry: Mapping[str, Any], bundle_root: Path) -> str:
    sections = [
        "# 证据汇编\n",
        "本文件由 evaluator 确定性物化；原生证据及其定位器是依据。\n",
    ]
    for locator in sorted(
        entry["raw_locators"], key=lambda item: json.dumps(item, sort_keys=True)
    ):
        encoded = json.dumps(locator, ensure_ascii=False, sort_keys=True)
        excerpt = read_locator_text(locator, bundle_root)
        payload = (
            encoded
            + "\n"
            + (
                excerpt
                if excerpt is not None
                else "二进制或区域工件：按原始定位器复查。"
            )
        )
        fence = "`" * max(
            4,
            max(
                (len(part) for part in __import__("re").findall(r"`+", payload)),
                default=0,
            )
            + 1,
        )
        sections.append(f"{fence}text\n{payload}\n{fence}\n")
    if entry["facts"]:
        sections.append("## Packet 中的短事实\n")
        for fact in entry["facts"]:
            sections.append(json.dumps(fact, ensure_ascii=False, sort_keys=True) + "\n")
    return "\n".join(sections)


def materialize_evaluation_submission(
    packet_paths: Sequence[Path],
    obligations: Sequence[Mapping[str, Any]],
    bundle_root: Path,
    destination: Path,
    *,
    protocol_version: int = 1,
) -> dict[str, Any]:
    """Build an immutable evaluator-side view without inventing missing outputs."""

    if protocol_version not in {1, 2, 3}:
        raise NativeBridgeError("unsupported materialization version")
    materialization_protocol = (
        MATERIALIZATION_PROTOCOL
        if protocol_version == 1
        else "native-submission-materialization/v2"
        if protocol_version == 2
        else "native-evidence-materialization/v2"
    )
    view_protocol = (
        SUBMISSION_VIEW_PROTOCOL
        if protocol_version == 1
        else "evaluation-submission-view/v2"
    )
    bundle_root = bundle_root.resolve(strict=True)
    validated: list[tuple[Path, dict[str, Any]]] = []
    all_entries: dict[str, dict[str, Any]] = {}
    run_ids: set[str] = set()
    for packet_path in packet_paths:
        packet = validate_evidence_packet(
            _load_packet(packet_path), obligations, bundle_root
        )
        packet_path = packet_path.resolve(strict=True)
        run_ids.add(packet["run_id"])
        for entry in packet["entries"]:
            if entry["obligation_id"] in all_entries:
                raise NativeBridgeError("obligation occurs in more than one packet")
            all_entries[entry["obligation_id"]] = entry
        validated.append((packet_path, packet))
    expected_ids = {item["obligation_id"] for item in obligations}
    if set(all_entries) != expected_ids:
        raise NativeBridgeError(
            "packets do not cover the full effective obligation index"
        )
    if len(run_ids) != 1:
        raise NativeBridgeError("all packets must belong to one run")

    packet_records = [
        {"sha256": sha256_file(path), "stage": packet["stage"]}
        for path, packet in validated
    ]
    actions: list[dict[str, Any]] = []

    def materialize(staging: Path) -> None:
        submission = staging / "submission"
        metadata = submission / ".nrb_evaluation_view" / "provenance"
        metadata.mkdir(parents=True)
        (submission / "README_EVALUATION_VIEW.md").write_text(
            "# Evaluation submission view\n\n"
            "This directory was deterministically materialized from frozen native evidence. "
            "It is an evaluator record, not a system-authored NRB submission.\n",
            encoding="utf-8",
        )
        for obligation in obligations:
            entry = all_entries[obligation["obligation_id"]]
            target_relative = _relative_path(
                obligation["canonical_path"], "canonical_path"
            )
            if not target_relative.parts or target_relative.parts[0] != "submission":
                raise NativeBridgeError("canonical_path must be under submission/")
            target = staging / target_relative
            action = "absent"
            target_hash: str | None = None
            if entry["status"] == "present":
                locators = entry["raw_locators"]
                output_kind = obligation["output_kind"]
                if output_kind == "file":
                    is_single = (
                        len(locators) == 1 and locators[0]["type"] == "whole_artifact"
                    )
                    format_matches = (
                        is_single
                        and Path(locators[0]["path"]).suffix.lower()
                        == target.suffix.lower()
                    )
                    if protocol_version == 1 or format_matches:
                        if not is_single:
                            raise NativeBridgeError(
                                "present file materialization requires one whole_artifact locator"
                            )
                        _, source = _bundle_file(
                            bundle_root, locators[0]["path"], "raw locator"
                        )
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, target)
                        action = "byte_copy"
                    else:
                        if target.suffix.lower() != ".md":
                            raise NativeBridgeError(
                                "multi-evidence dossier requires Markdown target"
                            )
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(
                            _render_dossier(entry, bundle_root), encoding="utf-8"
                        )
                        action = "evidence_dossier"
                    target_hash = sha256_file(target)
                elif output_kind == "directory":
                    target.mkdir(parents=True)
                    index_lines = ["# Native evidence directory\n"]
                    copied: set[str] = set()
                    for locator in locators:
                        if locator["type"] != "whole_artifact":
                            raise NativeBridgeError(
                                "present directory materialization requires whole_artifact locators"
                            )
                        relative, source = _bundle_file(
                            bundle_root, locator["path"], "raw locator"
                        )
                        key = relative.as_posix()
                        if key in copied:
                            raise NativeBridgeError(
                                "directory locator path is duplicated"
                            )
                        copied.add(key)
                        mapped = target / relative
                        mapped.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, mapped)
                        index_lines.append(
                            "- `{}` (`{}`)\n".format(key, locator["sha256"])
                        )
                    (target / "INDEX.md").write_text(
                        "\n".join(index_lines), encoding="utf-8"
                    )
                    action = "directory_copy_with_index"
                    target_hash = build_condition_fingerprint(
                        target, {"output_kind": "directory"}
                    )["sha256"]
                else:
                    raise NativeBridgeError("obligation output_kind is unsupported")
            record = {
                "obligation_id": obligation["obligation_id"],
                "canonical_path": target_relative.as_posix(),
                "status": entry["status"],
                "action": action,
                "raw_locators": entry["raw_locators"],
                "target_sha256": target_hash,
            }
            actions.append(record)
            (metadata / f"{obligation['obligation_id']}.json").write_text(
                json.dumps(
                    record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                )
                + "\n",
                encoding="utf-8",
            )
        bridge = staging / "bridge"
        bridge.mkdir()
        manifest = {
            "protocol_id": materialization_protocol,
            "view_protocol_id": view_protocol,
            "run_id": next(iter(run_ids)),
            "packet_records": sorted(packet_records, key=lambda item: item["stage"]),
            "output_contract_sha256": sha256_json(list(obligations)),
            "actions": actions,
        }
        (bridge / "materialization.json").write_text(
            json.dumps(
                manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            + "\n",
            encoding="utf-8",
        )

    atomic_publish_directory(destination, materialize)
    fingerprint = build_condition_fingerprint(
        destination,
        {"view_protocol_id": view_protocol},
    )
    return {
        "protocol_id": materialization_protocol,
        "view_protocol_id": view_protocol,
        "run_id": next(iter(run_ids)),
        "packet_records": sorted(packet_records, key=lambda item: item["stage"]),
        "output_contract_sha256": sha256_json(list(obligations)),
        "actions": actions,
        "view_tree_sha256": fingerprint["sha256"],
    }
