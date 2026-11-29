#!/usr/bin/env python3
"""Create a local task copy with explicit resource locations; no provider calls."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime.spec import load_task_spec


def configure(
    task: str, data: Path, environment: Path, template: Path, output: Path
) -> Path:
    catalog = json.loads((ROOT / "tasks/catalog.json").read_text())
    source = ROOT / catalog[task]["task_package"]
    roots = [p.expanduser().resolve(strict=True) for p in (data, environment, template)]
    if any(not p.is_dir() for p in roots):
        raise ValueError("Data, environment and template roots must be directories.")
    for index, path in enumerate(roots):
        bundled_template = index == 2 and (
            path == ROOT / "assets/paper_templates"
            or ROOT / "assets/paper_templates" in path.parents
        )
        if (
            path == ROOT
            or path in ROOT.parents
            or (ROOT in path.parents and not bundled_template)
        ):
            raise ValueError(
                "Resource mounts must not expose the repository or hidden task assets; only bundled paper templates may be inside this checkout."
            )
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite configured task: {output}")
    staging = output.with_name(output.name + ".configuring")
    if staging.exists():
        raise FileExistsError(staging)
    try:
        shutil.copytree(source, staging, symlinks=True)
        replacements = dict(
            zip(("/RFE/DATA", "/RFE/ENV", "/RFE/TEMPLATE"), map(str, roots))
        )
        for directory in ("agent_visible", "runtime"):
            for path in (staging / directory).rglob("*"):
                if not path.is_file() or path.is_symlink():
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                except UnicodeError:
                    continue
                for old, new in replacements.items():
                    text = text.replace(old, new)
                path.write_text(text, encoding="utf-8")
        load_task_spec(staging / "runtime/agent_space.yaml")
        output.parent.mkdir(parents=True, exist_ok=True)
        staging.rename(output)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=("spint", "fits"), required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--environment-root", type=Path, required=True)
    parser.add_argument(
        "--template-root", type=Path, default=ROOT / "assets/paper_templates/iclr2027"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(
        configure(
            args.task,
            args.data_root,
            args.environment_root,
            args.template_root,
            args.output,
        )
    )


if __name__ == "__main__":
    main()
