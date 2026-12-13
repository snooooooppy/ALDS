from unittest.mock import Mock

import pytest

from alds.application import packing_worker


def test_reuse_hot_layouts_and_bound_placements(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(packing_worker, "PACKING_CACHE_ENTRIES", 2)
    monkeypatch.setattr(packing_worker, "PACKING_CACHE_PLACEMENTS", 5)
    worker = packing_worker.Worker()
    worker.proc = Mock()
    pipe = Mock()
    worker.pipe = pipe

    def run(n: int) -> None:
        pipe.recv.return_value = {"status": "FEASIBLE", "bins": [{"placements": [0] * n}]}
        assert len(worker.run({"n": n})["bins"][0]["placements"]) == n

    for n in [1, 2, 1, 3, 1]:
        run(n)
    assert pipe.send.call_count == 3
    run(6)  # Oversized layouts must not flush the working set.
    run(3)
    assert pipe.send.call_count == 4
    run(4)  # Budget requires evicting both 1 and 3.
    assert len(worker.cache) == 1
    run(3)
    assert pipe.send.call_count == 6
