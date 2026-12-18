"""One reusable spawned process per application. Terminate on cancellation or timeout."""

import hashlib
import json
import multiprocessing as mp
from collections import OrderedDict
from multiprocessing.connection import Connection
from threading import Event, Lock
from time import monotonic
from typing import Any

from alds.adapters.solvers.packvium_adapter import pack_variants
from alds.application.packing_service import failure, solve
from alds.config.constants import PACKING_CACHE_ENTRIES, PACKING_CACHE_PLACEMENTS
from alds.domain.packing3d.geometry import Row
from alds.domain.packing3d.layouts import preview_layouts


def _loop(pipe: Connection) -> None:
    while True:
        try:
            req, seconds = pipe.recv()
        except EOFError:
            return
        try:
            if "preview_bin" in req:
                detail = preview_layouts(
                    req["preview_bin"],
                    req["supplier"],
                    req["rules"],
                    seconds,
                    pack_variants,
                )
                # Compatibility names may point at the same in-memory layout.
                layouts = {id(layout): layout for layout in detail["layouts"].values()}
                result = dict(status="FEASIBLE", bins=list(layouts.values()), detail=detail)
            else:
                result = solve(req, seconds)
        except Exception as e:
            result = failure("ENGINE_ERROR", str(e)[:250])
        pipe.send(result)


class Worker:
    def __init__(self) -> None:
        self.lock = Lock()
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
        if self.proc:
            self.proc.terminate()
            self.proc.join(1)
            self.pipe.close()
            self.proc = None

    def run(self, req: Row, seconds: float = 2, cancel: Event | None = None) -> Row:
        key = hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key][0]
            if not self.proc:
                ctx = mp.get_context("spawn")
                self.pipe, child = ctx.Pipe()
                self.proc = ctx.Process(target=_loop, args=(child,), daemon=True)
                self.proc.start()
                child.close()
            end = monotonic() + seconds + 1
            try:
                self.pipe.send((req, seconds))
                while not self.pipe.poll(0.05):
                    if monotonic() > end or (cancel and cancel.is_set()):
                        self.close()
                        return failure("UNKNOWN", "已取消或超过计算时限")
                result: Row = self.pipe.recv()
            except (EOFError, OSError):
                self.close()
                return failure("ENGINE_ERROR", "计算进程异常退出")
            if result["status"] == "FEASIBLE":
                self._remember(key, result)
            return result
