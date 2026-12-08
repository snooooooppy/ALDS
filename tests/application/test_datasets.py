import hashlib
from pathlib import Path

import pytest
from sqlalchemy import select

from alds.adapters.persistence.models import DatasetVersion
from alds.adapters.spreadsheets.parsers import DatasetValidationError
from alds.application.accounts import create_account
from alds.application.datasets import import_dataset

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _quotes_bytes() -> bytes:
    return (FIXTURES / "data/quotes_v2/分配报价_S1_生生物流.csv").read_bytes()


def test_import_publishes_immutable_version(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    content = _quotes_bytes()

    outcome = import_dataset(
        db_session,
        kind="quotes",
        filename="分配报价_S1.csv",
        content=content,
        uploaded_by=account.id,
        raw_dir=tmp_path,
    )
    version = outcome.version
    sha = hashlib.sha256(content).hexdigest()
    assert version.kind == "quotes"
    assert version.content_sha256 == sha
    assert version.status == "published"
    assert len(version.parsed_rows) == 72
    assert (tmp_path / f"quotes-{sha}.csv").exists()

    again = import_dataset(
        db_session,
        kind="quotes",
        filename="分配报价_S1.csv",
        content=content,
        uploaded_by=account.id,
        raw_dir=tmp_path,
    )
    assert again.version.id == version.id
    assert db_session.scalar(select(DatasetVersion).where(DatasetVersion.kind == "quotes"))


def test_invalid_dataset_is_not_persisted(db_session, tmp_path) -> None:
    account = create_account(db_session, username="alice", password="correct-horse")
    header = "供应商编码,供应商名称,是否含税,报价温区组编码,组内业务温区,体积档编码,体积档名称," \
             "档位下限（L）,档位上限（L）,始发城市,目的城市,单价（元/箱）\n"
    row = "S1,供应商,Y,G1,2-8℃,V1,0-15L,0,15,苏州,北京,10.00\n"
    content = (header + row + row).encode("utf-8-sig")

    with pytest.raises(DatasetValidationError):
        import_dataset(
            db_session,
            kind="quotes",
            filename="q.csv",
            content=content,
            uploaded_by=account.id,
            raw_dir=tmp_path,
        )
    assert db_session.scalar(select(DatasetVersion)) is None
