"""Persist provider streams and liveness without imposing a wall-clock limit."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from pathlib import Path


def run(command, *, cwd, input, timeout, directory, env=None, tool_transport=None):
    from .claude_tool_transport import transport_environment

    with transport_environment(tool_transport, env, directory) as child_environment:
        return _run(
            command,
            cwd=cwd,
            input=input,
            timeout=timeout,
            directory=directory,
            env=child_environment,
        )


def _run(command, *, cwd, input, timeout, directory, env=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    directory.chmod(0o700)
    start = time.monotonic()
    with (
        (directory / "stdout.txt").open("w") as out,
        (directory / "stderr.txt").open("w") as err,
    ):
        child = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=out,
            stderr=err,
            text=True,
            start_new_session=True,
            env=env,
        )
        (directory / "process.json").write_text(
            json.dumps(
                {
                    "pid": child.pid,
                    "started_at_unix": time.time(),
                    "timeout_seconds": timeout,
                }
            )
        )
        try:
            child.stdin.write(input)
            child.stdin.close()
            with (directory / "lifecycle.jsonl").open("a") as log:
                while True:
                    elapsed = time.monotonic() - start
                    log.write(
                        json.dumps(
                            {
                                "at_unix": time.time(),
                                "pid": child.pid,
                                "elapsed_seconds": elapsed,
                                "returncode": child.poll(),
                            }
                        )
                        + "\n"
                    )
                    log.flush()
                    if child.poll() is not None:
                        break
                    if timeout is not None and elapsed >= timeout:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
        except BaseException:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
            raise
    stdout = (directory / "stdout.txt").read_text()
    if (
        "--output-format" in command
        and command[command.index("--output-format") + 1] == "stream-json"
    ):
        events = []
        for line in stdout.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        results = [e for e in events if e.get("type") == "result"]
        tool_events = []
        for e in events:
            message = e.get("message")
            for block in (
                message.get("content", []) if isinstance(message, dict) else []
            ):
                if isinstance(block, dict) and block.get("type") in {
                    "tool_use",
                    "tool_result",
                }:
                    tool_events.append(block)
        (directory / "tool-events.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in tool_events)
        )
        if len(results) == 1:
            stdout = json.dumps(results[0], ensure_ascii=False)
    return subprocess.CompletedProcess(
        command,
        child.returncode,
        stdout,
        (directory / "stderr.txt").read_text(),
    )
