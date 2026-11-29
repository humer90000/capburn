import os

import pytest

from backend.run_job import make_captions

WORDS = [
    {"text": "Look", "start": 0.1, "end": 0.3},
    {"text": "the", "start": 0.3, "end": 0.5},
    {"text": "price", "start": 0.5, "end": 0.8},
    {"text": "is", "start": 0.8, "end": 1.0},
    {"text": "400.", "start": 1.0, "end": 1.4},
    {"text": "After", "start": 1.6, "end": 1.9},
    {"text": "that", "start": 1.9, "end": 2.1},
    {"text": "it", "start": 2.1, "end": 2.2},
    {"text": "gets", "start": 2.2, "end": 2.4},
    {"text": "dull.", "start": 2.4, "end": 2.7},
]


def _cfg(**extra):
    cfg = {"kind": "ollama", "model": "", "api_key": "", "whisper_model": "tiny", "opener_sec": 2}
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


def test_rule_when_model_empty(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = _grab(monkeypatch)
    saved, opener = make_captions(
        str(src), _cfg(), str(out), hear=lambda path, size: WORDS
    )
    assert saved == str(out)
    assert opener.startswith("Look the")
    assert "Hook" in grabbed["ass"]
    assert list(tmp_path.glob("cap-*.ass")) == []


def test_drops_line_model_invented(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = _grab(monkeypatch)

    class Loud:
        def __init__(self, cfg):
            pass

        def complete(self, prompt):
            return "this was not in the video"

    _saved, opener = make_captions(
        str(src),
        _cfg(model="qwen"),
        str(out),
        hear=lambda path, size: WORDS,
        talker_cls=Loud,
    )
    assert "400" in opener
    assert "not in the video" not in grabbed["ass"]


def test_keeps_spoken_line(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    _grab(monkeypatch)

    class Quiet:
        def __init__(self, cfg):
            pass

        def complete(self, prompt):
            return "After that it gets dull."

    _saved, opener = make_captions(
        str(src),
        _cfg(model="qwen"),
        str(out),
        hear=lambda path, size: WORDS,
        talker_cls=Quiet,
    )
    assert opener == "After that it gets dull."


def test_model_down_still_writes(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    _grab(monkeypatch)

    class Down:
        def __init__(self, cfg):
            pass

        def complete(self, prompt):
            raise RuntimeError("model is down")

    _saved, opener = make_captions(
        str(src),
        _cfg(model="qwen"),
        str(out),
        hear=lambda path, size: WORDS,
        talker_cls=Down,
    )
    assert opener
    assert out.read_bytes() == b"ok"


def test_top_line_off_skips_the_model(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = _grab(monkeypatch)

    class ShouldNot:
        def __init__(self, cfg):
            pass

        def complete(self, prompt):
            raise AssertionError("model called")

    _saved, opener = make_captions(
        str(src),
        _cfg(model="qwen", show_opener=False, word_color="#40e0ff", word_place="top"),
        str(out),
        hear=lambda path, size: WORDS,
        talker_cls=ShouldNot,
    )
    assert opener == ""
    assert ",Hook," not in grabbed["ass"]
    assert "&H00FFE040" in grabbed["ass"]
    assert ",8,40,40,90,1" in grabbed["ass"]


def test_ass_gone_if_ffmpeg_fails(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"

    def boom(video, ass, dst):
        raise RuntimeError("ffmpeg: missing")

    monkeypatch.setattr("backend.run_job.burn", boom)
    with pytest.raises(RuntimeError):
        make_captions(str(src), _cfg(), str(out), hear=lambda path, size: WORDS)
    assert list(tmp_path.glob("cap-*.ass")) == []
    assert os.path.isfile(src)
