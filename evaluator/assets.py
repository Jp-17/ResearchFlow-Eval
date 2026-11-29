"""Resolve scoring assets independently, defaulting to the task evaluation directory."""

from dataclasses import replace
from pathlib import Path

from .config import load_yaml
from .hashing import sha256_json, sha256_tree


def asset_root(task_package: Path, evaluation_assets: Path | None = None) -> Path:
    return (evaluation_assets or task_package / "evaluation").resolve()


def instruction_path(root: Path, stage_id: str) -> Path:
    profile = load_yaml(root / "scoring_profile.yaml")
    return root / profile.get("stage_instructions", {}).get(
        stage_id, "instructions/evaluator.md"
    )


def resolve_inputs(resolver, task_package, run_root, stage_id, evaluation_assets=None):
    resolved = resolver.resolve_stage(task_package, run_root, stage_id)
    if evaluation_assets is None:
        return resolved
    root = asset_root(task_package, evaluation_assets)
    refs = [dict(ref) for ref in resolved.input_refs]
    for ref in refs:
        if ref["role"] == "task_evaluation":
            ref.update(path=str(root), sha256=sha256_tree(root), exists=root.exists())
    return replace(resolved, input_refs=refs, input_digest=sha256_json(refs))
