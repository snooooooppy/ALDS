"""OpenAPI 组装：把尚未挂路由的契约模型也写入 components。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel

from alds.api.schemas.registry import CONTRACT_MODELS


def _inject_contract_models(schema: dict[str, Any]) -> None:
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    for model in CONTRACT_MODELS:
        json_schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        defs = json_schema.pop("$defs", {})
        components.update(defs)
        components[model.__name__] = json_schema


def build_openapi(app: FastAPI) -> dict[str, Any]:
    schema = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        description=app.description,
        routes=app.routes,
    )
    _inject_contract_models(schema)
    app.openapi_schema = schema
    return schema


def contract_models() -> tuple[type[BaseModel], ...]:
    return CONTRACT_MODELS
