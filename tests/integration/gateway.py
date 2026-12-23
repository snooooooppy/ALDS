"""显式执行离线镜像验收。仅使用本机网关、临时配置和独立数据卷。"""

import os
import shutil
import ssl
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def running_gateway(
    tls: Path | None = None,
    *,
    http_trial: bool = False,
    commercial_password: str | None = None,
    five_users: bool = False,
) -> Iterator[str]:
    project = "alds-check-" + uuid4().hex[:12]
    scheme = "https" if tls else "http"
    origin = f"{scheme}://127.0.0.1:8501"
    verify = ssl.create_default_context(cafile=tls / "ca.pem") if tls else True
    env = dict(
        os.environ,
        ALDS_REPLICA_MOUNT="",
        ALDS_SERVER_IP="127.0.0.1",
        ALDS_PUBLIC_SCHEME=scheme,
        ALDS_REQUIRE_LOGIN="1" if tls else ("http-test" if http_trial else "0"),
    )
    # All checks use an isolated account store.
    scratch = ROOT / "dist"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="check-") as directory:
        stage = Path(directory)
        shutil.copyfile(ROOT / "packaging/offline/compose.yaml", stage / "compose.yaml")
        if tls:
            shutil.copytree(tls, stage / "tls")
            shutil.copyfile(ROOT / "packaging/offline/check.sh", stage / "check.sh")
            (stage / ".env").write_text(
                "ALDS_SERVER_IP=127.0.0.1\nALDS_PUBLIC_SCHEME=https\nALDS_REQUIRE_LOGIN=1\n"
            )
        else:
            (stage / "tls").mkdir()
        (stage / "input_tables").mkdir()

        def compose(*args: str) -> None:
            subprocess.run(
                ["docker", "compose", "-p", project, "-f", "compose.yaml", *args],
                check=True,
                cwd=stage,
                env=env,
            )

        try:
            compose("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "180")
            if tls or http_trial:
                compose(
                    "exec",
                    "-T",
                    "clinical",
                    "python",
                    "-c",
                    "from alds.adapters.persistence.accounts import Accounts; "
                    "from alds.config.settings import Settings; "
                    "Accounts(Settings.from_env().paths.database_path).manage('create','sample','synthetic-only',admin=True,maintain=True)",
                )
            if http_trial:
                compose(
                    "exec", "-T", "maintenance", "python", "-m", "alds.ops.maintenance", "--once"
                )
            if five_users:
                assert http_trial
                compose(
                    "exec",
                    "-T",
                    "clinical",
                    "python",
                    "-c",
                    "from alds.adapters.persistence.accounts import Accounts; "
                    "from alds.config.settings import Settings; "
                    "store=Accounts(Settings.from_env().paths.database_path); "
                    "[store.manage('create', f'user{i}', 'synthetic-only') for i in range(1,5)]; "
                    "store.manage('roles','user1',maintain=True)",
                )
            if tls:
                subprocess.run(["bash", "check.sh"], cwd=stage, check=True)
                subprocess.run(
                    ["node", str(ROOT / "tests/integration/portal_registration.mjs"), origin],
                    check=True,
                )
            with httpx.Client(
                base_url=origin, trust_env=False, timeout=30, verify=verify
            ) as client:
                assert "/assets/" in client.get("/").raise_for_status().text
                assert client.get("/", headers={"Host": "evil.test:8501"}).status_code == 403
                assert (
                    "/clinical/assets/"
                    in client.get("/clinical/master-data").raise_for_status().text
                )
                assert client.get("/clinical/favicon.svg").status_code == 200
                assert client.get("/api/v1/health").status_code == 404
                assert client.get("/clinical/api/v1/unknown").status_code == (
                    401 if tls or http_trial else 404
                )
                bookmark = client.get("/master-data?source=bookmark")
                assert bookmark.headers["location"] == "/clinical/master-data?source=bookmark"
                slash = client.get("/clinical/api/v1/health/?probe=a%2Fb")
                assert slash.headers["location"] == "/clinical/api/v1/health?probe=a%2Fb"
                commercial = client.get("/commercial/", headers={"X-ALDS-User-ID": "1"})
                if tls or http_trial:
                    assert commercial.status_code == 302 and commercial.headers["location"] == "/"
                    assert client.get("/commercial/_stcore/stream").status_code == 302
                else:
                    assert commercial.status_code == 200
                assert client.get("/commercial/_stcore/health").text == "ok"
                if not commercial_password:
                    compose("stop", "commercial")
                    assert client.get("/clinical/api/v1/health").json()["status"] == "ok"
            yield origin
        finally:
            compose("down", "--volumes")
