import json
import os

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.burn import burn, write_ass
from backend.cli import main
from backend.run_job import make_captions
from backend.store import load, save
from backend.words import keep_if_spoken


WORDS = [
    {"text": "Look", "start": 0.1, "end": 0.3},
    {"text": "the", "start": 0.3, "end": 0.5},
    {"text": "price", "start": 0.5, "end": 0.8},
    {"text": "is", "start": 0.8, "end": 1.0},
    {"text": "400.", "start": 1.0, "end": 1.4},
    {"text": r"a{b}", "start": 2.0, "end": 1.5},
]


def _cfg(**extra):
    cfg = {
        "kind": "ollama",
        "model": "",
        "api_key": "",
        "whisper_model": "tiny",
        "opener_sec": 2,
        "show_opener": True,
        "word_color": "#ffffff",
        "opener_color": "#ffe500",
        "word_place": "middle",
    }
    cfg.update(extra)
    return cfg


def _grab(monkeypatch):
    grabbed = {}

    def fake_burn(video, ass, dst):
        grabbed["ass"] = open(ass, encoding="utf-8").read()
        with open(dst, "wb") as f:
            f.write(b"ok")

    monkeypatch.setattr("backend.run_job.burn", fake_burn)
    return grabbed


def test_zero_seconds_stays_zero(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = _grab(monkeypatch)
    make_captions(
        str(src),
        _cfg(opener_sec=0),
        str(out),
        hear=lambda path, size: WORDS,
    )
    assert "0:00:00.00,Hook," in grabbed["ass"]
    assert "0:00:02.00,Hook," not in grabbed["ass"]


def test_bad_seconds_and_backwards_word(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(str(path), WORDS, "price is 400", "nope", {"opener_color": "#0f0"})
    text = path.read_text(encoding="utf-8")
    # short green, not the white that is already in the style
    assert "&H0000FF00" in text
    # the brace word was timed backwards; it still has to start before it ends
    line = [ln for ln in text.splitlines() if r"a\{b\}" in ln][0]
    start, end = line.split(",")[1:3]
    assert start <= end


def test_places_and_a_turned_off_line(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [{"text": "hello", "start": 0.2, "end": 0.4}],
        "price is 400",
        1.5,
        {"word_place": "top-left", "word_color": "#40e0ff", "show_opener": True},
    )
    text = path.read_text(encoding="utf-8")
    assert "0:00:01.50,Hook," in text
    assert ",7,40,40,170,1" in text
    assert "&H00FFE040" in text

    write_ass(
        str(path),
        [{"text": "hello", "start": 0.2, "end": 0.4}],
        "price is 400",
        2,
        {"word_place": "bottom-right", "show_opener": "off"},
    )
    text = path.read_text(encoding="utf-8")
    assert ",Hook," not in text
    assert ",3,40,40,120,1" in text


def test_model_that_talks_around_the_line(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = _grab(monkeypatch)
    said = "Look the price is 400. After that it gets dull."

    class Chatty:
        def __init__(self, cfg):
            pass

        def complete(self, prompt):
            return 'Sure — "After that it gets dull." Hope that helps.'

    _saved, opener = make_captions(
        str(src),
        _cfg(kind="lmstudio", model="qwen", show_opener="off"),
        str(out),
        hear=lambda path, size: WORDS,
        talker_cls=Chatty,
    )
    assert opener == ""
    assert "Hope that helps" not in grabbed["ass"]
    assert keep_if_spoken('"price is 400"', said) == "price is 400"


def test_broken_settings_file(monkeypatch, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr("backend.store.PATH", str(path))
    cfg = load()
    assert cfg["whisper_model"] == "small"
    assert cfg["show_opener"] is True

    path.write_text(json.dumps(["nope"]), encoding="utf-8")
    assert load()["word_place"] == "middle"

    saved = save(
        {
            "opener_sec": -4,
            "word_color": "#abc",
            "word_place": "TOP",
            "show_opener": "no",
        }
    )
    assert saved["opener_sec"] == 0
    assert saved["word_color"] == "#aabbcc"
    assert saved["word_place"] == "top"
    assert saved["show_opener"] is False


def test_settings_follow_the_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("CAPBURN_DATA", str(tmp_path))
    save({"model": "qa-model"})
    assert (tmp_path / "settings.json").is_file()
    assert load()["model"] == "qa-model"


def test_ffmpeg_bin_can_be_pointed(monkeypatch, tmp_path):
    seen = {}

    def fake(cmd, **_kw):
        seen["bin"] = cmd[0]

        class P:
            returncode = 0
            stderr = ""

        return P()

    monkeypatch.setenv("CAPBURN_FFMPEG", r"D:\apps\ffmpeg.exe")

    def grab(cmd, **_kw):
        seen["cmd"] = cmd
        return fake(cmd, **_kw)

    monkeypatch.setattr("backend.burn.subprocess.run", grab)
    burn(str(tmp_path / "in.mp4"), str(tmp_path / "a.ass"), str(tmp_path / "out.mp4"))
    assert seen["bin"] == r"D:\apps\ffmpeg.exe"
    assert "comment=Made with capburn" in seen["cmd"]
    assert seen["cmd"][-1].endswith("out.mp4")


def test_cli_and_a_failed_job(monkeypatch, tmp_path, capsys):
    src = tmp_path / "talk.mp4"
    src.write_bytes(b"x")
    monkeypatch.setattr("backend.cli.load", lambda: _cfg())

    def fake_job(src_path, cfg, dst, on_progress=None, **_extra):
        if not os.path.isfile(src_path):
            raise FileNotFoundError(src_path)
        return dst, "Look the price is 400."

    monkeypatch.setattr("backend.cli.make_captions", fake_job)
    assert main([str(src)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].endswith("talk-caps.mp4")
    assert "400" in lines[1]

    missing = tmp_path / "gone.mp4"
    assert main([str(missing)]) == 1
    assert "no file" in capsys.readouterr().out

    monkeypatch.setattr("backend.store.PATH", str(tmp_path / "settings.json"))

    def boom(video_path, cfg, out_path, **_extra):
        raise RuntimeError("ffmpeg: missing")

    monkeypatch.setattr("backend.api.make_captions", boom)
    with TestClient(create_app()) as client:
        res = client.post("/captions", json={"path": str(tmp_path)})
        assert res.status_code == 400
        job = client.post("/captions", json={"path": str(src)}).json()
        status = ""
        err = ""
        for _ in range(30):
            body = client.get("/captions/" + job["id"]).json()
            status = body["status"]
            err = body.get("error") or ""
            if status != "running":
                break
        assert status == "error"
        assert err == "ffmpeg: missing"


def test_desktop_prints_port_and_answers():
    import socket
    import subprocess
    import sys
    import urllib.request

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = os.environ.copy()
    env["CAPBURN_PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "-m", "backend.desktop_main"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=env,
    )
    try:
        line = proc.stdout.readline().strip()
        assert line == "PORT=%s" % port
        with urllib.request.urlopen(
            "http://127.0.0.1:%s/health" % port, timeout=8
        ) as resp:
            body = resp.read().decode("utf-8")
        assert '"ok":true' in body.replace(" ", "") or '"ok": true' in body
    finally:
        proc.kill()
        proc.wait(timeout=8)
