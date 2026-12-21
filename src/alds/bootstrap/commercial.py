"""商业化入口只探测 Streamlit 就绪状态，不接触业务数据。"""

from __future__ import annotations

import http.client
import os
import signal
import subprocess
import sys
import tomllib
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CommercialService:
    port: int
    # Compose 管理独立容器，本机启动器只管理自己创建的进程。
    process: subprocess.Popen[bytes] | None = None

    @classmethod
    def launch(cls, root: Path, port: int) -> CommercialService:
        # 直接使用原项目的基础和 web 依赖，避免向临床环境安装 Streamlit。
        with (root / "pyproject.toml").open("rb") as file:
            project = tomllib.load(file)["project"]
        deps = project["dependencies"] + project["optional-dependencies"]["web"]
        command = [
            "uv",
            "run",
            "--no-project",
            "--isolated",
            "--python",
            "3.12",
            *(arg for dep in deps for arg in ("--with", dep)),
            "python",
            "-m",
            "streamlit",
            "run",
            "src/transport_optimizer/web_app.py",
            "--server.address=127.0.0.1",
            f"--server.port={port}",
            "--server.headless=true",
            "--browser.gatherUsageStats=false",
        ]
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP
        process = subprocess.Popen(
            command,
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
            start_new_session=os.name == "posix",
            creationflags=creationflags,
        )
        return cls(port, process)

    def ready(self) -> bool:
        if self.process is not None and self.process.poll() is not None:
            return False
        host, port = ("commercial", 8501) if self.process is None else ("127.0.0.1", self.port)
        connection = http.client.HTTPConnection(host, port, timeout=0.6)
        try:
            connection.request("GET", "/_stcore/health")
            response = connection.getresponse()
            return response.status == 200 and response.read(3) == b"ok"
        except (OSError, http.client.HTTPException):
            return False
        finally:
            connection.close()

    def stop(self) -> None:
        child = self.process
        if child is None or child.poll() is not None:
            return
        # uv 可能仍是 Streamlit 的父进程，退出时一起回收。
        with suppress(ProcessLookupError):
            if sys.platform == "win32":
                child.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if sys.platform == "win32":
                    child.kill()
                else:
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
