"""Project the frozen JSON Schema 2020-12 contract into the Claude CLI dialect without losing constraints."""

from copy import deepcopy
from typing import Any

from .errors import ContractError


def claude_cli_schema(value: Any) -> Any:
    if isinstance(value, list):
        return [claude_cli_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    source = deepcopy(value)
    # Length N with each of N distinct claims present at least once implies exactly one of each.
    clauses = source.get("allOf", [])
    if source.get("type") == "array" and any(
        "minContains" in c or "maxContains" in c for c in clauses
    ):
        identifiers = []
        for c in clauses:
            expected = {"contains", "minContains", "maxContains"}
            if set(c) != expected or c["minContains"] != 1 or c["maxContains"] != 1:
                raise ContractError("unsupported contains cardinality for Claude CLI")
            inner = c["contains"]
            if (
                set(inner) != {"type", "properties", "required"}
                or inner["type"] != "object"
                or inner["required"] != ["claim_id"]
                or set(inner["properties"]) != {"claim_id"}
                or set(inner["properties"]["claim_id"]) != {"const"}
            ):
                raise ContractError("unsupported contains discriminator for Claude CLI")
            identifiers.append(inner["properties"]["claim_id"]["const"])
        if (
            source.get("minItems") != len(clauses)
            or source.get("maxItems") != len(clauses)
            or len(set(identifiers)) != len(clauses)
        ):
            raise ContractError("cannot preserve contains uniqueness in Claude CLI")
        source["allOf"] = [{"contains": c["contains"]} for c in clauses]
    if "minContains" in source or "maxContains" in source:
        raise ContractError("untranslated contains cardinality")
    return {
        key: claude_cli_schema(item)
        for key, item in source.items()
        if key not in {"$schema", "$id"}
    }
