"""Packet-scoped stdio MCP reader; no arbitrary paths, execution or network tools."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any

from .hashing import sha256_file


class EvidenceReader:
    def __init__(self, manifest: dict[str, Any]):
        self.rows = {str(i): row for i, row in enumerate(manifest["files"])}
        self.pdfs = manifest.get("pdfs", {})
        self.accesses: list[dict[str, Any]] = []

    def path(self, file_id: str) -> Path:
        if file_id not in self.rows:
            raise ValueError("file_id is not in approved inventory")
        row = self.rows[file_id]
        p = Path(row["path"])
        if (
            p.is_symlink()
            or not p.is_file()
            or p.stat().st_size != row["size_bytes"]
            or sha256_file(p) != row["sha256"]
        ):
            raise ValueError("approved evidence changed or is unreadable")
        self.accesses.append({"file_id": file_id, "sha256": row["sha256"]})
        return p

    def call(self, name: str, args: dict[str, Any]) -> list[dict[str, Any]]:
        if name == "list_evidence":
            result = [{"file_id": i, **r} for i, r in self.rows.items()]
        elif name == "read_text":
            p = self.path(args["file_id"])
            start, count = args.get("start_line", 1), args.get("line_count", 200)
            if (
                type(start) is not int
                or type(count) is not int
                or start < 1
                or count < 1
            ):
                raise ValueError("invalid line range")
            count = min(count, 1000)
            lines = p.read_text(encoding="utf-8").splitlines()
            result = {
                "start_line": start,
                "total_lines": len(lines),
                "lines": lines[start - 1 : start - 1 + count],
                "next_line": start + count if start - 1 + count < len(lines) else None,
            }
        elif name == "search_text":
            query = args["query"]
            if not query:
                raise ValueError("empty query")
            p = self.path(args["file_id"])
            result = [
                {"line": i, "text": line}
                for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                if query in line
            ]
        elif name == "read_pdf_page":
            pdf = self.path(args["file_id"])
            page = args["page"]
            rows = self.pdfs.get(str(pdf), [])
            if not isinstance(page, int) or not 1 <= page <= len(rows):
                raise ValueError("page is outside the approved PDF")
            row = rows[page - 1]
            ids = [
                i
                for i, r in self.rows.items()
                if r["path"] == row["path"] and r["sha256"] == row["sha256"]
            ]
            if len(ids) != 1:
                raise ValueError("PDF derivative is not approved")
            p = self.path(ids[0])
            return [
                {
                    "type": "image",
                    "mimeType": "image/png",
                    "data": base64.b64encode(p.read_bytes()).decode(),
                }
            ]
        else:
            raise ValueError("tool is not allowed")
        return [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]


def tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "name": name,
        "description": description,
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


TOOLS = [
    tool("list_evidence", "List the exact approved files and IDs.", {}, []),
    tool(
        "read_text",
        "Read UTF-8 evidence by line range. At most 1000 lines are returned per page, even for larger requests. Continue at next_line until it is null.",
        {
            "file_id": {"type": "string"},
            "start_line": {"type": "integer", "minimum": 1},
            "line_count": {"type": "integer", "minimum": 1},
        },
        ["file_id"],
    ),
    tool(
        "search_text",
        "Literal search within one approved UTF-8 file.",
        {"file_id": {"type": "string"}, "query": {"type": "string"}},
        ["file_id", "query"],
    ),
    tool(
        "read_pdf_page",
        "View a complete numbered page of an approved PDF, including figures and tables.",
        {"file_id": {"type": "string"}, "page": {"type": "integer"}},
        ["file_id", "page"],
    ),
]


def main() -> None:
    reader = EvidenceReader(json.loads(Path(sys.argv[1]).read_text()))
    audit = Path(sys.argv[2])
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method = request["method"]
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": request.get("params", {}).get(
                        "protocolVersion", "2024-11-05"
                    ),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "nrb-exact-evidence", "version": "1"},
                }
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                params = request["params"]
                try:
                    result = {
                        "content": reader.call(
                            params["name"], params.get("arguments", {})
                        )
                    }
                except Exception as exc:
                    result = {
                        "content": [{"type": "text", "text": str(exc)}],
                        "isError": True,
                    }
                with audit.open("a") as stream:
                    stream.write(
                        json.dumps(
                            {
                                "tool": params["name"],
                                "arguments": params.get("arguments", {}),
                                "is_error": result.get("isError", False),
                                "accesses": reader.accesses,
                            }
                        )
                        + "\n"
                    )
                reader.accesses = []
            elif method in {
                "resources/list",
                "resources/templates/list",
                "prompts/list",
            }:
                result = {
                    {
                        "resources/list": "resources",
                        "resources/templates/list": "resourceTemplates",
                        "prompts/list": "prompts",
                    }[method]: []
                }
            elif method == "ping":
                result = {}
            else:
                raise ValueError("unsupported method")
            response = {"jsonrpc": "2.0", "id": request["id"], "result": result}
        except Exception as exc:
            response = {
                "jsonrpc": "2.0",
                "id": request["id"],
                "error": {"code": -32601, "message": str(exc)},
            }
        print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
