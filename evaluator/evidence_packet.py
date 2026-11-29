"""Validate self-contained evidence packets with extraction provenance."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from evaluator.hashing import sha256_json


EXTRACTED_EVIDENCE_PACKET_PROTOCOL = "evidence-packet/v2"
EXTRACTION_PROTOCOL = "native-evidence-extraction/v3"
GROUNDING_MODES = {"structured_atom", "verbatim_quote"}


def _exact_keys(value: Mapping[str, Any], expected: set[str], label: str) -> None:
    from evaluator.native_bridge import NativeBridgeError

    if set(value) != expected:
        raise NativeBridgeError(
            f"{label} keys mismatch: missing={sorted(expected - set(value))}, "
            f"extra={sorted(set(value) - expected)}"
        )


def _visible_raw_inputs(value: Any) -> list[dict[str, str]]:
    from evaluator.native_bridge import NativeBridgeError

    if not isinstance(value, list) or not value:
        raise NativeBridgeError("extraction.visible_raw_inputs must be non-empty")
    normalized: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(value):
        label = f"extraction.visible_raw_inputs.{index}"
        if not isinstance(item, Mapping):
            raise NativeBridgeError(f"{label} must be an object")
        _exact_keys(item, {"path", "sha256"}, label)
        path = item["path"]
        digest = item["sha256"]
        if (
            not isinstance(path, str)
            or not path
            or Path(path).is_absolute()
            or ".." in Path(path).parts
        ):
            raise NativeBridgeError(f"{label}.path must be a safe relative path")
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise NativeBridgeError(f"{label}.sha256 must be a sha256 digest")
        identity = (Path(path).as_posix(), digest)
        if identity in seen:
            raise NativeBridgeError("visible raw input is duplicated")
        seen.add(identity)
        normalized.append({"path": identity[0], "sha256": digest})
    if normalized != sorted(
        normalized, key=lambda item: (item["path"], item["sha256"])
    ):
        raise NativeBridgeError("visible raw inputs must be sorted")
    return normalized


def validate_extracted_evidence_packet(
    packet: Mapping[str, Any],
    obligations: Sequence[Mapping[str, Any]],
    bundle_root: Path,
) -> dict[str, Any]:
    from evaluator.native_bridge import (
        PACKET_STATUSES,
        NativeBridgeError,
        validate_raw_locator,
    )

    if not isinstance(packet, Mapping):
        raise NativeBridgeError("packet must be an object")
    _exact_keys(
        packet, {"protocol_id", "run_id", "stage", "extraction", "entries"}, "packet"
    )
    if packet["protocol_id"] != EXTRACTED_EVIDENCE_PACKET_PROTOCOL:
        raise NativeBridgeError("unsupported evidence packet protocol")
    if not isinstance(packet["run_id"], str) or not packet["run_id"]:
        raise NativeBridgeError("packet.run_id must be non-empty")
    if not isinstance(packet["stage"], str) or not packet["stage"]:
        raise NativeBridgeError("packet.stage must be non-empty")
    extraction = packet["extraction"]
    if not isinstance(extraction, Mapping):
        raise NativeBridgeError("extraction must be an object")
    _exact_keys(
        extraction,
        {
            "protocol_id",
            "model",
            "prompt_sha256",
            "schema_sha256",
            "call_ref",
            "request_sha256",
            "visible_raw_inputs",
            "visible_raw_inputs_sha256",
        },
        "extraction",
    )
    if extraction["protocol_id"] != EXTRACTION_PROTOCOL:
        raise NativeBridgeError("unsupported extraction protocol")
    for field in ("model", "call_ref"):
        if not isinstance(extraction[field], str) or not extraction[field]:
            raise NativeBridgeError(f"extraction.{field} must be non-empty")
    for field in (
        "prompt_sha256",
        "schema_sha256",
        "request_sha256",
        "visible_raw_inputs_sha256",
    ):
        digest = extraction[field]
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise NativeBridgeError(f"extraction.{field} must be a sha256 digest")
    visible = _visible_raw_inputs(extraction["visible_raw_inputs"])
    if sha256_json(visible) != extraction["visible_raw_inputs_sha256"]:
        raise NativeBridgeError("visible raw input set hash mismatch")
    allowed = {(item["path"], item["sha256"]) for item in visible}

    if not isinstance(packet["entries"], list):
        raise NativeBridgeError("packet.entries must be an array")
    expected = {
        item["obligation_id"]: dict(item)
        for item in obligations
        if item["stage"] == packet["stage"]
    }
    normalized_entries: list[dict[str, Any]] = []
    seen_obligations: set[str] = set()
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
        if obligation_id in seen_obligations:
            raise NativeBridgeError(f"{label} duplicates obligation_id")
        seen_obligations.add(obligation_id)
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
        locator_ids: set[str] = set()
        normalized_locators: list[dict[str, Any]] = []
        for locator_index, locator in enumerate(locators):
            locator_label = f"{label}.raw_locators.{locator_index}"
            if not isinstance(locator, Mapping) or "locator_id" not in locator:
                raise NativeBridgeError(f"{locator_label} lacks locator_id")
            locator_id = locator["locator_id"]
            if (
                not isinstance(locator_id, str)
                or re.fullmatch(r"L[1-9][0-9]*", locator_id) is None
                or locator_id in locator_ids
            ):
                raise NativeBridgeError(
                    f"{locator_label}.locator_id is invalid or duplicated"
                )
            locator_ids.add(locator_id)
            raw_locator = dict(locator)
            raw_locator.pop("locator_id")
            normalized = validate_raw_locator(raw_locator, bundle_root, locator_label)
            if (normalized["path"], normalized["sha256"]) not in allowed:
                raise NativeBridgeError(f"{locator_label} is not a visible raw input")
            normalized_locators.append({"locator_id": locator_id, **normalized})
        facts = entry["facts"]
        if not isinstance(facts, list):
            raise NativeBridgeError(f"{label}.facts must be an array")
        if status in {"missing", "unreadable_system_artifact"} and facts:
            raise NativeBridgeError(f"{label} status {status} forbids facts")
        normalized_facts: list[dict[str, str]] = []
        seen_facts: set[tuple[str, str]] = set()
        for fact_index, fact in enumerate(facts):
            fact_label = f"{label}.facts.{fact_index}"
            if not isinstance(fact, Mapping):
                raise NativeBridgeError(f"{fact_label} must be an object")
            _exact_keys(
                fact, {"kind", "value", "locator_id", "grounding_mode"}, fact_label
            )
            if any(
                not isinstance(fact[field], str) or not fact[field]
                for field in ("kind", "value", "locator_id", "grounding_mode")
            ):
                raise NativeBridgeError(f"{fact_label} fields must be non-empty")
            if fact["locator_id"] not in locator_ids:
                raise NativeBridgeError(f"{fact_label} has a dangling locator_id")
            if fact["grounding_mode"] not in GROUNDING_MODES:
                raise NativeBridgeError(f"{fact_label}.grounding_mode is unsupported")
            identity = (fact["kind"], fact["value"])
            if identity in seen_facts:
                raise NativeBridgeError(f"{fact_label} is duplicated")
            seen_facts.add(identity)
            normalized_facts.append(dict(fact))
        normalized_entries.append(
            {
                **dict(entry),
                "raw_locators": normalized_locators,
                "facts": normalized_facts,
            }
        )
    if seen_obligations != set(expected):
        raise NativeBridgeError(
            "packet obligation coverage mismatch: "
            f"missing={sorted(set(expected) - seen_obligations)}"
        )
    return {
        **dict(packet),
        "extraction": dict(extraction),
        "entries": normalized_entries,
    }
