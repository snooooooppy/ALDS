"""导出正式 OpenAPI 契约到前端生成目录。

用法：uv run python scripts/export_openapi.py
输出：web/src/services/generated/openapi.json
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from alds.api.openapi import build_openapi
from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web" / "src" / "services" / "generated" / "openapi.json"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="alds-openapi-") as tmp:
        settings = Settings(
            host="127.0.0.1",
            port=18765,
            log_level="WARNING",
            paths=RuntimePaths.resolve(tmp),
        )
        schema = build_openapi(create_app(settings))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"openapi: {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
