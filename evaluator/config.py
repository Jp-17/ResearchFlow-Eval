from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import ContractError


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"无法读取 JSON contract: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError(f"JSON contract 顶层必须是 object: {path}")
    return value


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - deployment guard
        raise ContractError("读取 scoring_profile.yaml 需要 PyYAML") from exc
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ContractError(f"无法读取 YAML contract: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError(f"YAML contract 顶层必须是 mapping: {path}")
    return value
