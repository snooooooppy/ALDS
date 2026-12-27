import sys
from unittest.mock import patch

import pytest

from tests import run_all


@pytest.mark.parametrize(
    "flags,backend,frontend",
    [([], True, True), (["--backend-only"], True, False), (["--frontend-only"], False, True)],
)
def test_check_selection(monkeypatch, flags, backend, frontend):
    monkeypatch.setattr(sys, "argv", ["run_all.py", *flags])
    with patch.object(run_all, "_run") as run:
        assert run_all.main() == 0
    labels = [call.args[0] for call in run.call_args_list]
    assert ("pytest" in labels) == backend
    assert ("vitest" in labels) == frontend


def test_conflicting_flags_exit_with_usage_error(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_all.py", "--frontend-only", "--backend-only"])
    with patch.object(run_all, "_run") as run, pytest.raises(SystemExit) as error:
        run_all.main()
    assert error.value.code == 2
    run.assert_not_called()
