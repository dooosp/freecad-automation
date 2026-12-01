from pathlib import Path

from fastapi.testclient import TestClient

from manufacturing_vision_studio.api import create_app
from manufacturing_vision_studio.config import Settings


def test_inspection_history_follows_part_and_design_revision(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path)))
    demo = client.post("/api/demo")
    assert demo.status_code == 200
    original = demo.json()
    inspected = original["case"]["case_id"]
    part = "MVS-DEMO-001"

    def new_case(part_id: str, revision: str) -> str:
        response = client.post("/api/cases", json={"part_id": part_id, "cad_revision": revision})
        assert response.status_code == 201
        return str(response.json()["case"]["case_id"])

    second = new_case(part, "rev-A")
    changed = new_case(part, "rev-B")
    other = new_case("OTHER", "rev-A")
    a = f"/api/v1/parts/{part}/revisions/rev-A/cases"
    b = f"/api/v1/parts/{part}/revisions/rev-B/cases"

    for route, expected in [(a, {inspected, second}), (b, {changed}), (a, {inspected, second})]:
        response = client.get(route)
        assert response.status_code == 200
        assert {row["case_id"] for row in response.json()["items"]} == expected

    assert client.get(f"{a}/{inspected}").json() == original
    assert {d["decision"] for d in original["dispositions"]} == {"accept", "reject"}
    for route, case_id in [(b, inspected), (a, changed), (a, other)]:
        response = client.get(f"{route}/{case_id}")
        assert response.status_code == 404
        assert set(response.json()) == {"error"}
    assert client.get(f"{b}/{changed}").json()["dispositions"] == []
    assert len(client.get("/api/cases").json()["items"]) == 4


def test_unknown_design_revision_has_empty_history(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path)))
    response = client.get("/api/v1/parts/BRACKET/revisions/A/cases")
    assert response.status_code == 200
    assert response.json() == {"items": []}
    assert client.get("/api/cases").json() == {"items": []}
