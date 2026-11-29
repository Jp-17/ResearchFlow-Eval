"""Preserve native file-tool parameters through compatible provider transports.

Only typed tool names change on the wire. The CLI still executes its restricted
Read/Glob/Grep; schemas, arguments, evidence and scientific instructions stay intact.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import secrets
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .errors import ContractError

CONTRACT = {
    "version": "native_file_tool_aliases_v1",
    "aliases": {name: "NRBBuiltin" + name for name in ("Read", "Glob", "Grep")},
}


def validate_contract(contract):
    if contract != CONTRACT:
        raise ContractError("unrecognized native file tool transport contract")


def _block(block, names):
    if isinstance(block, dict) and block.get("type") == "tool_use":
        if block.get("name") in names:
            block["name"] = names[block["name"]]


def count_image_blocks(value):
    if isinstance(value, list):
        return sum(count_image_blocks(x) for x in value)
    if isinstance(value, dict):
        return int(value.get("type") == "image") + sum(
            count_image_blocks(x) for x in value.values()
        )
    return 0


def adapt_request(payload):
    result = copy.deepcopy(payload)
    names = CONTRACT["aliases"]
    for tool in result.get("tools", []):
        if tool.get("name") in names.values():
            raise ContractError("wire tool alias collides with an existing tool")
        if tool.get("name") in names:
            tool["name"] = names[tool["name"]]
    choice = result.get("tool_choice", {})
    if choice.get("name") in names:
        choice["name"] = names[choice["name"]]
    for message in result.get("messages", []):
        content = message.get("content")
        if isinstance(content, list):
            for block in content:
                _block(block, names)
    return result


def adapt_response(payload):
    result = copy.deepcopy(payload)
    names = {v: k for k, v in CONTRACT["aliases"].items()}
    for block in result.get("content", []):
        _block(block, names)
    if "content_block" in result:
        _block(result["content_block"], names)
    if isinstance(result.get("message"), dict):
        for block in result["message"].get("content", []):
            _block(block, names)
    return result


@contextmanager
def transport_environment(contract, environment, directory):
    """Call-scoped authenticated loopback relay to the pinned provider.

    No headers, prompts, file contents or credentials enter the relay audit.
    The relay adds no retries, model calls or time limit.
    """
    if contract is None:
        yield environment
        return
    validate_contract(contract)
    if not environment or not environment.get("ANTHROPIC_BASE_URL"):
        raise ContractError("tool aliases require an explicit provider environment")
    base = environment["ANTHROPIC_BASE_URL"].rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ContractError("invalid pinned Claude provider endpoint")
    if not any(
        environment.get(k) for k in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")
    ):
        raise ContractError("tool aliases require existing Claude authentication")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    directory.chmod(0o700)
    audit_path = directory / "tool-transport.jsonl"
    if audit_path.exists():
        raise ContractError("tool transport audit already exists")
    token = secrets.token_hex(32)
    lock = threading.Lock()
    active = set()

    def audit(record):
        with lock, audit_path.open("a") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")

    audit(
        {
            "event": "start",
            "contract": contract,
            "upstream_origin": parsed.scheme + "://" + parsed.netloc,
            "retry_count": 0,
        }
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if not (
                hmac.compare_digest(
                    self.headers.get("Authorization", ""), "Bearer " + token
                )
                or hmac.compare_digest(self.headers.get("x-api-key", ""), token)
            ):
                self.send_error(403)
                return
            route = urllib.parse.urlsplit(self.path)
            if (
                route.scheme
                or route.netloc
                or route.path not in {"/v1/messages", "/v1/messages/count_tokens"}
            ):
                self.send_error(404)
                return
            upstream = None
            try:
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                payload = adapt_request(json.loads(raw))
                encoded = json.dumps(payload, ensure_ascii=False).encode()
                headers = {
                    k: v
                    for k, v in self.headers.items()
                    if k.lower()
                    not in {
                        "host",
                        "connection",
                        "content-length",
                        "authorization",
                        "x-api-key",
                        "accept-encoding",
                    }
                }
                headers["Accept-Encoding"] = "identity"
                if environment.get("ANTHROPIC_AUTH_TOKEN"):
                    headers["Authorization"] = (
                        "Bearer " + environment["ANTHROPIC_AUTH_TOKEN"]
                    )
                if environment.get("ANTHROPIC_API_KEY"):
                    headers["x-api-key"] = environment["ANTHROPIC_API_KEY"]
                audit(
                    {
                        "event": "request",
                        "image_blocks": count_image_blocks(payload.get("messages", [])),
                        "route": route.path,
                        "input_sha256": hashlib.sha256(raw).hexdigest(),
                        "wire_sha256": hashlib.sha256(encoded).hexdigest(),
                        "tool_names": [t.get("name") for t in payload.get("tools", [])],
                    }
                )
                request = urllib.request.Request(
                    base + self.path, data=encoded, headers=headers
                )
                try:
                    upstream = urllib.request.urlopen(request)
                except urllib.error.HTTPError as exc:
                    upstream = exc
                with lock:
                    active.add(upstream)
                self.send_response(upstream.status)
                content_type = upstream.headers.get("Content-Type", "application/json")
                self.send_header("Content-Type", content_type)
                for key in ("Retry-After", "request-id", "x-request-id"):
                    if upstream.headers.get(key):
                        self.send_header(key, upstream.headers[key])
                self.end_headers()
                if "text/event-stream" in content_type:
                    for line in upstream:
                        if line.startswith(b"data:") and line[5:].strip() not in {
                            b"",
                            b"[DONE]",
                        }:
                            event = adapt_response(json.loads(line[5:]))
                            line = (
                                b"data: "
                                + json.dumps(event, ensure_ascii=False).encode()
                                + b"\n"
                            )
                        self.wfile.write(line)
                        self.wfile.flush()
                else:
                    body = upstream.read()
                    try:
                        body = json.dumps(
                            adapt_response(json.loads(body)), ensure_ascii=False
                        ).encode()
                    except json.JSONDecodeError:
                        if upstream.status < 400:
                            raise ContractError(
                                "non-JSON provider response in tool transport"
                            )
                    self.wfile.write(body)
                audit({"event": "response", "status": upstream.status})
            except (BrokenPipeError, ConnectionResetError):
                audit({"event": "client_disconnected"})
            except Exception as exc:
                audit({"event": "error", "error_type": type(exc).__name__})
                if upstream is None:
                    self.send_error(
                        502, "Claude tool transport failed; see local audit"
                    )
            finally:
                if upstream is not None:
                    with lock:
                        active.discard(upstream)
                    upstream.close()
                self.close_connection = True

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
    )
    thread.start()
    child_environment = dict(environment)
    child_environment["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
    child_environment["ANTHROPIC_AUTH_TOKEN"] = token
    child_environment.pop("ANTHROPIC_API_KEY", None)
    for key in ("NO_PROXY", "no_proxy"):
        child_environment[key] = environment.get(key, "") + ",localhost,127.0.0.1"
    try:
        yield child_environment
    finally:
        server.shutdown()
        with lock:
            connections = list(active)
        for connection in connections:
            connection.close()
        server.server_close()
        thread.join()
        audit({"event": "closed"})
