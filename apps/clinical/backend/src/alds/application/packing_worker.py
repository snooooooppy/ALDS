"""Reusable spawned solvers. Additional workers only serve independent automatic selections."""

import hashlib
import json
import multiprocessing as mp
import os
import zlib
from collections import Counter, OrderedDict, deque
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import batched
from multiprocessing.connection import Connection
from threading import Event, Lock
from time import monotonic
from typing import Any

from alds.adapters.solvers.packvium_adapter import pack_variants
from alds.application.packing_service import failure, minimum_cost_confirmed, solve
from alds.config.constants import PACKING_CACHE_ENTRIES, PACKING_CACHE_PLACEMENTS
from alds.domain.packing3d.layouts import preview_layouts
from alds.shared.errors import AppError
from alds_packing.geometry import Row

Candidate = tuple[str, str]  # unit_id, supplier
Problem = tuple[Candidate, Row]
Completed = tuple[Candidate, str, Row]


def _loop(pipe: Connection) -> None:
    while True:
        try:
            req, seconds, summary_only = pipe.recv()
        except EOFError:
            return
        try:
            if "preview_bin" in req:
                detail = preview_layouts(
                    req["preview_bin"],
                    req["supplier"],
                    req["rules"],
                    seconds,
                    partial(pack_variants, stage=req.get("stage", 0)),
                )
                # Compatibility names may point at the same in-memory layout.
                layouts = {id(layout): layout for layout in detail["layouts"].values()}
                result: Row = dict(status="FEASIBLE", bins=list(layouts.values()), detail=detail)
            else:
                if summary_only:
                    # The process owns this request. Use portable row indices for cached layouts.
                    for index, item in enumerate(req["items"]):
                        item["line"] = str(index)
                result = solve(req, seconds)
                if summary_only and result["status"] == "FEASIBLE":
                    if req.get("max_containers") and all("cost_minor" in b for b in req["bins"]):
                        result["minimum_cost_confirmed"] = minimum_cost_confirmed(req, result)
                    bins = result.pop("bins")
                    result["peak_box_utilization"] = max(
                        b["metrics"]["effective_utilization"] for b in bins
                    )
                    counts = Counter(b["box_type"] for b in bins)
                    result["counts"] = tuple(sorted(counts.items()))
                    result["layout"] = zlib.compress(json.dumps(bins).encode(), level=1)
        except Exception as e:
            result = failure("ENGINE_ERROR", str(e)[:250])
        pipe.send(result)


class Worker:
    def __init__(self) -> None:
        self.lock = Lock()
        self.closed = Event()
        self.proc: Any = None
        self.cache: OrderedDict[str, tuple[Row, int]] = OrderedDict()
        self._placements = 0

    def _remember(self, key: str, result: Row) -> None:
        """Called under the worker lock on a miss. Keep both cache budgets bounded."""
        count = sum(len(b["placements"]) for b in result["bins"])
        if count > PACKING_CACHE_PLACEMENTS:
            return
        self.cache[key] = (result, count)
        self._placements += count
        while (
            len(self.cache) > PACKING_CACHE_ENTRIES or self._placements > PACKING_CACHE_PLACEMENTS
        ):
            _, (_, removed) = self.cache.popitem(last=False)
            self._placements -= removed

    def close(self) -> None:
        self.closed.set()
        with self.lock:
            self._stop()
            self.cache.clear()
            self._placements = 0

    def _stop(self) -> None:
        if self.proc:
            self.proc.terminate()
            self.proc.join(1)
            if self.proc.is_alive():
                self.proc.kill()
                self.proc.join()
            self.pipe.close()
            self.proc.close()
            self.proc = None

    def _start(self) -> None:
        ctx = mp.get_context("spawn")
        pipe, child = ctx.Pipe()
        try:
            proc = ctx.Process(target=_loop, args=(child,), daemon=True)
            proc.start()
        except BaseException:
            pipe.close()
            raise
        finally:
            child.close()
        self.pipe, self.proc = pipe, proc

    def run(
        self,
        req: Row,
        seconds: float = 2,
        cancel: Event | None = None,
        *,
        summary_only: bool = False,
    ) -> Row:
        key = (
            ""
            if summary_only
            else hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()
        )
        deadline = req.get("search_deadline")
        wait = -1.0 if deadline is None else max(0.0, deadline - monotonic())
        if not self.lock.acquire(timeout=wait):
            return failure("UNKNOWN", "追加测算时间已用完")
        try:
            if deadline is not None:
                seconds = min(seconds, deadline - monotonic())
                if seconds <= 0:
                    return failure("UNKNOWN", "追加测算时间已用完")
            if self.closed.is_set() or (cancel and cancel.is_set()):
                return failure("UNKNOWN", "任务已取消")
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key][0]
            if not self.proc:
                try:
                    self._start()
                except (OSError, RuntimeError):
                    return failure("ENGINE_ERROR", "无法启动计算进程")
            end = min(monotonic() + seconds + 1, deadline or float("inf"))
            try:
                self.pipe.send((req, seconds, summary_only))
                while not self.pipe.poll(
                    0.05 if deadline is None else min(0.05, max(0.0, end - monotonic()))
                ):
                    if self.closed.is_set() or (cancel and cancel.is_set()):
                        self._stop()
                        return failure("UNKNOWN", "任务已取消")
                    if monotonic() > end:
                        self._stop()
                        return failure("UNKNOWN", "计算进程超过计算时限，请重试")
                result: Row = self.pipe.recv()
            except (EOFError, OSError):
                self._stop()
                return failure("ENGINE_ERROR", "计算进程异常退出")
            if not summary_only and result["status"] == "FEASIBLE":
                self._remember(key, result)
            return result
        finally:
            self.lock.release()


def _selection_key(req: Row) -> str:
    # Keep list order, per-SAP limits, box rules and all objective inputs. Line numbers
    # are only used for placement IDs. The top-level supplier is a billing label.
    inputs = {k: v for k, v in req.items() if k not in ("unit_id", "supplier")}
    inputs["items"] = [{k: v for k, v in item.items() if k != "line"} for item in req["items"]]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def _worker_count() -> int:
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    configured = os.getenv("ALDS_PACKING_WORKERS")
    if configured is None:
        return 2 if (cores or 1) >= 4 else 1
    if configured not in ("1", "2", "3", "4"):
        raise ValueError("ALDS_PACKING_WORKERS 必须为 1 至 4")
    return min(cores or 1, int(configured))


class PackingWorkers:
    """One layout worker and bounded, lazily started automatic selection workers."""

    def __init__(self) -> None:
        self.resume()

    def resume(self) -> None:
        # Frozen sessions keep a reference to this facade when leaving sample mode.
        self.primary = Worker()
        self.helpers = [Worker() for _ in range(_worker_count() - 1)]

    def close(self) -> None:
        self.primary.close()
        for helper in self.helpers:
            helper.close()

    def run(self, req: Row, seconds: float = 2, cancel: Event | None = None) -> Row:
        return self.primary.run(req, seconds, cancel)

    def select(
        self,
        requests: Iterable[Problem],
        cache: dict[str, Row],
        *,
        on_group: Callable[[int], None] | None = None,
    ) -> dict[Candidate, Row]:
        """Reuse verified layouts and native facts within one simulation. Never share failures."""
        results: dict[Candidate, Row] = {}
        primary, helpers = self.primary, self.helpers
        # Bound the number of materialized problems even for large uploads. The
        # compressed layout cache spans chunks and both supplier scopes of this run.
        with ThreadPoolExecutor(max_workers=max(1, len(helpers))) as executor:
            for chunk in batched(requests, 256):
                if primary.closed.is_set():
                    raise AppError("WORKSPACE_CHANGED", "工作区已切换，请重新测算", 409)
                groups: dict[str, list[Problem]] = {}
                for ticket, req in chunk:
                    if not req:
                        results[ticket] = failure("INVALID_INPUT", "箱型、尺寸或货物缺失")
                        continue
                    key = _selection_key(req)
                    if key in cache:
                        results[ticket] = cache[key]
                    else:
                        groups.setdefault(key, []).append((ticket, req))
                pending = deque(groups.items())
                if not pending:
                    continue
                # Each group has a single owner. Only the parent assembles quotes,
                # in the original order, after all consumers have finished.
                extra = [
                    executor.submit(self._drain, helper, primary, pending, on_group)
                    for helper in helpers[: len(pending) - 1]
                    if not helper.closed.is_set()
                ]
                done = self._drain(primary, primary, pending, on_group)
                for future in extra:
                    done.extend(future.result())
                for ticket, key, answer in done:
                    results[ticket] = answer
                    if answer["status"] == "FEASIBLE":
                        cache[key] = answer
        return results

    @staticmethod
    def _drain(
        worker: Worker,
        primary: Worker,
        pending: deque[tuple[str, list[Problem]]],
        on_group: Callable[[int], None] | None,
    ) -> list[Completed]:
        done: list[Completed] = []
        while True:
            try:
                key, group = pending.popleft()
            except IndexError:
                return done
            verified: Row | None = None
            for ticket, req in group:
                if verified is not None:
                    done.append((ticket, key, verified))
                    continue
                answer = worker.run(req, summary_only=True)
                if worker is not primary and (
                    worker.closed.is_set()
                    or (answer["status"] == "ENGINE_ERROR" and not worker.proc)
                ):
                    # Fall back only when the helper cannot run, not on a solver rejection.
                    worker.close()
                    worker = primary
                    answer = worker.run(req, summary_only=True)
                if primary.closed.is_set():
                    raise AppError("WORKSPACE_CHANGED", "工作区已切换，请重新测算", 409)
                if answer["status"] == "FEASIBLE":
                    verified = answer
                done.append((ticket, key, answer))
            if on_group:
                on_group(len(group))
