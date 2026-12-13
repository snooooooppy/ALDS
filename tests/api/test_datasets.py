from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings
from alds.domain.master import FIELDS

PV = b"sap_code,length_mm,width_mm,height_mm\nZ1,10,20,30\nZ2,12,30,25\n"

QUOTE_COLUMNS = list(FIELDS["quotes"])


def _quote_csv(supplier: str) -> bytes:
    values = dict.fromkeys(QUOTE_COLUMNS, "")
    values.update(
        {
            "supplier_id": supplier,
            "temperature": "2-8℃",
            "volume_range": "0-10",
            "unit_price": "90",
            "origin_city": "苏州",
            "dest_city": "北京",
        }
    )
    lines = [",".join(QUOTE_COLUMNS), ",".join(values[column] for column in QUOTE_COLUMNS)]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _upload(name: str, data: bytes) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", (name, data, "text/csv"))]


def _client(base: Path) -> TestClient:
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(base),
    )
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    client.headers["X-ALDS-Token"] = client.get("/api/v1/session").json()["token"]
    return client


def test_import_status_preview_and_clear(client: TestClient) -> None:
    response = client.post("/api/v1/datasets/pv/import", files=_upload("pv.csv", PV))
    assert response.status_code == 200
    assert response.json()["imported"] == 2

    status = client.get("/api/v1/datasets").json()
    pv = next(item for item in status["datasets"] if item["kind"] == "pv")
    assert pv["loaded"] is True
    assert pv["row_count"] == 2
    assert "pv" not in status["missing"]

    preview = client.get("/api/v1/datasets/pv/preview").json()
    assert preview["columns"][0] == "药物SAP编码"
    assert preview["rows"][0][0] == "Z1"
    assert preview["total"] == 2

    assert client.delete("/api/v1/datasets/pv").status_code == 204
    assert client.get("/api/v1/datasets/pv/preview").status_code == 404


def test_missing_required_reported(client: TestClient) -> None:
    missing = client.get("/api/v1/datasets").json()["missing"]

    assert missing == ["geo"]


def test_invalid_columns_keep_previous(client: TestClient) -> None:
    client.post("/api/v1/datasets/pv/import", files=_upload("pv.csv", PV))
    bad = b"zone_id,zone_name\nZ3,unknown\n"

    response = client.post("/api/v1/datasets/pv/import", files=_upload("bad.csv", bad))

    assert response.status_code == 422
    assert response.json()["code"] == "DATASET_COLUMNS_MISMATCH"
    assert client.get("/api/v1/datasets/pv/preview").json()["total"] == 2


def test_duplicate_keys_rejected(client: TestClient) -> None:
    assert client.delete("/api/v1/datasets/pv").is_success
    duplicate = PV.replace(b"Z2", b"Z1")
    response = client.post("/api/v1/datasets/pv/import", files=_upload("dup.csv", duplicate))

    assert response.status_code == 422
    assert response.json()["code"] == "DATASET_DUPLICATE_KEY"
    assert client.get("/api/v1/datasets/pv/preview").status_code == 404


def test_multi_file_only_for_quotes(client: TestClient) -> None:
    response = client.post(
        "/api/v1/datasets/pv/import",
        files=_upload("a.csv", PV) + _upload("b.csv", PV),
    )
    assert response.status_code == 400
    assert response.json()["code"] == "DATASET_MULTI_FILE_NOT_ALLOWED"

    quotes = client.post(
        "/api/v1/datasets/quotes/import",
        files=_upload("s1.csv", _quote_csv("S1")) + _upload("s2.csv", _quote_csv("S2")),
    )
    assert quotes.status_code == 200
    assert quotes.json()["imported"] == 2


def test_template_download(client: TestClient) -> None:
    response = client.get("/api/v1/templates/pv")

    assert response.status_code == 200
    assert response.content[:2] == b"PK"
    assert "attachment" in response.headers["content-disposition"]


def test_restart_restores_datasets_and_preferences(tmp_path: Path) -> None:
    base = tmp_path / "state"
    with _client(base) as first:
        assert (
            first.post("/api/v1/datasets/pv/import", files=_upload("pv.csv", PV)).status_code == 200
        )
        saved = first.put(
            "/api/v1/preferences",
            json={"hidden_order_columns": ["药物名称", "药物名称"]},
        )
        assert saved.json() == {"preferences": {"hidden_order_columns": ["药物名称"]}}

    with _client(base) as second:
        status = second.get("/api/v1/datasets").json()
        pv = next(item for item in status["datasets"] if item["kind"] == "pv")
        assert pv["loaded"] is True
        assert second.get("/api/v1/datasets/pv/preview").json()["total"] == 2
        assert second.get("/api/v1/preferences").json() == {
            "preferences": {"hidden_order_columns": ["药物名称"]}
        }


def test_only_current_contracts_are_available(client: TestClient) -> None:
    repository = client.app.state.workspaces.original.datasets._repository
    repository.save(
        "quotes",
        "old.csv",
        ["supplier_id", "volume_band_id"],
        [{"supplier_id": "old", "volume_band_id": "V1"}],
    )
    status = client.get("/api/v1/datasets").json()
    assert {d["kind"] for d in status["datasets"]} == set(FIELDS)
    assert "quotes" in status["missing"]
    assert client.get("/api/v1/datasets/suppliers").json() == []
    assert client.get("/api/v1/datasets/quotes/preview").status_code == 404
    assert client.get("/api/v1/templates/zones").status_code == 422
    assert (
        client.post(
            "/api/v1/datasets/quotes/import", files=_upload("new.csv", _quote_csv("S1"))
        ).status_code
        == 200
    )
    assert client.get("/api/v1/datasets/suppliers").json() == ["S1"]


def test_initial_master_data_matches_workbooks(tmp_path: Path) -> None:
    fixtures = Path(__file__).parents[1] / "fixtures"
    base = "/api/v1/datasets"
    with _client(tmp_path) as client:
        repository = client.app.state.workspaces.original.datasets._repository
        for kind, name, count in (
            ("pv", "产品尺寸.xlsx", 106),
            ("quotes", "供应商报价模板.xlsx", 6384),
        ):
            initial = repository.latest(kind)
            assert initial is not None
            assert initial.version == 1
            assert initial.row_count == count
            assert initial.source_file == name
            response = client.post(
                f"{base}/{kind}/import",
                files=_upload(name, (fixtures / name).read_bytes()),
            )
            assert response.is_success, response.text
            uploaded = repository.latest(kind)
            assert uploaded is not None and uploaded.checksum == initial.checksum
            if kind == "quotes":
                assert response.json()["warnings"] == [f"{name} 有 293 行单价已四舍五入至分"]
                assert uploaded.rows[0]["volume_range"] == "12-12"
                assert {row["temperature"] for row in uploaded.rows} == set(
                    client.get(base + "/temperatures").json()
                )
            assert client.delete(f"{base}/{kind}").is_success
    with _client(tmp_path) as client:
        assert set(client.get(base).json()["missing"]) == {"quotes", "geo", "pv"}


def test_stale_version_rejected_even_for_an_unchanged_row(client: TestClient) -> None:
    base = "/api/v1/datasets/pv"
    client.post(base + "/import", files=_upload("data.csv", PV))
    preview = client.get(base + "/preview").json()
    for index in (0, 1):
        before = preview["rows"][index][:4]
        response = client.patch(
            base + f"/rows/{index}",
            json={
                "before": before,
                "values": before[:-1] + ["88"],
                "expected_version": preview["version"],
            },
        )
        assert response.status_code == (204 if index == 0 else 409)
    latest = client.get(base + "/preview").json()
    assert latest["rows"][0][3] == "88"
    assert latest["rows"][1] == preview["rows"][1]


def test_initial_data_repairs_legacy_workspace_once(tmp_path: Path) -> None:
    from alds.adapters.persistence.db import Database
    from alds.adapters.persistence.models import SchemaMeta
    from alds.adapters.persistence.repositories import DatasetRepository

    paths = RuntimePaths.resolve(tmp_path)
    database = Database(paths.database_path, paths.backup_dir)
    database.initialize()
    repository = DatasetRepository(database.session_factory)
    repository.save("quotes", "legacy.csv", ["supplier_id"], [{"supplier_id": "legacy"}])
    repository.save("pv", "legacy.csv", ["sku"], [{"sku": "legacy"}])
    with database.session_factory.begin() as session:
        session.add(SchemaMeta(key="master_data_initialized", value="1"))
    database.close()

    base = "/api/v1/datasets"
    with _client(tmp_path) as client:
        assert client.get(base).json()["missing"] == ["geo"]
        assert client.get(base + "/quotes/preview").json()["total"] == 6384
        assert client.get(base + "/pv/preview").json()["total"] == 106
        assert client.delete(base + "/quotes").is_success
    with _client(tmp_path) as client:
        assert set(client.get(base).json()["missing"]) == {"geo", "quotes"}
        assert client.get(base + "/pv/preview").json()["version"] == 2


def test_temperature_dictionary_persistence_usage_and_isolation(tmp_path: Path) -> None:
    from io import BytesIO

    from openpyxl import load_workbook

    from alds.application.samples import sample_orders

    url = "/api/v1/datasets/temperatures"
    with _client(tmp_path) as client:
        initial = client.get(url).json()
        for values in ([], ["8-2℃"], ["常规"], [*initial, "2~8"], ["干冰", "-100至-20℃"]):
            assert client.put(url, json={"before": initial, "values": values}).status_code == 422
        saved = client.put(url, json={"before": initial, "values": [*initial, "-30~-20"]})
        assert saved.is_success, saved.text
        zones = saved.json()
        assert zones == [*initial, "-30至-20℃"]
        assert client.put(url, json={"before": initial, "values": initial}).status_code == 409
        for path in ("templates/quotes", "templates/geo", "orders/template"):
            workbook = load_workbook(BytesIO(client.get("/api/v1/" + path).content))
            assert zones[-1] in workbook.worksheets[0].data_validations.dataValidation[0].formula1
        assert client.post("/api/v1/orders/sample").is_success
        assert client.get(url).json() == initial
        assert client.delete("/api/v1/orders/sample").is_success
        assert client.get(url).json() == zones
    with _client(tmp_path) as client:
        assert client.get(url).json() == zones
        for kind in ("pv", "quotes"):
            assert client.delete(f"/api/v1/datasets/{kind}").is_success
        for kind, values in [
            ("quotes", ["S1", zones[-1], "0-50", "苏州", "北京", "150"]),
            ("geo", ["S1", "B1", "10", "200", "200", "200", zones[-1]]),
            ("pv", ["X", "100", "100", "100"]),
            ("cap", ["S1", "B1", "X", "3"]),
        ]:
            path = "/api/v1/datasets/" + kind + "/rows"
            data = {"expected_version": 0, "values": values}
            response = client.post(path, json=data)
            assert response.status_code == 204, response.text
            assert client.post(path, json=data).status_code == 409
            assert client.post(path, json={**data, "expected_version": 1}).status_code == 422
        assert client.put(url, json={"before": zones, "values": initial}).status_code == 409
        row = dict(
            sample_orders()[0], zone_raw="-30至-20℃", drug_sap="X", qty=1, hospital_city="北京"
        )
        assert client.put("/api/v1/orders", json={"rows": [row]}).is_success
        assert client.post("/api/v1/datasets/validate").json() == []
        sim = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
        assert sim.is_success, sim.text
        body = sim.json()
        assert body["orders"][0]["current_amount"] == "150.00"
        assert body["orders"][0]["rows"][0]["zone_label"] == zones[-1]
        response = client.put(url, json={"before": zones, "values": [*zones, "1-3℃"]})
        assert response.is_success, response.text
        assert client.get("/api/v1/simulations/" + body["simulation_id"]).json()["expired"]
        for kind in ("geo", "quotes", "pv", "cap"):
            path = "/api/v1/datasets/" + kind
            preview = client.get(path + "/preview").json()
            before = preview["rows"][0][: len(FIELDS[kind])]
            assert (
                client.request(
                    "DELETE", path + "/rows/0", json={"expected_version": 2, "before": before}
                ).status_code
                == 409
            )
            assert client.request(
                "DELETE", path + "/rows/0", json={"expected_version": 1, "before": before}
            ).is_success
            assert client.get(path + "/preview").status_code == 404
        assert (
            client.put(url, json={"before": response.json(), "values": initial}).status_code == 409
        )


def test_temperature_template_long_list_and_file_import(client: TestClient) -> None:
    from io import BytesIO

    from openpyxl import load_workbook

    url = "/api/v1/datasets/temperatures"
    initial = client.get(url).json()
    assert client.delete("/api/v1/datasets/quotes").is_success
    zones = [f"{n}-{n + 1}℃" for n in range(60)]
    assert client.put(url, json={"before": initial, "values": zones}).json() == zones
    book = load_workbook(BytesIO(client.get("/api/v1/templates/quotes").content))
    assert book["温区选项"]["A60"].value == "59-60℃"
    assert book.defined_names["TemperatureOptions"].attr_text.endswith("$A$60")
    path = "/api/v1/datasets/quotes/import"
    imported = client.post(path, files=_upload("q.csv", _quote_csv("S")))
    assert imported.json()["added_temperatures"] == ["2-8℃"]
    assert client.get(url).json() == [*zones, "2-8℃"]
    updated = _quote_csv("S").decode().replace("2-8℃", "59-60℃").encode()
    assert client.post(path, files=_upload("q.csv", updated)).is_success


def test_stale_sample_page_cannot_change_real_data(client: TestClient) -> None:
    assert client.post("/api/v1/orders/sample").is_success
    status = client.get("/api/v1/datasets").json()
    headers = {"X-ALDS-Workspace": status["workspace_id"]}
    assert client.delete("/api/v1/orders/sample").is_success
    response = client.put(
        "/api/v1/datasets/temperatures",
        headers=headers,
        json={"before": status["temperatures"], "values": ["3-8℃"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "WORKSPACE_CHANGED"
    assert client.get("/api/v1/datasets/temperatures").json() == status["temperatures"]


def test_quote_temperature_excel_and_csv_merge_on_import(client: TestClient) -> None:
    from io import BytesIO

    from openpyxl import load_workbook

    base = "/api/v1/datasets"
    before = client.get(base + "/temperatures").json()
    book = load_workbook(BytesIO(client.get("/api/v1/templates/quotes").content))
    sheet = book.worksheets[0]
    assert not sheet.data_validations.dataValidation[0].showErrorMessage
    sheet.append(["中集冷云", "−25至−15°C", "0-15", "苏州", "上海", 148.80])
    sheet.append(["中集冷云", "-25℃~-15℃", "101–130", "苏州", "上海", 390.60])
    sheet.append(["中集冷云", "－35 至 －20 °C", "0-15", "苏州", "上海", 290])
    file = BytesIO()
    book.save(file)
    csv = _quote_csv("S2").decode().replace("2-8℃", "负35～负20℃").encode()
    files = [("files", ("手填.xlsx", file.getvalue(), "application/octet-stream"))] + _upload(
        "q.csv", csv
    )
    response = client.post(base + "/quotes/import", files=files)
    assert response.is_success, response.text
    assert response.json()["added_temperatures"] == ["-35至-20℃"]
    assert response.json()["imported"] == 4
    assert client.get(base + "/temperatures").json() == [*before, "-35至-20℃"]
    records = client.get(base + "/quotes/preview").json()["rows"]
    assert [r[1] for r in records] == ["-25至-15℃"] * 2 + ["-35至-20℃"] * 2
    assert records[1][2] == "101-130"
    assert client.post(base + "/quotes/import", files=files).json()["added_temperatures"] == []
    template = load_workbook(BytesIO(client.get("/api/v1/templates/geo").content))
    assert "-35至-20℃" in template.worksheets[0].data_validations.dataValidation[0].formula1
    geo = ",".join(FIELDS["geo"]) + "\nS2,B1,10,200,200,200,-35至-20℃"
    assert client.post(base + "/geo/import", files=_upload("geo.csv", geo.encode())).is_success
    assert (
        client.post(
            base + "/geo/import",
            files=_upload("bad.csv", geo.replace("-35至-20℃", "3-7℃").encode()),
        ).status_code
        == 422
    )
    assert client.get(base + "/temperatures").json() == [*before, "-35至-20℃"]


def test_failed_quote_batch_does_not_publish_temperatures(client: TestClient) -> None:
    base = "/api/v1/datasets"
    path = base + "/quotes/import"
    assert client.post(path, files=_upload("old.csv", _quote_csv("old"))).is_success
    before = client.get(base + "/temperatures").json()
    old = client.get(base + "/quotes/preview").json()
    first = _quote_csv("new").decode().replace("2-8℃", "5~15℃")
    for invalid in ("15-5℃", "5-15°C", "5℃|15℃", "-25至-15℃、2-8℃", "冷藏"):
        second = first.replace("5~15℃", invalid)
        response = client.post(
            path, files=_upload("a.csv", first.encode()) + _upload("b.csv", second.encode())
        )
        assert response.status_code == 422, response.text
        if invalid != "5-15°C":
            assert "b.csv 第 2 行" in response.json()["message"]
        assert client.get(base + "/temperatures").json() == before
        assert client.get(base + "/quotes/preview").json() == old


def test_quote_insert_error_rolls_back_new_temperatures(client: TestClient) -> None:
    from sqlalchemy import event

    from alds.adapters.persistence.models import DatasetVersion
    from alds.shared.errors import AppError

    base = "/api/v1/datasets"
    initial = client.get(base + "/temperatures").json()
    snapshot = client.get(base + "/quotes/preview").json()

    def fail_insert(_mapper: object, _connection: object, target: DatasetVersion) -> None:
        if target.kind == "quotes":
            raise AppError("TEST_INSERT_ERROR", "模拟写入失败", 409)

    event.listen(DatasetVersion, "before_insert", fail_insert)
    try:
        payload = _quote_csv("S").decode().replace("2-8℃", "1-3℃").encode()
        result = client.post(base + "/quotes/import", files=_upload("test.csv", payload))
        assert result.json()["code"] == "TEST_INSERT_ERROR"
    finally:
        event.remove(DatasetVersion, "before_insert", fail_insert)
    assert client.get(base + "/temperatures").json() == initial
    assert client.get(base + "/quotes/preview").json() == snapshot


def test_product_metadata_import_and_dimension_update(client: TestClient) -> None:
    url = "/api/v1/datasets/pv/import"
    full = (
        "物料编码,药品/物料名称,默认存储温区,长（mm）,宽（mm）,高（mm）\n001,物料甲,2-8℃,10,20,30"
    )
    dims = "药物SAP编码,长度（mm）,宽度（mm）,高度（mm）\n001,11,20,30"
    for data in (full, dims):
        assert client.post(url, files=_upload("pv.csv", data.encode())).is_success
        (row,) = client.get("/api/v1/master").json()["data"]["pv"]
        assert (row["name"], row["temperature"]) == ("物料甲", "2-8℃")
    assert row["length_mm"] == "11"
