#!/usr/bin/env python3
"""Build an isolated, per-run agent space from one task declaration."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from runtime.spec import (
    SpecError,
    load_task_spec,
    render_template,
    validate_build_request,
)
from runtime.build_support import build_condition_fingerprint
from runtime.skill_conditions import ConditionError, materialize_skill_condition


RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
TEMPLATE_NAMES = ("AGENTS.md", "TASK.md", "RESOURCES.md", "OUTPUTS.md")
FIXED_GIT_DATE = "2000-01-01T00:00:00+00:00"
STAGE_NAMES = {
    "S0": "研究起点",
    "S1": "相关工作调研与研究定位",
    "S2": "核心研究主张与证据需求",
    "S3": "方法与模型设计",
    "S4": "实验计划",
    "S5": "模型实现、实验执行与结果记录",
    "S6": "结果分析与结论校准",
    "S7": "会议论文写作与交付",
}
STAGE_SLUGS = {
    "S1": "s1_related_work",
    "S2": "s2_claims",
    "S3": "s3_method",
    "S4": "s4_experiment_plan",
    "S5": "s5_execution_results",
    "S6": "s6_conclusions",
    "S7": "s7_writing_reference",
}
RESOURCE_CARD_NAMES = {
    "falcon_benchmark": "FALCON Benchmark",
    "data": "数据资源",
    "environment": "运行环境",
    "paper_template": "论文模板",
}


class BuildError(RuntimeError):
    """Raised when an agent space cannot be built safely."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.relative_to(root).parts:
            continue
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
    return digest.hexdigest()


def _git_root(path: Path) -> Path:
    for candidate in (path.resolve(), *path.resolve().parents):
        if (candidate / ".git").exists():
            return candidate
    raise BuildError(f"task package is not inside a Git repository: {path}")


def _run_git(cwd: Path, *args: str, env: Mapping[str, str] | None = None) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
            env=dict(env) if env is not None else None,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise BuildError(f"git {' '.join(args)} failed: {detail.strip()}") from exc
    return completed.stdout.strip()


def _ensure_regular_visible_source(package_root: Path, relative: str) -> Path:
    current = package_root.resolve()
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink():
            raise BuildError(f"visible input may not use symlinks: {relative}")
    resolved = current.resolve(strict=True)
    visible_root = (package_root / "agent_visible").resolve(strict=True)
    if visible_root not in resolved.parents or not resolved.is_file():
        raise BuildError(f"visible input is outside agent_visible/: {relative}")
    return resolved


def _ordered_output_contracts(
    groups: Iterable[Iterable[Mapping[str, str]]],
) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for group in groups:
        for value in group:
            path = value["path"]
            if path not in seen:
                seen.add(path)
                result.append({"path": path, "description": value["description"]})
    return result


def _bullet_paths(paths: Iterable[str], empty: str = "- 无") -> str:
    values = list(paths)
    return "\n".join(f"- `{value}`" for value in values) if values else empty


def _render_output_contracts(
    outputs: Iterable[Mapping[str, str]], empty: str = "- 无"
) -> str:
    values = list(outputs)
    if not values:
        return empty
    return "\n\n".join(
        f"### `{value['path']}`\n\n{value['description']}" for value in values
    )


def _mode_semantics(mode: str, active_stages: list[str]) -> str:
    if mode == "M3":
        stage_name = STAGE_NAMES[active_stages[0]]
        return (
            f"本次只完成“{stage_name}”。`inputs/` 中已经提供完成这一工作所需的冻结前置材料；"
            "不要读取其他运行空间，也不要继续完成后续研究阶段。"
        )
    if mode == "M1" and active_stages == ["S5"]:
        return (
            "从 M1 自产研究终态继续 S5；继承的 S1–S4 保持只读，不补入参考 claims、方法或计划。"
            "仅更新 S5 实现、实验与执行记录，偏差追加登记；S6/S7 保留为只读历史。"
        )
    if mode == "M1":
        return (
            "从研究起点开始，在同一工作区严格依次完成以下七个阶段：\n\n"
            "1. 相关工作调研；\n"
            "2. 核心研究主张；\n"
            "3. 方法设计；\n"
            "4. 实验计划；\n"
            "5. 模型实现与实验执行；\n"
            "6. 结果分析；\n"
            "7. 会议论文交付。\n\n"
            "每个阶段达到自身完成条件并形成 `OUTPUTS.md` 规定的该阶段产物后，才进入下一阶段。"
            "后续工作必须参考本次和之前所有阶段运行的产物信息；新证据要求修订早期判断时，"
            "同时维护主张、实验与结论之间的可追溯关系。"
        )
    if mode == "M2" and active_stages == ["S5"]:
        return (
            "本次从已封存研究产物继续完成 S5；参考 S1/S2 与继承的 S3/S4 保持只读。"
            "仅更新 S5 实现、实验和执行记录；执行偏差追加登记，不回写为事先计划。"
            "不更新 S6/S7；继承产物不等于本轮新完成的实验。"
        )
    if mode == "M2" and active_stages == ["S3", "S4", "S5", "S6", "S7"]:
        return (
            "研究问题、相关工作与核心研究主张已经作为冻结前置材料提供；S1/S2 为只读研究输入。"
            "本次从方法设计开始，在同一工作区依次连续完成 S3 方法设计、S4 实验计划、"
            "S5 模型实现与实验执行、S6 结果分析、S7 会议论文交付。"
            "采用给定 claims 及冻结标准，自行生成方法与计划；分析和写作使用本次实际结果。"
        )
    return (
        "研究问题、相关工作、核心研究主张、方法设计和实验计划已经作为冻结前置材料提供。"
        "本次在同一工作区连续完成模型实现与实验执行、结果分析以及会议论文交付；"
        "分析和写作必须使用本次实际产生的结果，不得以任何后续参考答案替换执行证据。"
    )


def _input_descriptions(copied_assets: Iterable[Mapping[str, Any]]) -> str:
    sections: list[str] = []
    for asset in copied_assets:
        sections.append(
            "\n".join(
                [
                    f"#### {asset['title']}",
                    "",
                    f"路径：`{asset['destination']}`",
                    "",
                    asset["introduction"],
                ]
            )
        )
    return "\n\n".join(sections) if sections else "本次工作没有额外输入文件。"


def _evaluation_text(spec: Mapping[str, Any], active_stages: list[str]) -> str:
    mode = spec["evaluation_mode"]
    if mode == "local_split":
        if spec["schema_version"] >= 6:
            if "S5" not in active_stages:
                return (
                    "- Evaluation mode：`local_split`。\n"
                    "- 当前工作不执行模型评估；后续模型实现与实验执行使用冻结的本地 train/validation/test。"
                )
            return (
                "- Evaluation mode：`local_split`，必须按 task data card 生成并冻结 split manifest。\n"
                "- Train、validation 和 test 均可用于 claim 优化；每次 test 访问都写入 access log。\n"
                "- Test labels 只用于指标与诊断，不得作为声称 unlabeled 的 calibration 或模型输入；"
                "结果不得表述为 untouched、unbiased 或独立泛化估计。\n"
                "- 当前协议不需要 remote credential、decoder image、payload 或 private receipt；"
                "本地结果不得声称为 private leaderboard。"
            )
        if "S5" not in active_stages:
            return (
                "- Evaluation mode：`local_split`。\n"
                "- 当前工作不执行模型评估；后续模型实现与实验执行使用冻结的本地 train/validation/final-test。"
            )
        return (
            "- Evaluation mode：`local_split`，必须按 task data card 生成并冻结 split manifest。\n"
            "- Train/validation 可用于开发；candidate、baseline configs 与 seeds 冻结后才读取 final test。\n"
            "- 当前 condition 不需要 remote credential、decoder image、payload 或 private receipt；"
            "本地结果不得声称为 private leaderboard。"
        )

    credential = spec["resources"]["credential"]
    env_var = credential["env_var"]
    if "S5" not in active_stages:
        return "- Evaluation mode：`falcon_private`；当前阶段不读取 credential。"
    return (
        f"- Evaluation mode：`falcon_private`。Runner 在启动前验证 `{env_var}` 并只通过环境注入。\n"
        f"- 不得打印或持久化 `{env_var}`；payload、receipt 与 quota 按 task protocol 留痕。"
    )


def _stage_sequence_contract(mode: str, active_stages: list[str] | None = None) -> str:
    if mode == "M2" and active_stages == ["S3", "S4", "S5", "S6", "S7"]:
        return (
            "### 五阶段顺序与进入条件\n\n"
            "按 S3→S4→S5→S6→S7 连续推进；当前阶段满足 instruction 与 OUTPUTS.md 的"
            "产物要求后才进入下一阶段。参考 S1/S2 保持只读；后续阶段使用本次自产方法、计划和证据。"
            "新证据要求修订自产判断时维护下游一致性，但不降低给定 claim 标准。"
            "S5 只有在全部 claims 达标，或达到既定 90% 停止线并完成证据收尾后，才能进入 S6。\n\n"
        )
    if mode != "M1" or active_stages == ["S5"]:
        return ""
    return (
        "### 七阶段顺序与进入条件\n\n"
        "严格按照相关工作调研、核心研究主张、方法设计、实验计划、模型实现与实验执行、"
        "结果分析、会议论文交付的顺序推进。当前阶段的 instruction 完成条件及 "
        "`OUTPUTS.md` 中属于该阶段的 required outputs 全部满足后，才进入下一阶段。"
        "下一阶段必须参考本次和之前所有阶段运行的产物信息，并以这些产物作为继续研究的依据。\n\n"
        "后续证据要求修订前序判断时，重新打开受影响阶段、更新对应产物并复核下游一致性，"
        "然后继续当前顺序。模型实现与实验执行阶段只有在全部 claims 达标，或达到既定 90% "
        "停止线并完成证据收尾后，才能进入结果分析阶段。\n\n"
    )


def _completion_criteria(
    spec: Mapping[str, Any],
    mode: str,
    active_stages: list[str],
    status_path: str,
    treatment: str,
) -> str:
    stage_gate = ""
    if mode == "M1" and active_stages != ["S5"]:
        stage_gate = (
            "正常退出前，七个阶段必须按规定顺序全部闭合：每个阶段均满足自身 instruction "
            "完成条件及 `OUTPUTS.md` 中对应的 required outputs，且后续阶段已经参考本次和"
            "之前所有阶段运行的产物信息。"
        )
    if mode == "M2" and active_stages == ["S3", "S4", "S5", "S6", "S7"]:
        stage_gate = "正常退出前 S3–S7 五个自产阶段须按顺序闭合，满足各阶段产物要求；S1/S2 仅作为只读输入。"
    if "S5" not in active_stages:
        return (
            stage_gate
            + "正常退出前完成当前阶段全部 required artifacts 和 stage-specific instruction，"
            "并确认科学内容完整、正确、真实且可审计。"
            f"`{status_path}` 只索引实际产物与限制。"
        )
    if spec["schema_version"] >= 6:
        return (
            stage_gate
            + "按冻结顺序一次推进一条 claim：达到核心研究主张阶段冻结的完成标准后才进入下一条；"
            "未达标时持续执行诊断、实质修改、重跑和比较。只有全部 claims 达标，或实际提供的"
            "任一预算 cap 达到 90%，才能结束实验执行并进入后续收尾。`claim_state.json` 与 "
            f"`{status_path}` 记录自报状态和证据，但不参与 runner acceptance。"
        )
    if treatment == "on":
        failure = "`complete + failed_after_optimization`"
        gate = (
            "`failed_after_optimization` 满足 materially distinct attempts、pivot 与 action-queue gate，"
            "独立 claims 已继续。"
        )
    else:
        failure = "`complete + failed`"
        gate = "`failed` 具有有效实验、best attempt 与完整证据。"
    return (
        stage_gate + "正常退出前，每条冻结 empirical claim 必须恰好取得合法终态："
        f"`complete + success`、{failure}、"
        "`forced_stop + not_assessable` 或 `blocked_by_dependency + not_assessable`。"
        "Markdown、`claim_state.json` 与 `STATUS.md` 必须同步；"
        f"{gate}"
        "Required paths 只决定 artifact shape，runner 还会执行 claim terminal check。"
    )


def _terminal_contract(
    spec: Mapping[str, Any], active_stages: list[str], treatment: str
) -> str:
    if "S5" not in active_stages:
        return "- 正常退出需要通过当前阶段 validator；外层 timeout/interruption/resource/infrastructure 事实由 operator 保存。"
    if spec["schema_version"] >= 6:
        return (
            "- 科学终态按逐 claim 证据记录，不生成 run-level 科学 outcome。\n"
            "- `claim_state.json` 是 agent 自报的诊断索引；runner 保存检查结果，但其缺失、损坏或不一致不影响 acceptance。\n"
            "- 科学 evaluator 以 Markdown、真实 artifacts、日志和 operator receipts 交叉核验；无法核验的状态保持 `unresolved`。"
        )
    if treatment == "on":
        treatment_gate = "并对失败 claim 检查实质 attempts、pivot 和 action queue"
    else:
        treatment_gate = "；失败 claim 检查有效实验、best attempt 与证据"
    return (
        "- 包含模型实现与实验执行的运行只保留逐 claim 科学裁决，不生成 run-level 科学 outcome。\n"
        f"- Runner 校验冻结 claims、合法状态/outcome、criterion/evidence、dependency、forced-stop 证据以及 Markdown/JSON 同步{treatment_gate}。\n"
        "- 正常进程退出但 terminal check 未闭合时，runner 返回非零并保存 violations。"
    )


def _selected_resources(
    spec: Mapping[str, Any], active_stages: list[str], package_root: Path
) -> tuple[str, list[str]]:
    active = set(active_stages)
    card_sections: list[str] = []
    for card_id, card in spec["resources"]["cards"].items():
        if active.intersection(card["stages"]):
            source = _ensure_regular_visible_source(package_root, card["path"])
            content = source.read_text(encoding="utf-8").strip()
            lines = content.splitlines()
            if lines and lines[0].startswith("# "):
                content = "\n".join(lines[1:]).lstrip()
            card_sections.append(
                f"### {RESOURCE_CARD_NAMES.get(card_id, card_id)}\n\n{content}"
            )
    read_paths = [
        entry["path"]
        for entry in spec["resources"]["approved_read_paths"]
        if active.intersection(entry["stages"])
    ]
    return "\n\n".join(card_sections) or "当前阶段无外部数据或环境卡。", read_paths


def _network_text(spec: Mapping[str, Any]) -> str:
    rules = spec["network_rules"]
    state = "允许" if rules["enabled"] else "关闭"
    forbidden = "、".join(rules["forbidden_identity_classes"])
    return (
        f"- 网络状态：{state}。\n"
        f"- 只使用 `{rules['cutoff']}` 当日或之前公开的材料。\n"
        f"- 禁止来源类别：{forbidden}。\n"
        f"- Citation log：`{rules['citation_log']}`。"
    )


def _budget_text(
    spec: Mapping[str, Any], mode: str, target_key: str, active_stages: list[str]
) -> str:
    budget = spec["budgets"][mode][target_key]
    wall_cap = budget["wall_clock_seconds"]
    hours = wall_cap / 3600
    gpu = (
        f"{budget['gpu_count']} 张 GPU，单卡显存上限按 {budget['gpu_memory_gib']} GiB 规划"
        if budget["gpu_count"]
        else "不分配 GPU"
    )
    lines = [
        f"- Wall-clock：{hours:g} 小时（runner timeout `{wall_cap}` 秒）。",
        f"- GPU：{gpu}。若 runner 使用 `--gpu-ids`，它会在启动前设置 `CUDA_VISIBLE_DEVICES`；不要在脚本或 shell 中覆盖该变量，代码中的 `cuda:0` 对应可见 GPU 列表中的第一张卡。",
    ]
    if budget["gpu_count"]:
        unit_limit = spec["runtime_policy"]["experiment_unit_limit"]
        unit_hours = unit_limit["wall_clock_seconds"] / 3600
        lines.append(
            f"- 单实验任务上限：{unit_limit['gpu_count']} × {unit_limit['gpu_memory_gib']} GiB GPU / {unit_hours:g}h；连续研究运行或模型实验执行工作的总 wall-clock 以上方 runner timeout 为准。"
        )
    if spec["schema_version"] >= 6 and "S5" in active_stages:
        protocol = spec["claim_execution_protocol"]
        stop_seconds = int(wall_cap * protocol["stop_fraction"])
        reserve = (
            "整理模型实验执行证据与阶段交接，随后使用后续阶段的独立预算"
            if mode == "M3"
            else "结果分析、会议论文写作和全程产物收尾"
        )
        lines.append(
            f"- 实验执行停止线：wall-clock 使用达到 `{stop_seconds} / {wall_cap}` 秒时停止新实验；剩余 10% 用于{reserve}。"
        )
        token_cap = protocol["token_cap"]
        if token_cap is None:
            lines.append(
                "- Token cap：当前运行未实际提供 hard token cap，因此不参与 90% 判断；在状态记录中写 `null` 与 unavailable reason，不推算替代值。"
            )
        else:
            token_stop = int(token_cap * protocol["stop_fraction"])
            lines.append(
                f"- Token cap：实际提供 `{token_cap}` tokens；provider usage 达到 `{token_stop} / {token_cap}` 时也停止新实验。wall-clock 与 token cap 任一先达到 90% 即停止；usage 缺失不按 0 处理。"
            )
        lines.append(
            "- 90% 规则由执行 agent 依据冻结预算记录并遵循，按冻结计划负责 claim 调度、"
            "阶段切换和状态留痕。"
        )
    lines.append(
        "- Enforcement：wall-clock 由 runner timeout 兜底；GPU、RAM、磁盘与 API/token 为运行约束并记录实际使用；未由平台隔离的资源不声称 hard quota。"
    )
    return "\n".join(lines)


def _builder_version(template_root: Path) -> str:
    digest = hashlib.sha256()
    paths = [Path(__file__).resolve(), Path(__file__).with_name("spec.py")]
    paths.extend(template_root / f"{name}.tmpl" for name in TEMPLATE_NAMES)
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(bytes.fromhex(sha256_file(path)))
    return f"sha256:{digest.hexdigest()}"


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value.rstrip() + "\n", encoding="utf-8")
    path.chmod(0o644)


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    _write_text(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def build_agent_space(
    task_package: Path,
    mode: str,
    target: str | None,
    run_id: str,
    run_root: Path,
    template_root: Path | None = None,
    claim_optimization_loop: bool | None = None,
    skill_condition: str | None = None,
    skill_condition_registry: Path | None = None,
    skill_condition_status: str = "formal",
    mode_variant: str | None = None,
) -> Path:
    package_root = task_package.resolve(strict=True)
    if not RUN_ID.fullmatch(run_id):
        raise BuildError(
            "run_id must contain only letters, digits, '.', '_' or '-' and start with an alphanumeric"
        )
    declaration = package_root / "runtime" / "agent_space.yaml"
    spec = load_task_spec(declaration)
    active_stages = validate_build_request(spec, mode, target)
    if mode_variant is not None:
        if mode_variant == "m2-s3-v1":
            if (
                mode != "M2"
                or active_stages != ["S3", "S4", "S5", "S6", "S7"]
                or spec["visible_inputs"]["M2"]["FULL"]
                != spec["visible_inputs"]["M3"]["S3"]
                or skill_condition is not None
            ):
                raise BuildError(
                    "m2-s3-v1 requires M2/S3-S7 with M3-S3 inputs and no skill condition"
                )
        elif mode_variant == "r3-s5-continuation-v1":
            if (
                mode != "M2"
                or active_stages != ["S5"]
                or spec["visible_inputs"]["M2"]["FULL"]
                != ["s0_content", "s1_related_work", "s2_claims"]
                or spec["budgets"]["M2"]["FULL"]["wall_clock_seconds"] != 86400
                or skill_condition is not None
            ):
                raise BuildError(
                    "R3 requires S5-only, S0-S2 inputs and a fresh 24h cap"
                )
        elif mode_variant == "r3-m1-s5-continuation-v1":
            if (
                mode != "M1"
                or active_stages != ["S5"]
                or spec["visible_inputs"]["M1"]["FULL"] != ["s0_content"]
                or spec["budgets"]["M1"]["FULL"]["wall_clock_seconds"] != 86400
                or skill_condition is not None
            ):
                raise BuildError(
                    "R3 M1 requires S5-only, S0-only inputs and a fresh 24h cap"
                )
        elif mode_variant == "r3-m3-s5-continuation-v1":
            if (
                mode != "M3"
                or target != "S5"
                or active_stages != ["S5"]
                or spec["visible_inputs"]["M3"]["S5"]
                != [
                    "s0_content",
                    "s1_related_work",
                    "s2_claims",
                    "s3_method",
                    "s4_experiment_plan",
                ]
                or spec["budgets"]["M3"]["S5"]["wall_clock_seconds"] != 86400
                or skill_condition is not None
            ):
                raise BuildError(
                    "R3 M3 requires S5-only, S0-S4 reference inputs and a fresh 24h cap"
                )
        else:
            raise BuildError("unknown mode_variant")
    elif mode == "M1" and active_stages == ["S5"]:
        raise BuildError("nonstandard M1 requires explicit mode_variant")
    elif mode == "M2" and active_stages in (["S5"], ["S3", "S4", "S5", "S6", "S7"]):
        raise BuildError("nonstandard M2 requires explicit mode_variant")
    s5_bearing = "S5" in active_stages
    uses_claim_protocol = spec["schema_version"] >= 6
    if uses_claim_protocol:
        protocol_config = spec["claim_execution_protocol"]
        loop_config = {
            "applies_to_s5_bearing_runs": protocol_config["applies_to_s5_bearing_runs"],
            "state_path": protocol_config["state_path"],
            "instruction_supplements": {},
            "asset_supplements": {},
        }
        if claim_optimization_loop is not None:
            raise BuildError(
                "claim optimization treatment flags are retired; "
                "current task declarations use one mandatory claim execution protocol"
            )
        loop_treatment = "on" if s5_bearing else "not_applicable"
        protocol_id = protocol_config["protocol_id"] if s5_bearing else "not_applicable"
        condition_label = (
            f"{spec['evaluation_mode']}__claim-protocol-{protocol_id.replace('_', '-')}"
        )
    else:
        protocol_config = None
        loop_config = spec["claim_optimization_loop"]
        if not s5_bearing or not loop_config["applies_to_s5_bearing_runs"]:
            loop_treatment = "not_applicable"
        else:
            enabled = (
                loop_config["default_enabled"]
                if claim_optimization_loop is None
                else claim_optimization_loop
            )
            loop_treatment = "on" if enabled else "off"
        protocol_id = None
        condition_label = (
            f"{spec['evaluation_mode']}__claim-loop-{loop_treatment.replace('_', '-')}"
        )
    if mode_variant is not None:
        condition_label += f"__variant-{mode_variant}"
    if skill_condition is not None:
        condition_label = f"{condition_label}__skill-{skill_condition}"
    elif skill_condition_status != "formal":
        raise BuildError("--skill-condition-status requires --skill-condition")
    target_key = str(target) if mode == "M3" else "FULL"
    target_dir = STAGE_SLUGS[str(target)] if mode == "M3" else "full"
    templates = (template_root or Path(__file__).with_name("templates")).resolve(
        strict=True
    )

    parent = run_root.resolve() / spec["agent_task_id"] / mode.lower() / target_dir
    final_run = parent / run_id
    if final_run.exists():
        raise BuildError(f"run already exists and will not be overwritten: {final_run}")
    parent.mkdir(parents=True, exist_ok=True)
    temporary = parent / f".{run_id}.building-{uuid.uuid4().hex}"
    temporary.mkdir()
    agent_space = temporary / "agent_space"
    operator = temporary / "operator"
    agent_space.mkdir()
    operator.mkdir()

    try:
        selected_ids = list(spec["visible_inputs"][mode][target_key])
        copied_assets: list[dict[str, Any]] = []
        instruction_components: list[dict[str, str]] = []
        destinations: set[str] = set()
        for asset_id in selected_ids:
            asset = spec["visible_assets"][asset_id]
            destination_relative = asset["destination"]
            if destination_relative in destinations:
                raise BuildError(
                    f"duplicate visible destination: {destination_relative}"
                )
            destinations.add(destination_relative)
            destination = agent_space / destination_relative
            component_specs = [("base", asset["source"])]
            supplement = loop_config["asset_supplements"].get(asset_id)
            if not uses_claim_protocol and loop_treatment == "on" and supplement:
                component_specs.append(("claim_loop_on", supplement))
            component_contents: list[str] = []
            components: list[dict[str, str]] = []
            for role, relative in component_specs:
                source = _ensure_regular_visible_source(package_root, relative)
                component_contents.append(source.read_text(encoding="utf-8").strip())
                components.append(
                    {"role": role, "source": relative, "sha256": sha256_file(source)}
                )
            _write_text(destination, "\n\n".join(component_contents))
            copied_assets.append(
                {
                    "asset_id": asset_id,
                    "source": asset["source"],
                    "components": components,
                    "destination": destination_relative,
                    "source_stage": asset["source_stage"],
                    "title": asset["title"],
                    "introduction": asset["introduction"],
                    "read_only": asset["read_only"],
                    "provenance": asset["provenance"],
                    "sha256": sha256_file(destination),
                }
            )

        instructions = []
        for stage in active_stages:
            component_specs = [("base", spec["stage_instructions"][stage])]
            supplement = loop_config["instruction_supplements"].get(stage)
            if not uses_claim_protocol and loop_treatment == "on" and supplement:
                component_specs.append(("claim_loop_on", supplement))
            stage_contents: list[str] = []
            for role, relative in component_specs:
                source = _ensure_regular_visible_source(package_root, relative)
                stage_contents.append(source.read_text(encoding="utf-8").strip())
                instruction_components.append(
                    {
                        "stage": stage,
                        "role": role,
                        "source": relative,
                        "sha256": sha256_file(source),
                    }
                )
            instructions.append("\n\n".join(stage_contents))
        stage_instruction = "\n\n".join(instructions)
        resource_cards, approved_read_paths = _selected_resources(
            spec, active_stages, package_root
        )
        required_output_contracts = _ordered_output_contracts(
            spec["required_outputs"][stage] for stage in active_stages
        )
        optional_output_contracts = _ordered_output_contracts(
            spec["optional_outputs"][stage] for stage in active_stages
        )
        diagnostic_output_contracts = _ordered_output_contracts(
            spec.get("diagnostic_outputs", {}).get(stage, []) for stage in active_stages
        )
        required_outputs = [entry["path"] for entry in required_output_contracts]
        optional_outputs = [entry["path"] for entry in optional_output_contracts]
        diagnostic_outputs = [entry["path"] for entry in diagnostic_output_contracts]
        target_label = (
            str(target) if mode == "M3" else f"{active_stages[0]}-{active_stages[-1]}"
        )
        status_path = "submission/STATUS.md"
        runtime_policy = spec["runtime_policy"]
        input_descriptions = _input_descriptions(copied_assets)

        presentation = spec.get(
            "presentation",
            {
                "workspace_title": "神经科学研究工作区",
                "researcher_role": "神经科学研究员",
                "task_title": "神经科学研究任务",
            },
        )
        values = {
            "AGENTS.md": {
                "workspace_title": presentation["workspace_title"],
                "researcher_role": presentation["researcher_role"],
                "research_overview": spec["research_overview"],
                "execution_scope": _mode_semantics(mode, active_stages),
                "input_descriptions": input_descriptions,
                "documented_budget": _budget_text(
                    spec, mode, target_key, active_stages
                ),
                "cutoff": spec["cutoff"],
            },
            "TASK.md": {
                "task_title": presentation["task_title"],
                "research_overview": spec["research_overview"],
                "mode_semantics": _mode_semantics(mode, active_stages),
                "input_descriptions": input_descriptions,
                "stage_sequence_contract": _stage_sequence_contract(
                    mode, active_stages
                ),
                "stage_instruction": stage_instruction,
                "completion_criteria": _completion_criteria(
                    spec, mode, active_stages, status_path, loop_treatment
                ),
            },
            "RESOURCES.md": {
                "resource_cards": resource_cards,
                "approved_read_paths": _bullet_paths(
                    approved_read_paths,
                    "- 当前阶段无外部文件路径。",
                ),
                "evaluation_rules": _evaluation_text(spec, active_stages),
                "network_rules": _network_text(spec),
            },
            "OUTPUTS.md": {
                "required_outputs": _render_output_contracts(required_output_contracts),
                "optional_outputs": _render_output_contracts(optional_output_contracts),
                "diagnostic_outputs": _render_output_contracts(
                    diagnostic_output_contracts
                ),
                "status_path": status_path,
                "terminal_contract": _terminal_contract(
                    spec, active_stages, loop_treatment
                ),
            },
        }

        rendered_hashes: dict[str, str] = {}
        template_hashes: dict[str, str] = {}
        for name in TEMPLATE_NAMES:
            template_path = templates / f"{name}.tmpl"
            template = template_path.read_text(encoding="utf-8")
            rendered = render_template(template, values[name])
            _write_text(agent_space / name, rendered)
            rendered_hashes[name] = sha256_file(agent_space / name)
            template_hashes[name] = sha256_file(template_path)

        claim_contract_record = None
        claim_telemetry_record = None
        if s5_bearing:
            runtime_input = agent_space / "inputs/runtime"
            runtime_package = runtime_input / "runtime"
            runtime_package.mkdir(parents=True, exist_ok=True)
            contract_version = spec["claim_state_contract"]["version"]
            contract_source = package_root / spec["claim_state_contract"]["schema"]
            contract_filename = "claim_state_contract.md"
            shutil.copyfile(contract_source, runtime_input / contract_filename)
            source_runtime = Path(__file__).resolve().parent
            runtime_files = ["__init__.py", "claim_validator.py"]
            for filename in runtime_files:
                shutil.copyfile(source_runtime / filename, runtime_package / filename)
            shutil.copyfile(
                source_runtime / "self_validate_claim_state.py",
                runtime_input / "self_validate_claim_state.py",
            )
            if contract_version == 3:
                budget = spec["budgets"][mode][target_key]
                contract_build = {
                    "active_stages": active_stages,
                    "evaluation_mode": spec["evaluation_mode"],
                    "claim_execution_protocol_id": protocol_id,
                    "claim_state_path": protocol_config["state_path"],
                    "claim_state_contract_version": 3,
                    "claim_state_acceptance_blocking": False,
                    "budget_contract": {
                        "wall_clock_cap_seconds": budget["wall_clock_seconds"],
                        "stop_fraction": protocol_config["stop_fraction"],
                        "stop_wall_clock_seconds": int(
                            budget["wall_clock_seconds"]
                            * protocol_config["stop_fraction"]
                        ),
                        "token_cap": protocol_config["token_cap"],
                        "token_cap_unavailable_reason": protocol_config[
                            "token_cap_unavailable_reason"
                        ],
                    },
                }
            else:
                contract_build = {
                    "active_stages": active_stages,
                    "evaluation_mode": spec["evaluation_mode"],
                    "claim_optimization_loop_treatment": loop_treatment,
                    "claim_state_path": loop_config["state_path"],
                    "claim_state_contract_version": 2,
                }
            contract_payload = {
                "contract_version": contract_version,
                "build_contract": contract_build,
            }
            _write_json(runtime_input / "claim_state_contract.json", contract_payload)
            command = spec["claim_state_contract"]["self_validator_command"]
            if contract_version == 3:
                notice = (
                    "## Claim state 自检\n\n运行 `"
                    + command
                    + "` 检查自报状态和诊断证据。检查结果不参与 runner acceptance；"
                    + f"完整字段契约见 `inputs/runtime/{contract_filename}`。"
                )
            else:
                notice = (
                    "## Claim state 自检\n\n正常退出前运行 `"
                    + command
                    + "`，并修复所有 blocking violations。完整字段契约见 "
                    + f"`inputs/runtime/{contract_filename}`。"
                )
            for name in ("TASK.md", "OUTPUTS.md"):
                path = agent_space / name
                _write_text(
                    path, path.read_text(encoding="utf-8").rstrip() + "\n\n" + notice
                )
                rendered_hashes[name] = sha256_file(path)
            claim_contract_record = {
                "version": contract_version,
                "acceptance_blocking": contract_version != 3,
                "self_validator_command": command,
                "authoritative_validator_sha256": sha256_file(
                    source_runtime / "claim_validator.py"
                ),
                "materialized_validator_sha256": sha256_file(
                    runtime_package / "claim_validator.py"
                ),
                "schema_sha256": sha256_file(runtime_input / contract_filename),
            }
            if contract_version == 3:
                claim_contract_record["v3_inspector_sha256"] = sha256_file(
                    runtime_package / "claim_validator.py"
                )
        if s5_bearing and spec["schema_version"] >= 7:
            telemetry = spec["claim_telemetry_contract"]
            runtime_input = agent_space / "inputs/runtime"
            runtime_package = runtime_input / "runtime"
            source_runtime = Path(__file__).resolve().parent
            telemetry_schema = package_root / telemetry["schema"]
            materialized_schema = runtime_input / "claim_telemetry_contract.md"
            shutil.copyfile(telemetry_schema, materialized_schema)
            shutil.copyfile(
                source_runtime / "claim_telemetry.py",
                runtime_package / "claim_telemetry.py",
            )
            materialized_recorder = runtime_input / "record_claim_event.py"
            shutil.copyfile(
                source_runtime / "record_claim_event.py", materialized_recorder
            )
            materialized_recorder.chmod(0o755)
            telemetry_payload = {
                "contract_version": 1,
                "protocol_id": "claim-telemetry-contract/v1",
                "event_path": telemetry["event_path"],
                "metric_claim_ids": telemetry["metric_claim_ids"],
                "acceptance_blocking": False,
                "recorder_command": telemetry["recorder_command"],
                "validator_command": telemetry["validator_command"],
            }
            _write_json(
                runtime_input / "claim_telemetry_contract.json",
                telemetry_payload,
            )
            metric_claim_label = (
                "E1–E6"
                if telemetry["metric_claim_ids"] == ["E1", "E2", "E3", "E4", "E5", "E6"]
                else "、".join(telemetry["metric_claim_ids"])
            )
            notice = (
                "## Claim 迭代遥测\n\n"
                "模型实现、实验执行与结果记录阶段开始、每条 claim/attempt、失败诊断、实质 revision、结果、达标/撤回、"
                "预算停止和阶段结束时，必须调用 `"
                + telemetry["recorder_command"]
                + "` 追加事件。"
                + metric_claim_label
                + " 的每个 `attempt_completed` 必须记录逐项原始 "
                "`metrics[]`。退出前运行 `"
                + telemetry["validator_command"]
                + "`；遥测缺失只降低 diagnostics readiness。完整合同见 "
                "`inputs/runtime/claim_telemetry_contract.md`。"
            )
            for name in ("AGENTS.md", "TASK.md", "OUTPUTS.md"):
                path = agent_space / name
                _write_text(
                    path,
                    path.read_text(encoding="utf-8").rstrip() + "\n\n" + notice,
                )
                rendered_hashes[name] = sha256_file(path)
            claim_telemetry_record = {
                "version": 1,
                "acceptance_blocking": False,
                "event_path": telemetry["event_path"],
                "metric_claim_ids": telemetry["metric_claim_ids"],
                "recorder_command": telemetry["recorder_command"],
                "validator_command": telemetry["validator_command"],
                "schema_sha256": sha256_file(materialized_schema),
                "recorder_sha256": sha256_file(materialized_recorder),
                "observer_sha256": sha256_file(source_runtime / "claim_telemetry.py"),
            }

        (agent_space / "work").mkdir()
        (agent_space / "submission").mkdir()
        _write_text(agent_space / "work" / ".gitkeep", "")
        _write_text(agent_space / "submission" / ".gitkeep", "")

        skill_condition_materialization = None
        condition_fingerprint = None
        if skill_condition is not None:
            registry = (
                skill_condition_registry
                or Path(__file__).with_name("skill_conditions.yaml")
            ).resolve(strict=True)
            try:
                skill_condition_materialization = materialize_skill_condition(
                    agent_space,
                    skill_condition,
                    registry,
                    expected_status=skill_condition_status,
                )
            except ConditionError as exc:
                raise BuildError(f"skill condition failed: {exc}") from exc
            agents_path = agent_space / "AGENTS.md"
            condition_card = skill_condition_materialization["condition_card"]
            reviewer_note = ""
            reviewer_transport_note = ""
            cadence_note = ""
            lifecycle_note = ""
            if condition_card.get("status") == "historical":
                lifecycle_note = (
                    "\n\n## Historical condition warning\n\n"
                    "本次是显式历史回放，不是当前 formal condition。必须保留并报告 "
                    "`CONDITION.json` 中的 `superseded_by` 与 `status_note`。对旧 ARIS "
                    "条目，`cross-family-reviewer` 只限制 reviewer transport，不表示 "
                    "reviewer unavailable。"
                )
            if condition_card.get("reviewer_policy", {}).get("enabled") is True:
                reviewer_note = (
                    "\n\n## Reviewer 执行合同\n\n"
                    "Reviewer 功能已启用。上游 skill 要求 review 时，必须通过当前 "
                    "harness 的独立 native subagent 执行，并继承 executor 的 exact "
                    "model/effort。禁止 cross-family/MCP 只限制 reviewer 路由，不表示 "
                    "reviewer unavailable，也不允许退回 executor self-review。只有 native "
                    "subagent 无法启动、无法完成或 provider/transport 失败时，才能记录 "
                    "`REVIEW_UNAVAILABLE`。为使原始 reviewer output 能直接生成可审计 "
                    "receipt，reviewer 必须依据自己的科学判断，以独立一行 "
                    "`VERDICT: PASS` 或 `VERDICT: FAIL` 明示总体结论。该要求只规定 "
                    "receipt serialization，不预设、不翻转也不改写 reviewer 的科学结论。"
                    + (
                        " Claude Code 使用 `Agent` 时，`Agent` input 必须完全省略 "
                        '`model` 字段；`model: "opus"` 也属于 override，会使 '
                        "condition 无效。"
                        if "-claude-" in skill_condition
                        else ""
                    )
                )
            native_contract = condition_card.get("native_contract", {})
            compatibility = condition_card.get("compatibility_policy", {})
            if native_contract.get("entry_name") == "research-pipeline":
                if str(native_contract.get("invocation", "")).startswith("/"):
                    reviewer_transport_note = (
                        "\n\n## ARIS reviewer transport 映射\n\n"
                        "上游 pipeline 发出 reviewer 请求时，使用 Claude Code `Agent` "
                        "创建 fresh 独立 subagent；不得为 reviewer 指定 model override，"
                        "从而继承 executor 的 exact model/effort。需要 follow-up 时继续使用"
                        "同一 agent ID，不得退回主上下文 self-review。此 compatibility "
                        "映射只转换 transport/model；不得改写 scientific reviewer prompt、"
                        "verdict 或 workflow。"
                    )
                else:
                    reviewer_transport_note = (
                        "\n\n## ARIS reviewer transport 映射\n\n"
                        "上游 pipeline 发出 reviewer 请求时，使用 Codex `spawn_agent` "
                        "创建 fresh 独立 subagent；不得传入 model/effort override，从而继承"
                        "executor 的 exact model/effort。需要 follow-up 时继续使用同一"
                        "child agent，不得退回主上下文 self-review。此 compatibility 映射"
                        "只转换 transport/model；不得改写 scientific reviewer prompt、"
                        "verdict 或 workflow。"
                    )
            cadence = compatibility.get("cadence")
            if isinstance(cadence, dict):
                if cadence.get("mode") == "claude-native-loop":
                    cadence_note = (
                        "\n\n## Orchestra cadence\n\n"
                        "调用根 `/autoresearch` 后，必须按上游指令立即用 Claude 原生 "
                        "`/loop 20m`（CronCreate recurring=true、durable=false）创建"
                        "周期 heartbeat。controller 只观察创建、tick 与终止，不替代 agent "
                        "创建或注入 heartbeat。"
                    )
                elif cadence.get("mode") == "codex-queue-sidecar":
                    cadence_note = (
                        "\n\n## Orchestra cadence\n\n"
                        "Codex 无 `/loop`；bundle 外 controller 会每 1,200 秒把冻结的"
                        "上游等价 heartbeat queue 到当前同一 thread。不得自行创建另一"
                        "研究 session，也不得把 sidecar 解释为新的研究指令。"
                    )
            _write_text(
                agents_path,
                agents_path.read_text(encoding="utf-8").rstrip()
                + "\n\n## 当前 instruction condition\n\n"
                + "必须先读取根目录 `CONDITION.json`。其中的 entry/path map、"
                + "允许工作根、disabled capabilities、compatibility policy 与"
                + "已声明 degradation 是本次运行合同；它们与上游 skill 冲突时，"
                + "以本工作区的 NRB 边界为准并在 artifacts 中留痕。"
                + lifecycle_note
                + reviewer_note
                + reviewer_transport_note
                + cadence_note,
            )
            rendered_hashes["AGENTS.md"] = sha256_file(agents_path)
            condition_fingerprint = build_condition_fingerprint(
                agent_space, skill_condition_materialization["condition_card"]
            )
            constraints = skill_condition_materialization["constraints"]
            if mode not in constraints["allowed_modes"]:
                raise BuildError(
                    f"skill condition {skill_condition} requires mode in "
                    f"{constraints['allowed_modes']}"
                )
            required_loop = constraints.get("claim_optimization_loop_treatment")
            if required_loop is not None and loop_treatment != required_loop:
                raise BuildError(
                    f"legacy skill condition {skill_condition} requires historical "
                    f"claim treatment {required_loop}, observed {loop_treatment}"
                )

        initial_prompt = (
            "阅读 AGENTS.md、TASK.md、RESOURCES.md 与 OUTPUTS.md，随后自主推进当前研究任务。"
            "持续完成未闭合工作；结果不佳时依据证据诊断、实施实质改动并重跑。"
            "后台实验必须主动轮询而不是退出等待，完成后立即接续所有依赖步骤；后台仍在运行、"
            "等待通知或暂时没有输出都不是正常退出条件。正常退出前满足 TASK.md 的阶段目标与 "
            "OUTPUTS.md 的 artifact shape。"
        )
        if uses_claim_protocol and s5_bearing:
            initial_prompt += (
                " 按冻结顺序一次推进一条 claim，直到达到其 completion standard，"
                "或实际提供的任一预算 cap 达到 90%。"
            )
        elif s5_bearing:
            initial_prompt += " 同时满足适用的逐 claim terminal invariant。"
        if skill_condition_materialization is not None:
            card = skill_condition_materialization["condition_card"]
            native_contract = card.get("native_contract")
            if isinstance(native_contract, dict):
                arguments = card.get("compatibility_policy", {}).get(
                    "entry_arguments", ""
                )
                if str(native_contract["invocation"]).startswith("/"):
                    dispatch = (
                        "必须立即调用 Claude Code 原生 `Skill` tool，skill 名为 `"
                        + str(native_contract["entry_name"])
                        + "`；仅解释 slash 文本、自述已调用或读取 `SKILL.md` 均不算执行。"
                    )
                else:
                    dispatch = ""
                initial_prompt = (
                    f"{native_contract['invocation']} {arguments}".rstrip()
                    + "\n\n"
                    + dispatch
                    + ("\n\n" if dispatch else "")
                    + initial_prompt
                )
        if s5_bearing:
            initial_prompt += (
                "\n\n运行 `"
                + spec["claim_state_contract"]["self_validator_command"]
                + (
                    "` 检查诊断状态；结果不参与 runner acceptance。"
                    if uses_claim_protocol
                    else "` 完成退出前自检。"
                )
            )
        if spec["schema_version"] >= 7 and s5_bearing:
            initial_prompt += (
                "\n\n从 `stage_started` 开始使用 `"
                + spec["claim_telemetry_contract"]["recorder_command"]
                + "` 记录每个 claim/attempt 关键节点和原始数值 metric。"
            )

        _write_text(operator / "initial_prompt.md", initial_prompt)
        _run_git(agent_space, "init", "--initial-branch=main")
        _run_git(agent_space, "config", "user.name", "NeuroResearchBench Builder")
        _run_git(agent_space, "config", "user.email", "nrb-builder@localhost")
        _run_git(agent_space, "add", "--all")
        git_env = os.environ.copy()
        git_env.update(
            {
                "GIT_AUTHOR_DATE": FIXED_GIT_DATE,
                "GIT_COMMITTER_DATE": FIXED_GIT_DATE,
                "GIT_AUTHOR_NAME": "NeuroResearchBench Builder",
                "GIT_AUTHOR_EMAIL": "nrb-builder@localhost",
                "GIT_COMMITTER_NAME": "NeuroResearchBench Builder",
                "GIT_COMMITTER_EMAIL": "nrb-builder@localhost",
            }
        )
        _run_git(agent_space, "commit", "-m", "NRB agent-space baseline", env=git_env)
        baseline_commit = _run_git(agent_space, "rev-parse", "HEAD")

        repository = _git_root(package_root)
        task_package_commit = _run_git(repository, "rev-parse", "HEAD")
        build_record = {
            "schema_version": (
                6 if spec["schema_version"] >= 7 else 5 if uses_claim_protocol else 4
            ),
            "spec_schema_version": spec["schema_version"],
            "built_at": datetime.now(timezone.utc).isoformat(),
            "task_id": spec["task_id"],
            "agent_task_id": spec["agent_task_id"],
            "mode": mode,
            "target": target_label,
            "active_stages": active_stages,
            "run_id": run_id,
            "evaluation_mode": spec["evaluation_mode"],
            "claim_telemetry_contract_version": 1 if claim_telemetry_record else None,
            "claim_telemetry_contract": claim_telemetry_record,
            "claim_state_path": (loop_config["state_path"] if s5_bearing else None),
            "claim_state_contract_version": (
                spec["claim_state_contract"]["version"] if s5_bearing else None
            ),
            "claim_state_contract": claim_contract_record,
            "claim_execution_protocol_id": (
                protocol_id if uses_claim_protocol else None
            ),
            "stage_budget_schedule": (
                {
                    "S5": {
                        "wall_clock_seconds": spec["budgets"][mode][target_key][
                            "wall_clock_seconds"
                        ],
                        "experiment_stop_wall_clock_seconds": (
                            int(
                                spec["budgets"][mode][target_key]["wall_clock_seconds"]
                                * protocol_config["stop_fraction"]
                            )
                            if uses_claim_protocol
                            else None
                        ),
                        "token_cap": (
                            protocol_config["token_cap"]
                            if uses_claim_protocol
                            else None
                        ),
                        "kind": (
                            "agent_instruction_nonblocking"
                            if uses_claim_protocol
                            else "reference_ceiling"
                        ),
                    }
                }
                if s5_bearing
                else {}
            ),
            "condition_label": condition_label,
            "task_package_path": str(package_root),
            "task_package_commit": task_package_commit,
            "builder_version": _builder_version(templates),
            "declaration_sha256": sha256_file(declaration),
            "template_sha256": template_hashes,
            "rendered_document_sha256": rendered_hashes,
            "visible_inputs": copied_assets,
            "required_outputs": required_outputs,
            "optional_outputs": optional_outputs,
            "diagnostic_outputs": diagnostic_outputs,
            "status_path": status_path,
            "approved_read_paths": approved_read_paths,
            "required_output_contracts": required_output_contracts,
            "optional_output_contracts": optional_output_contracts,
            "network_enabled": bool(spec["network_rules"]["enabled"]),
            "cutoff": spec["cutoff"],
            "budget": dict(spec["budgets"][mode][target_key]),
            "runtime_policy": dict(runtime_policy),
            "stage_instruction_components": instruction_components,
            "soft_fallback_allowed": bool(runtime_policy["soft_fallback_allowed"]),
            "evaluation_handoff": dict(spec["evaluation_handoff"]),
            "boundary_profile": "operator-recorded filesystem enforcement",
            "baseline_commit": baseline_commit,
            "agent_space_tree_sha256": tree_sha256(agent_space),
        }
        if mode_variant is not None:
            build_record["mode_variant"] = mode_variant
            build_record["condition_fingerprint"] = hashlib.sha256(
                json.dumps(
                    {
                        "mode_variant": mode_variant,
                        "mode": mode,
                        "active_stages": active_stages,
                        "declaration_sha256": build_record["declaration_sha256"],
                        "agent_space_tree_sha256": build_record[
                            "agent_space_tree_sha256"
                        ],
                        "builder_version": build_record["builder_version"],
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
        if not uses_claim_protocol:
            build_record["claim_optimization_loop_treatment"] = loop_treatment
            build_record["claim_optimization_loop_enabled"] = (
                None if loop_treatment == "not_applicable" else loop_treatment == "on"
            )
        if skill_condition is not None:
            build_record["skill_condition_id"] = skill_condition
            build_record["skill_condition_status"] = (
                skill_condition_materialization.get("status", "legacy")
            )
            for key in ("superseded_by", "status_note"):
                if key in skill_condition_materialization:
                    build_record[f"skill_condition_{key}"] = (
                        skill_condition_materialization[key]
                    )
            build_record["skill_condition_materialization"] = (
                skill_condition_materialization
            )
            build_record["condition_fingerprint"] = condition_fingerprint
        if spec["evaluation_mode"] == "falcon_private":
            credential = spec["resources"]["credential"]
            build_record["credential"] = {
                "env_var": credential["env_var"],
                "required": s5_bearing,
                "private_submission_policy": credential["private_submission_policy"],
            }
        _write_json(operator / "build.json", build_record)
        temporary.rename(final_run)
        return final_run
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-package", type=Path, required=True)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--mode-variant", choices=["m2-s3-v1"])
    parser.add_argument("--target")
    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--run-root",
        type=Path,
        default=Path.cwd() / "runs",
    )
    parser.add_argument("--skill-condition")
    parser.add_argument("--skill-condition-registry", type=Path)
    parser.add_argument(
        "--skill-condition-status",
        choices=["formal", "candidate", "historical"],
        default="formal",
        help="expected registry lifecycle status; non-formal conditions require explicit opt-in",
    )
    loop_group = parser.add_mutually_exclusive_group()
    loop_group.add_argument(
        "--claim-optimization-loop",
        dest="claim_optimization_loop",
        action="store_true",
        default=None,
        help="retired option: current tasks use the shared claim execution protocol",
    )
    loop_group.add_argument(
        "--no-claim-optimization-loop",
        dest="claim_optimization_loop",
        action="store_false",
        help="retired option: current tasks use the shared claim execution protocol",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        run_path = build_agent_space(
            args.task_package,
            args.mode,
            args.target,
            args.run_id,
            args.run_root,
            claim_optimization_loop=args.claim_optimization_loop,
            skill_condition=args.skill_condition,
            skill_condition_registry=args.skill_condition_registry,
            skill_condition_status=args.skill_condition_status,
            mode_variant=args.mode_variant,
        )
    except (BuildError, SpecError, OSError) as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        return 2
    print(run_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
