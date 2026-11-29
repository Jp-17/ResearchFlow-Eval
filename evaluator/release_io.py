from pathlib import Path

from datetime import datetime, timezone

import json

from evaluator.hashing import sha256_file


def read(p):
    return json.loads(Path(p).read_text())


def now():
    return datetime.now(timezone.utc).isoformat()


def write(p, value):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("x") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def ref(p, role="evidence"):
    p = Path(p).resolve(strict=True)
    return {
        "role": role,
        "path": str(p),
        "size_bytes": p.stat().st_size,
        "sha256": sha256_file(p),
    }


def retryable(exc):
    text = str(exc).lower()
    if any(
        s in text
        for s in [
            "reader error",
            "schema",
            "model",
            "effort",
            "hash",
            "inventory",
            "contract",
            "attestation",
        ]
    ):
        return False
    # Reject a corrupted provider conversation, then retry in a new session;
    # model, effort and scientific inputs remain unchanged.
    if ("api_error" in text or "api error" in text) and "400" in text:
        normalized = text.replace("`", "").replace("'", "").replace(chr(34), "")
        if "invalid signature" in normalized and "thinking" in normalized:
            return True
    return any(
        s in text
        for s in [
            "429",
            "timeout",
            "timed out",
            "connection",
            "provider",
            "before process start",
        ]
    )
