from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .errors import EvaluationError


def evaluation_id(
    profile_id: str,
    input_digest: str,
    attempt_id: str,
    stage_id: str | None = None,
) -> str:
    components = [profile_id]
    if stage_id:
        components.append(stage_id.lower())
    components.extend([input_digest[:12], attempt_id])
    raw = "--".join(components)
    return re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-")


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def render_report(score: dict[str, Any]) -> str:
    lines = [
        f"# Evaluation：{score['evaluation_id']}",
        "",
        f"- 状态：`{score['evaluation_status']}`",
        f"- Profile：`{score['profile']['profile_id']}`",
        f"- Validity：`{score['validity_verdict']}`",
    ]
    if score["evaluation_status"] == "complete":
        lines.extend(["", "## 阶段分数", ""])
        for stage in score["stages"]:
            lines.append(f"- {stage['stage_id']}：{stage['scientific_score']:.2f}")
            for parent in stage["parents"]:
                lines.append(
                    f"  - {parent['parent_id']}：{parent['scientific_score']:.2f}"
                )
        if score.get("parts"):
            lines.extend(["", "## Part 分数", ""])
            for part in score["parts"]:
                lines.append(f"- {part['part_id']}：{part['scientific_score']:.2f}")
        if score.get("full_workflow_score") is not None:
            lines.extend(["", f"Full workflow：{score['full_workflow_score']:.2f}"])
    if score.get("diagnostics"):
        lines.extend(
            [
                "",
                "## 独立诊断",
                "",
                "诊断不参与 scientific score；来源与人工核验状态见 score.json 的 diagnostics。",
                "",
            ]
        )
    if score.get("errors"):
        lines.extend(["", "## Evaluator errors", ""])
        lines.extend(f"- {error['message']}" for error in score["errors"])
    lines.extend(
        [
            "",
            "## 审计说明",
            "",
            "机器可读事实以 `score.json` 为唯一 source of truth；本报告只提供人类可读视图。",
            "",
        ]
    )
    return "\n".join(lines)


def write_evaluation_bundle(
    output_root: Path,
    score: dict[str, Any],
    judge_audit: list[dict[str, Any]] | None,
    checker_audit: list[dict[str, Any]] | None = None,
    aggregation_audit: dict[str, Any] | None = None,
) -> Path:
    destination = output_root / "evaluation" / score["evaluation_id"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise EvaluationError(f"拒绝覆盖既有 evaluation: {destination}")
    temporary = Path(
        tempfile.mkdtemp(prefix=".nrb-evaluation-", dir=destination.parent)
    )
    try:
        (temporary / "audit").mkdir()
        _write_json(temporary / "score.json", score)
        (temporary / "report.md").write_text(render_report(score), encoding="utf-8")
        if judge_audit is not None:
            _write_json(temporary / "audit" / "judge_raw.json", {"calls": judge_audit})
        if aggregation_audit is not None:
            _write_json(
                temporary / "audit" / "aggregation_sources.json", aggregation_audit
            )
        if checker_audit:
            _write_json(
                temporary / "audit" / "checker_facts.json", {"checks": checker_audit}
            )
        os.rename(temporary, destination)
    except Exception:
        for child in sorted(temporary.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        if temporary.exists():
            temporary.rmdir()
        raise
    return destination
