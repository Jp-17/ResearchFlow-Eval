"""Check response scope and native PDF access for resumed requests without changing scientific judgments."""

import json
import re
from pathlib import Path

from .errors import JudgeError


def bind_response_contract(call, *, native_pdfs=None):
    manifest = call["request_manifest"]
    manifest["response_contract_version"] = "explicit-call-scope-v1"
    if call["call_id"] != "S5-claims-diagnostics-v6":
        expected = call["expected_item_ids"]
        manifest["response_contract"] = {
            "stage_id": call["stage_id"],
            "expected_item_ids": expected,
            "exact_leaf_count": len(expected),
            "each_id_exactly_once": True,
            "required_fields": call["schema"]["required"],
            "required_leaf_fields": call["schema"]["properties"]["leaves"]["items"][
                "required"
            ],
            "instruction": "只返回本调用列出的评分项，不因完整 rubric 还包含其他项目而增加输出。",
        }
        if call["call_id"] == "S5-standard":
            manifest["response_contract"]["instruction"] += (
                "本次仅负责 module_development 与 code_execution 的17项；"
                "另外20项由独立 claims/diagnostics 判断生成，不得返回 S5-RES-* 或 S5-COMP-*。"
            )
        call["schema"]["properties"]["leaves"].update(
            minItems=len(expected), maxItems=len(expected)
        )
    if native_pdfs is not None:
        manifest["native_pdf_read_contract"] = {
            "instruction": "读取原 PDF 必须显式传 Read.pages，每批不超过20页，逐批读取全部相关页。"
            "禁止省略 pages；document omitted 或缺少图像属于 evaluation_error。",
            "files": [
                {"path": p, "page_count": len(pages)}
                for p, pages in native_pdfs.items()
            ],
            "require_all_pages": call["call_id"] == "S7-ICLR",
        }


def validate_native_pdf_events(events, contract, transport_rows):
    """Verify tool arguments, image results, and dispatch records without treating document blocks as images."""
    results = {e["tool_use_id"]: e for e in events if e.get("type") == "tool_result"}
    covered = {}
    image_reads = 0
    for event in events:
        if event.get("type") != "tool_use" or event.get("name") not in (
            "Read",
            "NRBBuiltinRead",
        ):
            continue
        args = event.get("input", {})
        path = args.get("file_path", "")
        if Path(path).suffix.lower() != ".pdf":
            continue
        pages = args.get("pages")
        if not isinstance(pages, str) or not re.fullmatch(
            r"[1-9]\d*(?:-[1-9]\d*)?", pages
        ):
            raise JudgeError("PDF reader error: explicit pages required")
        ends = [int(x) for x in pages.split("-")]
        start, end = ends[0], ends[-1]
        if end < start or end - start >= 20:
            raise JudgeError("PDF reader error: invalid page range")
        result = results.get(event["id"], {})
        content = result.get("content", [])
        images = (
            [x for x in content if isinstance(x, dict) and x.get("type") == "image"]
            if isinstance(content, list)
            else []
        )
        if (
            result.get("is_error")
            or "document omitted" in json.dumps(content).lower()
            or len(images) < end - start + 1
        ):
            raise JudgeError(
                "PDF reader error: missing page images or omitted document"
            )
        covered.setdefault(path, set()).update(range(start, end + 1))
        image_reads += len(images)
    if contract.get("require_all_pages"):
        for row in contract["files"]:
            if covered.get(row["path"], set()) != set(range(1, row["page_count"] + 1)):
                raise JudgeError(
                    "PDF reader error: incomplete required PDF page coverage"
                )
    if image_reads and not any(
        r.get("event") == "request" and r.get("image_blocks", 0) >= image_reads
        for r in transport_rows
    ):
        raise JudgeError("PDF reader error: no image forwarding evidence")
    return {
        "pdf_files_read": len(covered),
        "page_images": image_reads,
        "verified": True,
    }


def check_native_pdf_transport(directory, manifest):
    contract = manifest.get("native_pdf_read_contract")
    if contract is None:
        return None
    directory = Path(directory)

    def rows(name):
        p = directory / name
        return (
            [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
            if p.exists()
            else []
        )

    return validate_native_pdf_events(
        rows("tool-events.jsonl"), contract, rows("tool-transport.jsonl")
    )
