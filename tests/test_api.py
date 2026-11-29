import json

from fastapi.testclient import TestClient

from backend.api import create_app


BODY = {
    "kind": "cloud",
    "base_url": "https://example.test/v1",
    "api_key": "sekret",
    "model": "m",
    "whisper_model": "small",
    "opener_sec": 2,
}


def test_fresh_settings_are_no_model(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.store.PATH", str(tmp_path / "settings.json"))
    with TestClient(create_app()) as client:
        assert client.get("/settings").json()["kind"] == "none"


def test_odd_whisper_size_becomes_small(monkeypatch, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"whisper_model": "huge"}', encoding="utf-8")
    monkeypatch.setattr("backend.store.PATH", str(path))
    with TestClient(create_app()) as client:
        assert client.get("/settings").json()["whisper_model"] == "small"


def test_odd_kind_becomes_none(monkeypatch, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"kind": "nope"}', encoding="utf-8")
    monkeypatch.setattr("backend.store.PATH", str(path))
    with TestClient(create_app()) as client:
        assert client.get("/settings").json()["kind"] == "none"


def test_pick_returns_the_path(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.store.PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr("backend.api.pick_video", lambda: r"C:\clip.mp4")
    with TestClient(create_app()) as client:
        assert client.post("/pick").json()["path"] == r"C:\clip.mp4"


def test_health():
    with TestClient(create_app()) as client:
        data = client.get("/health").json()
    assert data["ok"] is True
    assert "ffmpeg" in data


def test_key_not_echoed(monkeypatch, tmp_path):
    path = tmp_path / "settings.json"
    monkeypatch.setattr("backend.store.PATH", str(path))
    with TestClient(create_app()) as client:
        saved = client.put("/settings", json=BODY).json()
        assert saved["api_key"] == "set"
        assert client.get("/settings").json()["api_key"] == "set"
        again = dict(BODY)
        again["api_key"] = "set"
        again["model"] = "other"
        client.put("/settings", json=again)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["api_key"] == "sekret"
    assert raw["model"] == "other"


def test_look_roundtrip(monkeypatch, tmp_path):
    path = tmp_path / "settings.json"
    monkeypatch.setattr("backend.store.PATH", str(path))
    body = dict(BODY)
    body["show_opener"] = False
    body["word_color"] = "#40e0ff"
    body["opener_color"] = "nope"
    body["word_place"] = "bottom-left"
    with TestClient(create_app()) as client:
        saved = client.put("/settings", json=body).json()
        again = client.get("/settings").json()
    assert saved["show_opener"] is False
    assert saved["word_color"] == "#40e0ff"
    assert saved["opener_color"] == "#ffe500"
    assert saved["word_place"] == "bottom-left"
    assert again["word_place"] == "bottom-left"


def test_missing_file(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.store.PATH", str(tmp_path / "settings.json"))
    with TestClient(create_app()) as client:
        res = client.post("/captions", json={"path": str(tmp_path / "nope.mp4")})
        assert res.status_code == 400
        assert client.get("/captions/no-such").status_code == 404


def test_job_done(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.store.PATH", str(tmp_path / "settings.json"))
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")

    def fake(video_path, cfg, out_path, **_extra):
        if _extra.get("on_progress"):
            _extra["on_progress"](40, "Encoding")
        with open(out_path, "wb") as f:
            f.write(b"ok")
        return out_path, "price is 400"

    monkeypatch.setattr("backend.api.make_captions", fake)
    with TestClient(create_app()) as client:
        res = client.post("/captions", json={"path": str(video)})
        assert res.status_code == 200
        job_id = res.json()["id"]
        status = "running"
        opener = ""
        for _ in range(30):
            job = client.get("/captions/" + job_id).json()
            status = job["status"]
            opener = job.get("opener") or ""
            if status != "running":
                break
        assert status == "done"
        assert opener == "price is 400"
        assert job["progress"] == 100
        assert job["stage"] == "Done"
