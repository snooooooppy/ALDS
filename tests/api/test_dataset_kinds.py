EXPECTED = {
    "orders",
    "quotes",
    "geo",
    "pv",
    "cap",
    "region",
    "zones",
    "allowed_boxes",
    "volume_map",
    "packing",
}


def test_dataset_kinds_catalog(client, csrf) -> None:
    response = client.get("/api/v1/dataset-kinds")
    assert response.status_code == 200, response.text
    kinds = {item["key"]: item for item in response.json()["kinds"]}
    assert set(kinds) == EXPECTED

    orders = kinds["orders"]
    assert len(orders["columns"]) == 35
    assert orders["columns"][0]["cn"] == "提交人"
    assert orders["required"] is True

    packing = kinds["packing"]
    assert packing["optional"] is True
    assert packing["required"] is False

    quotes = kinds["quotes"]
    assert quotes["multi"] is True
    assert any(column["note"] for column in quotes["columns"])
