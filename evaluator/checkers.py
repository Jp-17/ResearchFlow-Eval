from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import CheckerError


@dataclass(frozen=True)
class CheckerResult:
    checker_id: str
    status: str
    facts: dict[str, Any]
    stderr: str = ""


class CheckerRegistry:
    """Use an explicit checker registry. An empty profile never executes unregistered code."""

    def __init__(self, commands: dict[str, list[str]] | None = None):
        self._commands = commands or {}

    def run(
        self,
        checker_id: str,
        request: dict[str, Any],
        *,
        cwd: Path,
        timeout_seconds: int = 60,
    ) -> CheckerResult:
        command = self._commands.get(checker_id)
        if command is None:
            raise CheckerError(f"checker 未注册: {checker_id}")
        completed = subprocess.run(
            command,
            cwd=cwd,
            input=json.dumps(request, ensure_ascii=False),
            text=True,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            env={"PATH": "/usr/bin:/bin"},
        )
        if completed.returncode != 0:
            raise CheckerError(
                f"checker {checker_id} exit={completed.returncode}: {completed.stderr[-1000:]}"
            )
        try:
            facts = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise CheckerError(f"checker {checker_id} 输出不是 JSON") from exc
        if not isinstance(facts, dict):
            raise CheckerError(f"checker {checker_id} 输出顶层必须是 object")
        return CheckerResult(checker_id=checker_id, status="complete", facts=facts)
