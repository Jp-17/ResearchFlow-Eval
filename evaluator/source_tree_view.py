"""Versioned source-tree evidence presentation; legacy indexed views stay intact."""

from __future__ import annotations

import json
from pathlib import Path

from .errors import ContractError
from .exact_view import copy_evidence
from .hashing import sha256_file, sha256_json

LAYOUT = "source_tree_v1"
TOOLS = ["Read", "Glob", "Grep"]


def presentation(files, *, working_directory="/tmp", tool_transport=None):
    if tool_transport is not None:
        from .claude_tool_transport import validate_contract

        validate_contract(tool_transport)
    rows = []
    for row in files:
        p = Path(row["path"])
        if not p.is_absolute() or ".." in p.parts:
            raise ContractError("source tree requires canonical absolute paths")
        rows.append(
            {
                "source_path": str(p),
                "relative_path": "rootfs/" + str(p).lstrip("/"),
                "size_bytes": row["size_bytes"],
                "sha256": row["sha256"],
            }
        )
    return {
        "layout": LAYOUT,
        "tools": TOOLS,
        "working_directory": working_directory,
        "pdf_presentation": "original_pdf",
        "files": rows,
        "mapping_sha256": sha256_json(rows),
        **({"tool_transport": tool_transport} if tool_transport is not None else {}),
    }


def validate_presentation(spec, files):
    expected = presentation(
        files,
        working_directory=spec["working_directory"],
        tool_transport=spec.get("tool_transport"),
    )
    if spec != expected or not Path(spec["working_directory"]).is_absolute():
        raise ContractError("source tree presentation contract drift")


def build_view(request, view):
    spec = request["evidence_presentation"]
    validate_presentation(spec, request["exact_input_files"])
    view = Path(view).resolve()
    rootfs = view / "rootfs"
    rootfs.mkdir(parents=True, exist_ok=True)
    records = []
    for row in spec["files"]:
        source = Path(row["source_path"])
        if source.is_symlink() or source.resolve() != source or not source.is_file():
            raise ContractError("source tree symlink/non-canonical source")
        if (
            source.stat().st_size != row["size_bytes"]
            or sha256_file(source) != row["sha256"]
        ):
            raise ContractError("source tree evidence hash/size drift")
        target = view / row["relative_path"]
        if any(p.is_symlink() for p in [target, *target.parents]):
            raise ContractError("source tree destination symlink")
        copy_evidence(source, target)
        records.append({**row, "view_path": str(target)})
    expected = {Path(r["view_path"]) for r in records}
    map_path = rootfs / "approved-path-map.json"
    for p in rootfs.rglob("*"):
        if p.is_symlink() or (p.is_file() and p not in expected and p != map_path):
            raise ContractError("unapproved file in source tree")
    mapping_text = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    if map_path.exists() and map_path.read_text() != mapping_text:
        raise ContractError("source tree path map drift")
    if not map_path.exists():
        map_path.write_text(mapping_text)
        map_path.chmod(0o444)
    cwd = rootfs / spec["working_directory"].lstrip("/")
    cwd.mkdir(parents=True, exist_ok=True)
    sources = [Path(r["source_path"]) for r in records]

    def relocate(value):
        if isinstance(value, str) and value.startswith("/"):
            p = Path(value)
            if any(p == src or p in src.parents for src in sources):
                return str(rootfs / value.lstrip("/"))
        if isinstance(value, dict):
            return {k: relocate(v) for k, v in value.items()}
        if isinstance(value, list):
            return [relocate(v) for v in value]
        return value

    # Drop redundant inventories before relocation as well as before prompting:
    # directory metadata should not require quadratic traversal of every file.
    manifest = dict(request.get("manifest", {}))
    manifest.pop("scientific_input_files", None)
    manifest.pop("input_refs", None)
    manifest = relocate(manifest)
    manifest["exact_file_view"] = {
        "inventory_path": str(map_path),
        "file_count": len(records),
        "mapping_sha256": spec["mapping_sha256"],
    }
    manifest["path_mapping_file"] = str(map_path)
    manifest["path_mapping_policy"] = (
        "证据保留原目录层级和原始字节。文件中的原绝对路径请按 source_path→view_path 映射读取；"
        "相对路径以引用它的文件所在目录及明确的 submission/upstream 根目录解析。"
        "Glob/Grep 必须显式指定对应 submission/upstream/task 根目录为 path，不能依赖默认 /tmp 工作目录。"
        "可用 Glob/Grep 检索批准副本和路径映射；不得读取副本外的原路径。"
        "只有清单中的科学文件获批；文件夹入口不表示其他文件也已获批。"
    )
    return manifest, records, cwd, rootfs


def configure_command(command, request, view):
    """Keep restricted/safe-mode, expose exactly three read-only builtins."""
    if request.get("evidence_presentation", {}).get("layout") != LAYOUT:
        return
    for flag in ("--tools", "--allowedTools"):
        if flag in command:
            command[command.index(flag) + 1] = ",".join(TOOLS)
        else:
            command.extend([flag, ",".join(TOOLS)])
    if "--restricted" not in command:
        raise ContractError("source tree requires restricted file tools")
    command[command.index("--output-format") + 1] = "stream-json"
    command.append("--verbose")
    command.extend(
        ["--debug-file", str(Path(request["transport_directory"]) / "tool-debug.log")]
    )
