"""Validate and expose the native skill discovery contract for one condition."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping


class NativeSkillDiscoveryError(ValueError):
    """Raised when a condition's native discovery contract is inconsistent."""


def expected_native_skills(condition_card: Mapping[str, Any]) -> dict[str, str]:
    """Return the complete native skill inventory, with legacy fallback."""

    discovery = condition_card.get("native_discovery")
    if discovery is None:
        legacy = condition_card.get("entry_skills")
        if not isinstance(legacy, Mapping) or not all(
            isinstance(name, str) and isinstance(path, str)
            for name, path in legacy.items()
        ):
            raise NativeSkillDiscoveryError("missing native skill inventory")
        return dict(legacy)
    if not isinstance(discovery, Mapping):
        raise NativeSkillDiscoveryError("native_discovery must be a mapping")
    if discovery.get("protocol_id") != "native-skill-discovery/v1":
        raise NativeSkillDiscoveryError("unsupported native discovery protocol")
    skills = discovery.get("skills")
    if (
        not isinstance(skills, Mapping)
        or not skills
        or not all(
            isinstance(name, str) and isinstance(path, str)
            for name, path in skills.items()
        )
    ):
        raise NativeSkillDiscoveryError("native_discovery.skills is invalid")
    if discovery.get("skill_count") != len(skills):
        raise NativeSkillDiscoveryError("native discovery skill_count mismatch")
    root = discovery.get("root_entry")
    native = condition_card.get("native_contract")
    if not isinstance(root, Mapping) or not isinstance(native, Mapping):
        raise NativeSkillDiscoveryError("native discovery root contract is missing")
    root_name = native.get("entry_name")
    root_path = skills.get(root_name)
    if root != {"name": root_name, "path": root_path} or not root_path:
        raise NativeSkillDiscoveryError("native discovery root entry mismatch")
    return dict(skills)


def inventory_native_skills(
    agent_space: Path, condition_card: Mapping[str, Any]
) -> dict[str, Any]:
    """Inventory declared discovery paths without claiming runtime activation."""

    skills = expected_native_skills(condition_card)
    inventory: list[dict[str, Any]] = []
    missing: list[str] = []
    for name, relative in sorted(skills.items()):
        path = agent_space / relative
        regular = path.is_file() and not path.is_symlink()
        if not regular:
            missing.append(relative)
        inventory.append(
            {
                "name": name,
                "path": relative,
                "regular_file": regular,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()
                if regular
                else None,
            }
        )
    return {
        "skills": skills,
        "skill_count": len(skills),
        "inventory": inventory,
        "missing_paths": missing,
    }
