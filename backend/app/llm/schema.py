"""Turn Pydantic models into OpenAI strict JSON schemas.

Strict mode needs: additionalProperties=false on every object, every property
listed in `required` (optional fields become nullable), and no `default`.
"""
from __future__ import annotations

import copy

from pydantic import BaseModel

# Annotation keys to drop. A *property* named "title" has a dict value and is kept.
_DROP_IF_SCALAR = {"default", "title", "examples"}
_DROP_ALWAYS = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"}


def _fix(node):
    if isinstance(node, dict):
        for k in list(node):
            if (k in _DROP_IF_SCALAR and not isinstance(node[k], dict)) or k in _DROP_ALWAYS:
                del node[k]
        if node.get("type") == "object" and "properties" in node:
            node["additionalProperties"] = False
            node["required"] = list(node["properties"].keys())
        if "$ref" in node and len(node) > 1:  # $ref must stand alone
            ref = node["$ref"]
            node.clear()
            node["$ref"] = ref
        for v in node.values():
            _fix(v)
    elif isinstance(node, list):
        for v in node:
            _fix(v)
    return node


def strict_schema(model: type[BaseModel]) -> dict:
    return _fix(copy.deepcopy(model.model_json_schema()))
