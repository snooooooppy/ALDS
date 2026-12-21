"""导出正式 OpenAPI 契约到前端生成目录。

用法：uv run python scripts/export_openapi.py
输出：apps/<app>/web/src/services/generated/openapi.json
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from alds.api.openapi import build_openapi
from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings
from commercial.application import create_app as create_commercial_app

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="alds-openapi-") as tmp:
        settings = Settings(
            host="127.0.0.1",
            port=18765,
            log_level="WARNING",
            paths=RuntimePaths.resolve(tmp),
        )
        schema = build_openapi(create_app(settings))

    for name, contract in (("clinical", schema), ("commercial", create_commercial_app().openapi())):
        output = ROOT / "apps" / name / "web/src/services/generated/openapi.json"
        text = json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.check:
            if not output.is_file() or output.read_text(encoding="utf-8") != text:
                raise SystemExit(f"{name} OpenAPI 契约有变化，请运行 npm run api:types")
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text, encoding="utf-8")
            print(f"openapi: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
