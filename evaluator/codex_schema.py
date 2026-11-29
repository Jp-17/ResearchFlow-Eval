"""Wrap structured output for Codex and validate the full scientific schema after decoding."""

import json

import jsonschema


def transport_schema():
    # Preserve arbitrary coverage facts, conditional constraints, and contains cardinality in the original schema.
    # Keep open objects open and validate scientific constraints before accepting a response.
    return {
        "type": "object",
        "properties": {"payload_json": {"type": "string"}},
        "required": ["payload_json"],
        "additionalProperties": False,
    }


def instructions(schema):
    return (
        '返回传输封套 {"payload_json":"JSON 字符串"}。payload_json 解码后必须是完整评分对象，'
        "严格满足以下原始科学 schema；不得省略、重命名或合并任何字段、ID 或 claim。"
        "封套仅解决接口支持的 schema 方言差异，原始 schema 的全部约束仍有效。\n"
        "先完整构造内层评分对象，再将其序列化一次放入 payload_json；不要手工拼接键名与冒号。"
        "内层字符串中的双引号、反斜杠和换行必须按 JSON 转义；每个对象字段仅出现一次。"
        "提交前检查内外两层都是合法 JSON，评分项 ID 集合与本调用清单完全相同。\n"
        + json.dumps(schema, ensure_ascii=False)
        + "\n"
    )


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复 JSON 字段：{key}")
        result[key] = value
    return result


def decode_response(text, schema):
    envelope = json.loads(text, object_pairs_hook=_unique_object)
    jsonschema.validate(envelope, transport_schema())
    payload = json.loads(envelope["payload_json"], object_pairs_hook=_unique_object)
    jsonschema.validate(payload, schema)
    return payload
