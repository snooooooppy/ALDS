"""P0/T04: concurrent edits to one public revision must have exactly one winner."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient


def test_simultaneous_master_saves_stay_consistent(client: TestClient) -> None:
    master = "/api/v1/master"
    revision = client.get(master).raise_for_status().json()["revision"]
    count = client.get(master + "/logs").raise_for_status().json()["total"]
    ready = Barrier(2, timeout=15)

    def edit(name: str) -> tuple[int, str]:
        # The fixture owns the one application lifespan. Simulate independent browsers.
        browser = TestClient(client.app, base_url=str(client.base_url))
        try:
            token = browser.get("/api/v1/session").raise_for_status().json()["token"]
            draft = browser.get(master).raise_for_status().json()
            assert draft["revision"] == revision
            draft["data"]["pv"][0]["name"] = name
            ready.wait()
            response = browser.put(
                master,
                headers={"X-ALDS-Token": token, "X-ALDS-Workspace": draft["workspace"]},
                json={"revision": revision, "data": draft["data"]},
            )
            if response.status_code == 409:
                assert response.json()["code"] == "STALE_DATA"
            else:
                response.raise_for_status()
            return response.status_code, name
        finally:
            browser.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(edit, ["合成产品甲", "合成产品乙"]))
    assert [status for status, _ in results] == [200, 409]
    saved = client.get(master).raise_for_status().json()
    log = client.get(master + "/logs").raise_for_status().json()
    assert saved["revision"] != revision
    assert log["total"] == count + 1
    assert log["items"][0]["after"] == saved["data"]["pv"][0]
    assert saved["data"]["pv"][0]["name"] == results[0][1]
