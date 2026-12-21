from fastapi.testclient import TestClient

from commercial.application import create_app


def test_temporary_workspaces_and_token_isolation(tmp_path):
    client = TestClient(create_app(tmp_path), base_url="http://testserver/api/v1/")
    original = client.get("workspace").json()
    live = {"X-Commercial-Token": original["token"]}
    assert client.post("sample").status_code == 403
    keys = [client.post("sample", headers=live).json()["id"] for _ in range(2)]
    params = {"sample_id": keys[0]}
    sample = client.get("workspace", params=params).json()
    assert len(sample["history"]) == 4
    demo = {"X-Commercial-Token": sample["token"]}
    tables = sample["masters"]
    tables["tables"]["产品"][0]["品名"] = "试改"
    assert client.put("masters", headers=demo, json=tables).status_code == 403
    assert client.put("masters", params=params, headers=demo, json=tables).status_code == 200
    assert client.get("workspace", params={"sample_id": keys[1]}).json()["masters"]["version"] == 1
    batch = client.get("batches/" + sample["history"][0]["id"], params=params).json()
    url = "sources/" + batch["sources"][0]
    assert client.get(url, params=params).content.startswith(b"PK")
    assert client.get(url).status_code == 404
    new = client.post("sample", headers=demo, params=params).json()["id"]
    assert client.get("workspace", params=params).status_code == 410
    params = {"sample_id": new}
    reset = client.get("workspace", params=params).json()
    assert reset["masters"]["version"] == 1
    assert client.post(
        "sample/exit", params=params, headers={"X-Commercial-Token": reset["token"]}
    ).is_success
    assert client.get("workspace", params=params).status_code == 410
    assert client.get("workspace").json() == original
