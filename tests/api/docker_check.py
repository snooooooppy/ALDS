"""显式执行离线镜像验收。仅使用本机网关、临时配置和独立数据卷。"""

import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx

from . import test_full_flow

ROOT = Path(__file__).resolve().parents[2]


def test_docker_gateway() -> None:
    project = "alds-check-" + uuid4().hex[:12]
    origin = "http://127.0.0.1:8501"
    env = dict(os.environ, ALDS_SERVER_IP="127.0.0.1")
    # The commercial image expects a mounted account file. Never copy a user's config.
    scratch = ROOT / "dist"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="check-") as directory:
        stage = Path(directory)
        shutil.copyfile(ROOT / "packaging/offline/compose.yaml", stage / "compose.yaml")
        (stage / "input_tables").mkdir()
        (stage / "config").mkdir()
        account = stage / "config/user_config.json"
        account.write_text(json.dumps({"users": {"sample": {"password": uuid4().hex}}}))
        account.chmod(0o644)

        def compose(*args: str) -> None:
            subprocess.run(
                ["docker", "compose", "-p", project, "-f", "compose.yaml", *args],
                check=True,
                cwd=stage,
                env=env,
            )

        try:
            compose("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "180")
            with httpx.Client(base_url=origin, trust_env=False, timeout=30) as client:
                assert "/assets/" in client.get("/").raise_for_status().text
                assert client.get("/", headers={"Host": "evil.test:8501"}).status_code == 403
                assert (
                    "/clinical/assets/"
                    in client.get("/clinical/master-data").raise_for_status().text
                )
                assert client.get("/clinical/favicon.svg").status_code == 200
                assert client.get("/api/v1/health").status_code == 404
                assert client.get("/clinical/api/v1/unknown").status_code == 404
                bookmark = client.get("/master-data?source=bookmark")
                assert bookmark.headers["location"] == "/clinical/master-data?source=bookmark"
                slash = client.get("/clinical/api/v1/health/?probe=a%2Fb")
                assert slash.headers["location"] == "/clinical/api/v1/health?probe=a%2Fb"
                assert client.get("/commercial/").status_code == 200
                assert client.get("/commercial/_stcore/health").text == "ok"
                compose("stop", "commercial")
                assert client.get("/clinical/api/v1/health").json()["status"] == "ok"

            with httpx.Client(
                base_url=origin + "/clinical/",
                headers={"Origin": origin},
                timeout=180,
                trust_env=False,
            ) as clinical:
                token = clinical.get("/api/v1/session").raise_for_status().json()["token"]
                clinical.headers["X-ALDS-Token"] = token
                for headers in [{"Origin": "http://evil.test"}, {"X-ALDS-Token": "invalid"}]:
                    assert (
                        clinical.post("/api/v1/orders/sample", headers=headers).status_code == 403
                    )
                assert clinical.post("/api/v1/shutdown").status_code == 403
                test_full_flow.test_full_execution_flow(clinical)
        finally:
            compose("down", "--volumes")
