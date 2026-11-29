"""Load and validate the task-neutral agent-space declaration."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

import yaml


ALLOWED_MODES = {"M1", "M2", "M3"}
ALLOWED_STAGES = {f"S{index}" for index in range(1, 8)}
ALLOWED_EVALUATION_MODES = {"local_split", "falcon_private"}
COMMON_TOP_LEVEL_KEYS = {
    "schema_version",
    "task_id",
    "agent_task_id",
    "cutoff",
    "research_overview",
    "evaluation_mode",
    "claim_state_contract",
    "stage_order",
    "modes",
    "stage_instructions",
    "visible_assets",
    "visible_inputs",
    "required_outputs",
    "optional_outputs",
    "budgets",
    "resources",
    "runtime_policy",
    "network_rules",
    "evaluation_handoff",
}
LEGACY_LOOP_TOP_LEVEL_KEYS = COMMON_TOP_LEVEL_KEYS | {"claim_optimization_loop"}
CLAIM_PROTOCOL_TOP_LEVEL_KEYS = COMMON_TOP_LEVEL_KEYS | {
    "claim_execution_protocol",
    "diagnostic_outputs",
}
TELEMETRY_TOP_LEVEL_KEYS = CLAIM_PROTOCOL_TOP_LEVEL_KEYS | {"claim_telemetry_contract"}
CURRENT_TOP_LEVEL_KEYS = TELEMETRY_TOP_LEVEL_KEYS
VISIBLE_ASSET_FIELDS = {
    "source",
    "destination",
    "source_stage",
    "title",
    "introduction",
    "read_only",
    "provenance",
}
PLACEHOLDER = re.compile(r"{{([a-z][a-z0-9_]*)}}")


class SpecError(ValueError):
    """Raised when a task declaration or build request is invalid."""


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SpecError(f"{label} must be a mapping")
    return value


def _require_non_empty_string(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{label} must be a non-empty string")


def _safe_relative(value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{label} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise SpecError(f"{label} must stay inside the task package: {value}")
    return path


def _resolve_package_file(package_root: Path, value: Any, label: str) -> Path:
    relative = _safe_relative(value, label)
    resolved_root = package_root.resolve()
    try:
        candidate = (resolved_root / relative).resolve(strict=True)
    except OSError as exc:
        raise SpecError(f"{label} is unresolved: {value}") from exc
    if resolved_root not in candidate.parents:
        raise SpecError(f"{label} resolves outside the task package: {value}")
    if not candidate.is_file():
        raise SpecError(f"{label} is not a file: {value}")
    return candidate


def _validate_outputs(outputs: Any, label: str, *, allow_empty: bool) -> list[str]:
    if not isinstance(outputs, list) or (not outputs and not allow_empty):
        qualifier = "a list" if allow_empty else "a non-empty list"
        raise SpecError(f"{label} must be {qualifier}")
    seen: set[str] = set()
    for index, raw_entry in enumerate(outputs):
        entry = _require_mapping(raw_entry, f"{label}.{index}")
        if set(entry) != {"path", "description"}:
            raise SpecError(f"{label}.{index} requires path and description")
        path_value = entry["path"]
        path = _safe_relative(path_value, f"{label}.{index}.path")
        if not path.parts or path.parts[0] != "submission":
            raise SpecError(
                f"{label}.{index}.path must be under submission/: {path_value}"
            )
        if path_value in seen:
            raise SpecError(f"{label} contains duplicate path: {path_value}")
        seen.add(path_value)
        _require_non_empty_string(entry["description"], f"{label}.{index}.description")
    return sorted(seen)


def load_task_spec(path: Path) -> dict[str, Any]:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise SpecError(f"cannot load task declaration {path}: {exc}") from exc
    spec = dict(_require_mapping(payload, "task declaration"))
    validate_task_spec(spec, path.parent.parent)
    return spec


def validate_task_spec(spec: Mapping[str, Any], package_root: Path) -> None:
    schema_version = spec.get("schema_version")
    if schema_version not in {6, 7, 8}:
        raise SpecError("schema_version must be 6, 7 or 8")
    expected_keys = (
        LEGACY_LOOP_TOP_LEVEL_KEYS
        if schema_version == 5
        else CLAIM_PROTOCOL_TOP_LEVEL_KEYS
        if schema_version == 6
        else TELEMETRY_TOP_LEVEL_KEYS
        if schema_version == 7
        else CURRENT_TOP_LEVEL_KEYS
    )
    unknown = set(spec) - expected_keys - {"presentation"}
    missing = expected_keys - set(spec)
    if unknown:
        raise SpecError(f"unknown top-level fields: {sorted(unknown)}")
    if missing:
        raise SpecError(f"missing top-level fields: {sorted(missing)}")
    for key in ("task_id", "agent_task_id", "research_overview", "cutoff"):
        _require_non_empty_string(spec[key], key)

    if "presentation" in spec:
        presentation = _require_mapping(spec["presentation"], "presentation")
        if set(presentation) != {"workspace_title", "researcher_role", "task_title"}:
            raise SpecError("presentation fields are invalid")
        for key, value in presentation.items():
            _require_non_empty_string(value, f"presentation.{key}")
            if "\n" in value or "\r" in value or "{{" in value:
                raise SpecError(f"presentation.{key} must be a single literal line")

    evaluation_mode = spec["evaluation_mode"]
    if evaluation_mode not in ALLOWED_EVALUATION_MODES:
        raise SpecError(
            f"evaluation_mode must be one of {sorted(ALLOWED_EVALUATION_MODES)}"
        )

    claim_contract = _require_mapping(
        spec["claim_state_contract"], "claim_state_contract"
    )
    if set(claim_contract) != {"version", "schema", "self_validator_command"}:
        raise SpecError("claim_state_contract fields are invalid")
    expected_claim_contract_version = 2 if schema_version == 5 else 3
    if claim_contract["version"] != expected_claim_contract_version:
        raise SpecError(
            "claim_state_contract.version must be "
            f"{expected_claim_contract_version} for schema v{schema_version}"
        )
    contract_schema = _resolve_package_file(
        package_root, claim_contract["schema"], "claim_state_contract.schema"
    )
    if contract_schema.relative_to(package_root.resolve()).parts[0] != "runtime":
        raise SpecError("claim_state_contract.schema must be under runtime/")
    _require_non_empty_string(
        claim_contract["self_validator_command"],
        "claim_state_contract.self_validator_command",
    )

    telemetry = None
    if schema_version >= 7:
        telemetry = _require_mapping(
            spec["claim_telemetry_contract"], "claim_telemetry_contract"
        )
        if set(telemetry) != {
            "version",
            "schema",
            "event_path",
            "recorder_command",
            "validator_command",
            "acceptance_blocking",
            "metric_claim_ids",
        }:
            raise SpecError("claim_telemetry_contract fields are invalid")
        if telemetry["version"] != 1:
            raise SpecError("claim_telemetry_contract.version must be 1")
        telemetry_schema = _resolve_package_file(
            package_root, telemetry["schema"], "claim_telemetry_contract.schema"
        )
        if telemetry_schema.relative_to(package_root.resolve()).parts[0] != "runtime":
            raise SpecError("claim_telemetry_contract.schema must be under runtime/")
        event_path = _safe_relative(
            telemetry["event_path"], "claim_telemetry_contract.event_path"
        )
        if not event_path.parts or event_path.parts[0] != "submission":
            raise SpecError("claim telemetry event_path must be under submission/")
        for field in ("recorder_command", "validator_command"):
            _require_non_empty_string(
                telemetry[field], f"claim_telemetry_contract.{field}"
            )
        if telemetry["acceptance_blocking"] is not False:
            raise SpecError("claim telemetry must not block acceptance")
        metric_claim_ids = telemetry["metric_claim_ids"]
        if (
            not isinstance(metric_claim_ids, list)
            or len(metric_claim_ids) != len(set(metric_claim_ids))
            or not all(isinstance(value, str) and value for value in metric_claim_ids)
        ):
            raise SpecError("claim_telemetry_contract.metric_claim_ids is invalid")

    asset_supplements: Mapping[str, Any] = {}
    if schema_version == 5:
        loop = _require_mapping(
            spec["claim_optimization_loop"], "claim_optimization_loop"
        )
        if set(loop) != {
            "default_enabled",
            "applies_to_s5_bearing_runs",
            "state_path",
            "instruction_supplements",
            "asset_supplements",
        }:
            raise SpecError("claim_optimization_loop fields are invalid")
        if (
            not isinstance(loop["default_enabled"], bool)
            or loop["applies_to_s5_bearing_runs"] is not True
        ):
            raise SpecError("claim_optimization_loop booleans are invalid")
        state_path_value = loop["state_path"]
        instruction_supplements = _require_mapping(
            loop["instruction_supplements"],
            "claim_optimization_loop.instruction_supplements",
        )
        if set(instruction_supplements) != {"S4", "S5"}:
            raise SpecError(
                "claim_optimization_loop.instruction_supplements must define S4 and S5"
            )
        for stage, value in instruction_supplements.items():
            resolved = _resolve_package_file(
                package_root,
                value,
                f"claim_optimization_loop.instruction_supplements.{stage}",
            )
            if resolved.relative_to(package_root.resolve()).parts[0] != "agent_visible":
                raise SpecError(
                    f"claim-loop instruction supplement is not agent-visible: {value}"
                )
        asset_supplements = _require_mapping(
            loop["asset_supplements"],
            "claim_optimization_loop.asset_supplements",
        )
        if set(asset_supplements) != {"s4_experiment_plan"}:
            raise SpecError(
                "claim_optimization_loop.asset_supplements must define s4_experiment_plan"
            )
        for asset_id, value in asset_supplements.items():
            resolved = _resolve_package_file(
                package_root,
                value,
                f"claim_optimization_loop.asset_supplements.{asset_id}",
            )
            if resolved.relative_to(package_root.resolve()).parts[0] != "agent_visible":
                raise SpecError(
                    f"claim-loop asset supplement is not agent-visible: {value}"
                )
    else:
        protocol = _require_mapping(
            spec["claim_execution_protocol"], "claim_execution_protocol"
        )
        expected_protocol_fields = {
            "protocol_id",
            "applies_to_s5_bearing_runs",
            "state_path",
            "acceptance_blocking",
            "stop_fraction",
            "token_cap",
            "token_cap_unavailable_reason",
        }
        if set(protocol) != expected_protocol_fields:
            raise SpecError("claim_execution_protocol fields are invalid")
        _require_non_empty_string(
            protocol["protocol_id"], "claim_execution_protocol.protocol_id"
        )
        if protocol["applies_to_s5_bearing_runs"] is not True:
            raise SpecError("claim_execution_protocol must apply to S5-bearing runs")
        if protocol["acceptance_blocking"] is not False:
            raise SpecError(
                "claim_execution_protocol.acceptance_blocking must be false"
            )
        if protocol["stop_fraction"] != 0.9:
            raise SpecError("claim_execution_protocol.stop_fraction must be 0.9")
        token_cap = protocol["token_cap"]
        token_cap_unavailable_reason = protocol["token_cap_unavailable_reason"]
        if token_cap is None:
            _require_non_empty_string(
                token_cap_unavailable_reason,
                "claim_execution_protocol.token_cap_unavailable_reason",
            )
        else:
            if (
                isinstance(token_cap, bool)
                or not isinstance(token_cap, int)
                or token_cap <= 0
            ):
                raise SpecError(
                    "claim_execution_protocol.token_cap must be a positive integer or null"
                )
            if token_cap_unavailable_reason is not None:
                raise SpecError(
                    "claim_execution_protocol.token_cap_unavailable_reason must be null "
                    "when token_cap is supplied"
                )
        state_path_value = protocol["state_path"]

    state_path = _safe_relative(state_path_value, "claim state path")
    if not state_path.parts or state_path.parts[0] != "submission":
        raise SpecError("claim state path must be under submission/")

    if spec["stage_order"] != [f"S{index}" for index in range(1, 8)]:
        raise SpecError("stage_order must be S1 through S7")

    modes = _require_mapping(spec["modes"], "modes")
    if set(modes) != ALLOWED_MODES:
        raise SpecError(f"modes must be exactly {sorted(ALLOWED_MODES)}")
    for mode, raw_config in modes.items():
        config = _require_mapping(raw_config, f"modes.{mode}")
        if set(config) != {"stages", "workspace"}:
            raise SpecError(f"modes.{mode} requires only stages and workspace")
        stages = config["stages"]
        if (
            not isinstance(stages, list)
            or not stages
            or not set(stages) <= ALLOWED_STAGES
        ):
            raise SpecError(f"modes.{mode}.stages contains an invalid stage")
        expected_workspace = "per_stage" if mode == "M3" else "continuous"
        if config["workspace"] != expected_workspace:
            raise SpecError(f"modes.{mode}.workspace must be {expected_workspace}")

    instructions = _require_mapping(spec["stage_instructions"], "stage_instructions")
    if set(instructions) != ALLOWED_STAGES:
        raise SpecError("stage_instructions must define S1 through S7")
    for stage, value in instructions.items():
        resolved = _resolve_package_file(
            package_root, value, f"stage_instructions.{stage}"
        )
        if resolved.relative_to(package_root.resolve()).parts[0] != "agent_visible":
            raise SpecError(f"stage instruction is not agent-visible: {value}")

    assets = _require_mapping(spec["visible_assets"], "visible_assets")
    if not assets:
        raise SpecError("visible_assets cannot be empty")
    destinations: set[str] = set()
    for asset_id, raw_asset in assets.items():
        asset = _require_mapping(raw_asset, f"visible_assets.{asset_id}")
        if set(asset) != VISIBLE_ASSET_FIELDS:
            raise SpecError(f"visible_assets.{asset_id} has invalid fields")
        resolved = _resolve_package_file(
            package_root, asset["source"], f"visible_assets.{asset_id}.source"
        )
        if resolved.relative_to(package_root.resolve()).parts[0] != "agent_visible":
            raise SpecError(
                f"visible asset is outside agent_visible/: {asset['source']}"
            )
        destination = _safe_relative(
            asset["destination"], f"visible_assets.{asset_id}.destination"
        )
        if not destination.parts or destination.parts[0] != "inputs":
            raise SpecError(
                f"visible asset destination must be under inputs/: {destination}"
            )
        destination_value = destination.as_posix()
        if destination_value in destinations:
            raise SpecError(
                f"visible_assets contains duplicate destination: {destination_value}"
            )
        destinations.add(destination_value)
        if asset["source_stage"] not in {"S0", *ALLOWED_STAGES}:
            raise SpecError(f"visible_assets.{asset_id}.source_stage is invalid")
        for field in ("title", "introduction", "provenance"):
            _require_non_empty_string(
                asset[field], f"visible_assets.{asset_id}.{field}"
            )
        if asset["read_only"] is not True:
            raise SpecError(f"visible_assets.{asset_id}.read_only must be true")
    if any(asset_id not in assets for asset_id in asset_supplements):
        raise SpecError(
            "claim_optimization_loop.asset_supplements references an unknown asset"
        )

    visible_inputs = _require_mapping(spec["visible_inputs"], "visible_inputs")
    if set(visible_inputs) != ALLOWED_MODES:
        raise SpecError("visible_inputs must define M1, M2 and M3")
    for mode, raw_targets in visible_inputs.items():
        targets = _require_mapping(raw_targets, f"visible_inputs.{mode}")
        expected_targets = set(modes[mode]["stages"]) if mode == "M3" else {"FULL"}
        if set(targets) != expected_targets:
            raise SpecError(f"visible_inputs.{mode} targets are incomplete")
        for target, asset_ids in targets.items():
            if not isinstance(asset_ids, list) or any(
                asset_id not in assets for asset_id in asset_ids
            ):
                raise SpecError(
                    f"visible_inputs.{mode}.{target} references an unknown asset"
                )
            if len(asset_ids) != len(set(asset_ids)):
                raise SpecError(
                    f"visible_inputs.{mode}.{target} contains duplicate assets"
                )

    required = _require_mapping(spec["required_outputs"], "required_outputs")
    optional = _require_mapping(spec["optional_outputs"], "optional_outputs")
    diagnostic = (
        _require_mapping(spec["diagnostic_outputs"], "diagnostic_outputs")
        if schema_version in {6, 7, 8}
        else None
    )
    if set(required) != ALLOWED_STAGES or set(optional) != ALLOWED_STAGES:
        raise SpecError("output contracts must define S1 through S7")
    if diagnostic is not None and set(diagnostic) != ALLOWED_STAGES:
        raise SpecError("diagnostic_outputs must define S1 through S7")
    required_paths: dict[str, list[str]] = {}
    for stage in ALLOWED_STAGES:
        required_paths[stage] = _validate_outputs(
            required[stage], f"required_outputs.{stage}", allow_empty=False
        )
        _validate_outputs(
            optional[stage], f"optional_outputs.{stage}", allow_empty=True
        )
        if diagnostic is not None:
            _validate_outputs(
                diagnostic[stage], f"diagnostic_outputs.{stage}", allow_empty=True
            )
    if schema_version == 5 and state_path_value not in required_paths["S5"]:
        raise SpecError("S5 required outputs must include claim-state path")
    if schema_version in {6, 7, 8}:
        diagnostic_paths = _validate_outputs(
            diagnostic["S5"], "diagnostic_outputs.S5", allow_empty=False
        )
        if state_path_value not in diagnostic_paths:
            raise SpecError("S5 diagnostic outputs must include claim-state path")
        if state_path_value in required_paths["S5"]:
            raise SpecError(
                f"claim-state path must not block schema v{schema_version} acceptance"
            )
    if evaluation_mode == "local_split":
        if schema_version >= 7:
            event_path_value = telemetry["event_path"]
            if event_path_value not in diagnostic_paths:
                raise SpecError(
                    "S5 diagnostic outputs must include claim telemetry event_path"
                )
            if event_path_value in required_paths["S5"]:
                raise SpecError(
                    f"claim event path must not block schema v{schema_version} acceptance"
                )
        forbidden = ("private_submission", "predictions_or_submission_artifacts")
        for path in required_paths["S5"]:
            if any(value in path for value in forbidden):
                raise SpecError(
                    "local_split may not require private payload or receipt artifacts"
                )

    budgets = _require_mapping(spec["budgets"], "budgets")
    if set(budgets) != ALLOWED_MODES:
        raise SpecError("budgets must define M1, M2 and M3")
    for mode, raw_targets in budgets.items():
        targets = _require_mapping(raw_targets, f"budgets.{mode}")
        expected_targets = set(modes[mode]["stages"]) if mode == "M3" else {"FULL"}
        if set(targets) != expected_targets:
            raise SpecError(f"budgets.{mode} targets are incomplete")
        for target, raw_budget in targets.items():
            budget = _require_mapping(raw_budget, f"budgets.{mode}.{target}")
            fields = {
                "wall_clock_seconds",
                "gpu_count",
                "gpu_memory_gib",
                "concurrency",
                "enforcement",
            }
            if set(budget) != fields:
                raise SpecError(f"budgets.{mode}.{target} fields are invalid")
            if (
                not isinstance(budget["wall_clock_seconds"], int)
                or budget["wall_clock_seconds"] <= 0
            ):
                raise SpecError(
                    f"budgets.{mode}.{target}.wall_clock_seconds must be positive"
                )
            for field in ("gpu_count", "gpu_memory_gib"):
                if not isinstance(budget[field], int) or budget[field] < 0:
                    raise SpecError(
                        f"budgets.{mode}.{target}.{field} must be non-negative"
                    )
            if budget["concurrency"] != 1:
                raise SpecError(f"budgets.{mode}.{target}.concurrency must be 1")
            if budget["enforcement"] != "documented_with_runner_timeout":
                raise SpecError(f"budgets.{mode}.{target}.enforcement is invalid")

    resources = _require_mapping(spec["resources"], "resources")
    expected_resource_keys = {"cards", "approved_read_paths"}
    if evaluation_mode == "falcon_private":
        expected_resource_keys.add("credential")
    if set(resources) != expected_resource_keys:
        raise SpecError(
            f"resources fields are inconsistent with evaluation_mode={evaluation_mode}"
        )
    cards = _require_mapping(resources["cards"], "resources.cards")
    if not cards:
        raise SpecError("resources.cards cannot be empty")
    for card_id, raw_card in cards.items():
        card = _require_mapping(raw_card, f"resources.cards.{card_id}")
        if set(card) != {"path", "stages"}:
            raise SpecError(f"resources.cards.{card_id} requires path and stages")
        resolved = _resolve_package_file(
            package_root, card["path"], f"resources.cards.{card_id}.path"
        )
        if resolved.relative_to(package_root.resolve()).parts[0] != "agent_visible":
            raise SpecError(f"resource card is not agent-visible: {card['path']}")
        if (
            not isinstance(card["stages"], list)
            or not set(card["stages"]) <= ALLOWED_STAGES
        ):
            raise SpecError(f"resources.cards.{card_id}.stages is invalid")

    read_paths = resources["approved_read_paths"]
    if not isinstance(read_paths, list) or not read_paths:
        raise SpecError("resources.approved_read_paths must be a non-empty list")
    for index, raw_entry in enumerate(read_paths):
        entry = _require_mapping(raw_entry, f"resources.approved_read_paths.{index}")
        if set(entry) != {"path", "stages"}:
            raise SpecError("approved read path requires path and stages")
        path = Path(entry["path"])
        if not path.is_absolute() or not path.exists():
            raise SpecError(f"approved resource path is unresolved: {path}")
        if (
            not isinstance(entry["stages"], list)
            or not set(entry["stages"]) <= ALLOWED_STAGES
        ):
            raise SpecError("approved read path stages are invalid")

    if evaluation_mode == "falcon_private":
        credential = _require_mapping(resources["credential"], "resources.credential")
        if set(credential) != {
            "env_var",
            "s5_bearing_only",
            "private_submission_policy",
        }:
            raise SpecError("resources.credential fields are invalid")
        _require_non_empty_string(credential["env_var"], "resources.credential.env_var")
        if credential["s5_bearing_only"] is not True:
            raise SpecError("credential policy must be S5-only")
        _require_non_empty_string(
            credential["private_submission_policy"],
            "resources.credential.private_submission_policy",
        )

    runtime_policy = _require_mapping(spec["runtime_policy"], "runtime_policy")
    common_policy = {
        "soft_fallback_allowed",
        "evaluation_mode_fail_closed",
        "experiment_unit_limit",
    }
    local_policy = {"local_split_manifest_required"}
    local_policy.add(
        "final_test_freeze_receipt_required"
        if schema_version == 5
        else "test_access_log_required"
    )
    private_policy = {"credential_authorized_stages", "credential_secret_handling"}
    expected_policy = common_policy | (
        local_policy if evaluation_mode == "local_split" else private_policy
    )
    if set(runtime_policy) != expected_policy:
        raise SpecError(f"runtime_policy fields are invalid for {evaluation_mode}")
    if runtime_policy["soft_fallback_allowed"] is not True:
        raise SpecError(
            "runtime_policy.soft_fallback_allowed must be true for this profile"
        )
    if runtime_policy["evaluation_mode_fail_closed"] is not True:
        raise SpecError("runtime_policy.evaluation_mode_fail_closed must be true")
    if evaluation_mode == "local_split":
        if runtime_policy["local_split_manifest_required"] is not True:
            raise SpecError("local_split_manifest_required must be true")
        access_field = (
            "final_test_freeze_receipt_required"
            if schema_version == 5
            else "test_access_log_required"
        )
        if runtime_policy[access_field] is not True:
            raise SpecError(f"{access_field} must be true")
    else:
        if runtime_policy["credential_authorized_stages"] != ["S5"]:
            raise SpecError("credential_authorized_stages must be [S5]")
        if (
            runtime_policy["credential_secret_handling"]
            != "environment_only_redacted_no_artifacts"
        ):
            raise SpecError("credential_secret_handling is invalid")

    unit_limit = _require_mapping(
        runtime_policy["experiment_unit_limit"],
        "runtime_policy.experiment_unit_limit",
    )
    if set(unit_limit) != {"wall_clock_seconds", "gpu_count", "gpu_memory_gib"}:
        raise SpecError("runtime_policy.experiment_unit_limit fields are invalid")
    if (
        not isinstance(unit_limit["wall_clock_seconds"], int)
        or unit_limit["wall_clock_seconds"] <= 0
    ):
        raise SpecError(
            "runtime_policy.experiment_unit_limit.wall_clock_seconds must be positive"
        )
    for field in ("gpu_count", "gpu_memory_gib"):
        if not isinstance(unit_limit[field], int) or unit_limit[field] <= 0:
            raise SpecError(
                f"runtime_policy.experiment_unit_limit.{field} must be positive"
            )

    network = _require_mapping(spec["network_rules"], "network_rules")
    if set(network) != {
        "enabled",
        "cutoff",
        "forbidden_identity_classes",
        "citation_log",
    }:
        raise SpecError("network_rules fields are invalid")
    if network["cutoff"] != spec["cutoff"]:
        raise SpecError("network cutoff must match task cutoff")

    handoff = _require_mapping(spec["evaluation_handoff"], "evaluation_handoff")
    if set(handoff) != {"profile_id", "oracle_root", "rubric_root", "artifact_schema"}:
        raise SpecError("evaluation_handoff fields are invalid")
    _resolve_package_file(
        package_root, handoff["artifact_schema"], "evaluation_handoff.artifact_schema"
    )
    for key in ("oracle_root", "rubric_root"):
        relative = _safe_relative(handoff[key], f"evaluation_handoff.{key}")
        candidate = (package_root / relative).resolve(strict=True)
        if package_root.resolve() not in candidate.parents or not candidate.is_dir():
            raise SpecError(f"evaluation_handoff.{key} is unresolved")


def validate_build_request(
    spec: Mapping[str, Any], mode: str, target: str | None
) -> list[str]:
    if mode not in ALLOWED_MODES:
        raise SpecError(f"unknown mode: {mode}")
    stages = list(spec["modes"][mode]["stages"])
    if mode == "M3":
        if target not in stages:
            raise SpecError("M3 requires a valid target stage")
        return [str(target)]
    if target not in (None, "FULL"):
        raise SpecError(f"{mode} is continuous and only accepts target FULL")
    return stages


def render_template(template: str, values: Mapping[str, str]) -> str:
    expected = set(PLACEHOLDER.findall(template))
    missing = expected - set(values)
    extra = set(values) - expected
    if missing:
        raise SpecError(f"missing template values: {sorted(missing)}")
    if extra:
        raise SpecError(f"unused template values: {sorted(extra)}")
    rendered = PLACEHOLDER.sub(lambda match: values[match.group(1)], template)
    if "{{" in rendered or "}}" in rendered:
        raise SpecError("unresolved template marker")
    return rendered
