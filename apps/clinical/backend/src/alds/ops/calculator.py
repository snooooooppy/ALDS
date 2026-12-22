"""Run the durable queue separately from HTTP. Each solve owns a process group."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

from alds.adapters.persistence.calculations import LIMIT, Calculations
from alds.adapters.persistence.collaboration import Journal, Row
from alds.adapters.persistence.db import Database
from alds.adapters.persistence.repositories import DatasetRepository
from alds.application.orders import OrderSession
from alds.application.simulations import SimulationService, SimulationStore
from alds.config.settings import Settings
from alds.ops.governance import disk
from alds.shared.errors import AppError


def solve(queue: Calculations, job: Row) -> str:
    service = SimulationService(
        SimulationStore(), DatasetRepository(queue.journal.database.session_factory), OrderSession()
    )
    try:
        return service.calculate(job, queue)
    finally:
        service.jobs.close()
        service.worker.close()


def child(path: Path, output: Path) -> None:
    database = Database(path, path.parent)
    try:
        job = json.load(sys.stdin)
        try:
            data = solve(Calculations(Journal(database)), job)
        except AppError as exc:
            output.write_text(
                json.dumps(
                    {
                        "status": "engine_error" if exc.code == "ENGINE_ERROR" else "failed",
                        "message": exc.message,
                    }
                ),
                encoding="utf8",
            )
        except Exception:
            output.write_text(
                json.dumps({"status": "failed", "message": "计算失败，请核对输入或联系管理员"}),
                encoding="utf8",
            )
        else:
            output.write_text(data, encoding="utf8")
            sys.exit(0)
        sys.exit(2)
    finally:
        database.close()


def execute(queue: Calculations, job: Row, stop: Event) -> None:
    deadline = monotonic() + LIMIT
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "result"
        proc = subprocess.Popen(
            [sys.executable, "-m", "alds.ops.calculator", str(queue.path), str(target)],
            stdin=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            assert proc.stdin
            proc.stdin.write(json.dumps(job).encode())
            proc.stdin.close()
            while proc.poll() is None:
                if stop.is_set() or monotonic() >= deadline or not queue.pulse(job):
                    # Reclaim the solver tree before making the single slot available.
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                    queue.finish(job, "interrupted")
                    return
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=1)
            if proc.returncode == 0:
                queue.finish(job, "succeeded", result=target.read_text(encoding="utf8"))
            elif proc.returncode == 2 and target.exists():
                failure = json.loads(target.read_text(encoding="utf8"))
                queue.finish(job, failure["status"], failure["message"])
            else:
                queue.finish(job, "engine_error", "计算进程异常退出")
        finally:
            # Descendants include the native packing workers and resource tracker.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def main() -> None:
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    if os.environ.get("ALDS_REQUIRE_LOGIN") not in ("1", "http-test"):
        stop.wait()
        return
    paths = Settings.from_env().paths
    database = Database(paths.database_path, paths.backup_dir)
    queue = Calculations(Journal(database))
    executor = uuid4().hex
    try:
        while not stop.is_set():
            if disk(database.path)["critical"]:
                stop.wait(5)
                continue
            job = queue.claim(executor)
            if job:
                execute(queue, job, stop)
            else:
                stop.wait(0.5)
    finally:
        database.close()


if __name__ == "__main__":
    if len(sys.argv) == 3:
        child(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        main()
