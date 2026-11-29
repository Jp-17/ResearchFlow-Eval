"""Build-time closure resolution for native skill projections."""

from __future__ import annotations

import re
from collections import deque
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

import yaml


class SkillDependencyError(RuntimeError):
    """Raised when a native skill dependency contract is incomplete."""


CONTRACT_KEYS = {
    "schema_version",
    "policy",
    "catalog_root",
    "catalog_depths",
    "root_skills",
    "excluded_skills",
    "auto_project",
    "compatibility_skill_roots",
}
POLICIES = {"full-catalog", "transitive"}
SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SLASH_INVOCATION = re.compile(r"(?<![A-Za-z0-9/])/(?:[A-Za-z0-9]+:)?([a-z][a-z0-9-]+)")


def _safe_relative(value: Any, *, label: str) -> PurePosixPath:
    if not isinstance(value, str):
        raise SkillDependencyError(f"{label} must be a string")
    path = PurePosixPath(value)
    if not value or path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise SkillDependencyError(f"unsafe {label}: {value!r}")
    return path


def _string_list(value: Any, *, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SkillDependencyError(f"{label} must be a list of strings")
    if len(value) != len(set(value)):
        raise SkillDependencyError(f"{label} must not contain duplicates")
    return list(value)


def _skill_name(skill_file: Path) -> str:
    text = skill_file.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise SkillDependencyError(f"skill has no YAML frontmatter: {skill_file}")
    try:
        _, frontmatter, _ = text.split("---", 2)
        payload = yaml.safe_load(frontmatter)
    except (ValueError, yaml.YAMLError) as exc:
        raise SkillDependencyError(
            f"cannot parse skill frontmatter: {skill_file}: {exc}"
        ) from exc
    name = payload.get("name") if isinstance(payload, dict) else None
    if not isinstance(name, str) or not SKILL_NAME.fullmatch(name):
        raise SkillDependencyError(f"invalid skill name in {skill_file}: {name!r}")
    return name


def _catalog(
    source_root: Path, catalog_root: PurePosixPath, depths: Sequence[int]
) -> dict[str, Path]:
    root = source_root / Path(*catalog_root.parts)
    if not root.is_dir():
        raise SkillDependencyError(f"skill catalog root is missing: {catalog_root}")
    by_name: dict[str, Path] = {}
    for skill_file in sorted(root.rglob("SKILL.md")):
        relative_parent = skill_file.parent.relative_to(root)
        if len(relative_parent.parts) not in depths:
            continue
        name = _skill_name(skill_file)
        if name in by_name:
            raise SkillDependencyError(f"duplicate skill name in catalog: {name}")
        by_name[name] = skill_file.parent
    if not by_name:
        raise SkillDependencyError("skill dependency catalog is empty")
    return by_name


def _dependencies(skill_dir: Path, catalog_names: set[str]) -> set[str]:
    dependencies: set[str] = set()
    for path in sorted(skill_dir.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        dependencies.update(SLASH_INVOCATION.findall(text))
    return dependencies & catalog_names


def _selected_covers(path: str, selected_paths: Sequence[str]) -> bool:
    return any(path == item or path.startswith(f"{item}/") for item in selected_paths)


def resolve_skill_dependency_contract(
    source_root: Path,
    contract: Mapping[str, Any],
    *,
    selected_paths: Sequence[str],
    disabled_capabilities: Sequence[str],
    native_skill_root: str,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Resolve and validate one native skill graph before materialization."""

    unknown = set(contract) - CONTRACT_KEYS
    if unknown:
        raise SkillDependencyError(
            "unknown skill_dependency_contract keys: " + ", ".join(sorted(unknown))
        )
    if contract.get("schema_version") != 1:
        raise SkillDependencyError("skill dependency contract schema_version must be 1")
    policy = contract.get("policy")
    if policy not in POLICIES:
        raise SkillDependencyError(
            "skill dependency policy must be full-catalog or transitive"
        )
    catalog_value = contract.get("catalog_root")
    catalog_root = (
        PurePosixPath(".")
        if catalog_value == "."
        else _safe_relative(catalog_value, label="skill catalog root")
    )
    raw_depths = contract.get("catalog_depths")
    if (
        not isinstance(raw_depths, list)
        or not raw_depths
        or not all(isinstance(item, int) and item > 0 for item in raw_depths)
        or len(raw_depths) != len(set(raw_depths))
    ):
        raise SkillDependencyError(
            "catalog_depths must be a non-empty list of unique positive integers"
        )
    root_skills = _string_list(contract.get("root_skills"), label="root_skills")
    if not root_skills:
        raise SkillDependencyError("root_skills must not be empty")
    excluded = contract.get("excluded_skills")
    if not isinstance(excluded, dict) or not all(
        isinstance(name, str) and isinstance(reason, str) and reason
        for name, reason in excluded.items()
    ):
        raise SkillDependencyError(
            "excluded_skills must map skill names to disabled capabilities"
        )
    if contract.get("auto_project") is not True:
        raise SkillDependencyError("skill dependency contract must enable auto_project")
    compatibility_roots = _string_list(
        contract.get("compatibility_skill_roots", []),
        label="compatibility_skill_roots",
    )
    normalized_compatibility_roots = [
        _safe_relative(value, label="compatibility skill root").as_posix()
        for value in compatibility_roots
    ]

    catalog = _catalog(source_root, catalog_root, raw_depths)
    missing_roots = sorted(set(root_skills) - set(catalog))
    if missing_roots:
        raise SkillDependencyError(
            "root skills are absent from catalog: " + ", ".join(missing_roots)
        )
    unknown_exclusions = sorted(set(excluded) - set(catalog))
    if unknown_exclusions:
        raise SkillDependencyError(
            "excluded skills are absent from catalog: " + ", ".join(unknown_exclusions)
        )
    invalid_reasons = sorted(set(excluded.values()) - set(disabled_capabilities))
    if invalid_reasons:
        raise SkillDependencyError(
            "skill exclusions are not declared disabled capabilities: "
            + ", ".join(invalid_reasons)
        )

    edges: dict[str, list[str]] = {}
    encountered_exclusions: set[str] = set()
    if policy == "full-catalog":
        required = set(catalog) - set(excluded)
        encountered_exclusions = set(excluded)
    else:
        required: set[str] = set()
        queue = deque(root_skills)
        while queue:
            name = queue.popleft()
            if name in excluded:
                encountered_exclusions.add(name)
                continue
            if name in required:
                continue
            required.add(name)
            dependencies = _dependencies(catalog[name], set(catalog))
            edges[name] = sorted(dependencies)
            queue.extend(sorted(dependencies - required))
    unused_exclusions = sorted(set(excluded) - encountered_exclusions)
    if unused_exclusions:
        raise SkillDependencyError(
            "excluded skills are not reachable from the declared roots: "
            + ", ".join(unused_exclusions)
        )

    native_root = _safe_relative(
        native_skill_root, label="native skill root"
    ).as_posix()
    projections: list[dict[str, str]] = []
    source_paths: dict[str, str] = {}
    for name in sorted(required):
        source = catalog[name].relative_to(source_root).as_posix()
        if not _selected_covers(source, selected_paths):
            raise SkillDependencyError(
                f"required skill is outside selected closure: {name} ({source})"
            )
        source_paths[name] = source
        projections.append({"source": source, "destination": f"{native_root}/{name}"})
        projections.extend(
            {"source": source, "destination": f"{root}/{name}"}
            for root in normalized_compatibility_roots
        )

    audit = {
        "protocol_id": "skill-dependency-closure/v1",
        "policy": policy,
        "catalog_root": catalog_root.as_posix(),
        "catalog_depths": sorted(raw_depths),
        "catalog_skill_count": len(catalog),
        "compatibility_skill_roots": normalized_compatibility_roots,
        "root_skills": sorted(root_skills),
        "required_skill_count": len(required),
        "required_skills": sorted(required),
        "required_skill_sources": source_paths,
        "excluded_skills": dict(sorted(excluded.items())),
        "dependency_edges": dict(sorted(edges.items())),
    }
    return projections, audit
