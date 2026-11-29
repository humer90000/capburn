import os

import pytest

from backend.burn import filter_complex, frame_for, srt_time, write_ass, write_srt
from backend.pick import list_videos, paths_from_nulls
from backend.run_job import make_captions, speech_language
from backend.words import (
    apply_dictionary,
    filler_spans,
    keep_ranges,
    pause_spans,
    retake_spans,
    review,
    shift_words,
)


def test_dictionary_rewrites_and_can_drop():
    words = [
        {"text": "on", "start": 0.0, "end": 0.2},
        {"text": "NBC,", "start": 0.2, "end": 0.5},
        {"text": "news", "start": 0.5, "end": 0.8},
        {"text": "um", "start": 0.9, "end": 1.1},
    ]
    out = apply_dictionary(words, "NBC=N.B.C.\num=\n# skip\n")
    assert [w["text"] for w in out] == ["on", "N.B.C.", "news"]


def test_fillers_keep_like_soft():
    words = [
        {"text": "Power", "start": 0.0, "end": 0.3},
        {"text": "is", "start": 0.3, "end": 0.4},
        {"text": "um", "start": 0.5, "end": 0.7},
        {"text": "out.", "start": 0.8, "end": 1.1},
        {"text": "You", "start": 1.3, "end": 1.5},
        {"text": "know,", "start": 1.5, "end": 1.7},
        {"text": "crews", "start": 1.8, "end": 2.1},
        {"text": "like", "start": 2.2, "end": 2.4},
        {"text": "the", "start": 2.5, "end": 2.6},
        {"text": "the", "start": 2.6, "end": 2.8},
        {"text": "day.", "start": 2.8, "end": 3.1},
    ]
    spans = filler_spans(words)
    by_text = {s["text"].lower(): s for s in spans}
    assert by_text["um"]["soft"] is False
    assert by_text["you know,"]["soft"] is True or by_text["you know"]["soft"] is True
    assert by_text["like"]["soft"] is True
    assert any(s["soft"] and s["text"].lower() == "the" for s in spans)
    assert "power" not in by_text


def test_pause_and_retake():
    words = [
        {"text": "The", "start": 0.0, "end": 0.2},
        {"text": "bridge", "start": 0.2, "end": 0.5},
        {"text": "is", "start": 0.5, "end": 0.6},
        {"text": "closed", "start": 0.6, "end": 0.9},
        {"text": "today.", "start": 0.9, "end": 1.2},
        {"text": "The", "start": 2.4, "end": 2.6},
        {"text": "bridge", "start": 2.6, "end": 2.9},
        {"text": "is", "start": 2.9, "end": 3.0},
        {"text": "closed", "start": 3.0, "end": 3.3},
        {"text": "today.", "start": 3.3, "end": 3.6},
        {"text": "Crews", "start": 3.8, "end": 4.1},
        {"text": "let", "start": 4.1, "end": 4.3},
        {"text": "me", "start": 4.3, "end": 4.4},
        {"text": "start", "start": 4.4, "end": 4.6},
        {"text": "again.", "start": 4.6, "end": 4.9},
    ]
    holes = pause_spans(words, 0.6, 5)
    assert any(h["start"] == 1.2 and h["end"] == 2.4 for h in holes)
    takes = retake_spans(words)
    assert takes[0]["text"].startswith("The bridge")
    assert any("start again" in t["text"] for t in takes)
    # a different sentence is not a retake on its own
    lone = retake_spans(
        [
            {"text": "Power", "start": 0, "end": 0.3},
            {"text": "is", "start": 0.3, "end": 0.4},
            {"text": "still", "start": 0.4, "end": 0.6},
            {"text": "out.", "start": 0.6, "end": 0.9},
            {"text": "Crews", "start": 1.0, "end": 1.2},
            {"text": "are", "start": 1.2, "end": 1.3},
            {"text": "on", "start": 1.3, "end": 1.4},
            {"text": "site.", "start": 1.4, "end": 1.7},
        ]
    )
    assert lone == []


def test_shift_drops_the_filler():
    words = [
        {"text": "um", "start": 0.0, "end": 0.4},
        {"text": "Hello", "start": 0.5, "end": 1.0},
    ]
    keeps = keep_ranges(1.2, [{"start": 0.0, "end": 0.44}])
    out = shift_words(words, keeps)
    assert [w["text"] for w in out] == ["Hello"]
    assert out[0]["start"] < 0.2


def test_review_applies_the_dictionary():
    got = review(
        [{"text": "NBC", "start": 0.1, "end": 0.4}],
        0.6,
        1,
        "NBC=N.B.C.",
    )
    assert got["words"][0]["text"] == "N.B.C."


def test_language_lock():
    assert speech_language({"kind": "none", "model": "qwen"}) == "en"
    assert speech_language({"kind": "ollama", "model": ""}) == "en"
    assert speech_language({"kind": "ollama", "model": "qwen"}) is None
    assert speech_language({"kind": "cloud", "model": "m", "api_key": ""}) == "en"
    assert speech_language({"kind": "cloud", "model": "m", "api_key": "k"}) is None


def test_pop_and_presets(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [
            {"text": "Hello", "start": 0.2, "end": 0.5},
            {"text": "there", "start": 0.5, "end": 0.8},
        ],
        "Hello",
        1,
        {"style": "pop", "preset": "youtube", "word_place": "bottom", "keywords": "there"},
    )
    text = path.read_text(encoding="utf-8")
    assert "PlayResX: 1920" in text
    assert "PlayResY: 1080" in text
    assert r"{\c" in text
    assert "Hello there" in text or "Hello" in text and "there" in text
    wide = frame_for({"preset": "shorts"})
    assert wide[0] == 1080 and wide[1] == 1920
    write_ass(
        str(path),
        [{"text": "Hi", "start": 0.1, "end": 0.3}],
        "",
        1,
        {"preset": "original", "width": 1280, "height": 720, "word_place": "bottom"},
    )
    original = path.read_text(encoding="utf-8")
    assert "PlayResX: 1280" in original
    assert "PlayResY: 720" in original


def test_shorts_margin_clears_the_buttons(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [{"text": "Hi", "start": 0.1, "end": 0.4}],
        "",
        1,
        {"preset": "tiktok", "word_place": "bottom", "show_opener": False},
    )
    text = path.read_text(encoding="utf-8")
    assert ",2,40,40,360,1" in text


def test_srt_cue(tmp_path):
    path = tmp_path / "cap.srt"
    write_srt(
        str(path),
        [
            {"text": "Hello", "start": 0.1, "end": 0.4},
            {"text": "there.", "start": 0.4, "end": 0.8},
        ],
    )
    text = path.read_text(encoding="utf-8")
    assert "00:00:00,100 --> 00:00:00,800" in text
    assert "Hello there." in text
    assert srt_time(65.2) == "00:01:05,200"


def test_vertical_graph_crops():
    graph, audio = filter_complex(
        [{"start": 0.0, "end": 1.0}, {"start": 1.4, "end": 2.0}],
        "shorts",
        r"C:\clips\a.ass",
        True,
        True,
    )
    assert "crop=1080:1920" in graph
    assert "loudnorm" in graph
    assert audio == "[a]"
    assert r"\:" in graph


def test_edited_words_and_a_cut(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = {}

    def fake_export(video, ass, dst, **kw):
        grabbed["ass"] = open(ass, encoding="utf-8").read()
        grabbed["keeps"] = kw.get("keeps")
        grabbed["loudness"] = kw.get("loudness")
        with open(dst, "wb") as f:
            f.write(b"ok")

    def no_burn(*_a, **_k):
        raise AssertionError("plain burn")

    monkeypatch.setattr("backend.run_job.export_video", fake_export)
    monkeypatch.setattr("backend.run_job.burn", no_burn)
    saved, opener = make_captions(
        str(src),
        {"kind": "none", "show_opener": True, "opener_sec": 1, "loudness": True, "save_subs": True},
        str(out),
        words=[
            {"text": "um", "start": 0.0, "end": 0.3},
            {"text": "Hello.", "start": 0.4, "end": 0.8},
        ],
        opener="Hello.",
        cuts=[{"start": 0.0, "end": 0.3, "kind": "filler"}],
        hear=lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("heard")),
    )
    assert saved == str(out)
    assert opener == "Hello."
    assert "um" not in grabbed["ass"].split("Events")[-1]
    assert "Hello." in grabbed["ass"]
    assert grabbed["loudness"] is True
    assert (tmp_path / "out.srt").is_file()
    assert (tmp_path / "out.vtt").is_file()
    assert (tmp_path / "out.ass").is_file()


def test_english_until_a_model_is_connected(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    seen = {}

    def fake(path, size, language="en", on_progress=None, initial_prompt=None):
        seen["language"] = language
        return [{"text": "Hello.", "start": 0.1, "end": 0.4}]

    def burn(video, ass, dst, **_k):
        with open(dst, "wb") as f:
            f.write(b"ok")

    monkeypatch.setattr("backend.run_job.burn", burn)
    make_captions(str(src), {"kind": "none", "model": ""}, str(out), hear=fake)
    assert seen["language"] == "en"

    class Quiet:
        def __init__(self, cfg):
            pass

        def complete(self, prompt):
            return "Hello."

    make_captions(
        str(src),
        {"kind": "ollama", "model": "qwen"},
        str(out),
        hear=fake,
        talker_cls=Quiet,
    )
    assert seen["language"] is None


def test_use_fillers_without_a_review(monkeypatch, tmp_path):
    src = tmp_path / "in.mp4"
    src.write_bytes(b"x")
    out = tmp_path / "out.mp4"
    grabbed = {}

    def fake_export(video, ass, dst, **_k):
        grabbed["ass"] = open(ass, encoding="utf-8").read()
        with open(dst, "wb") as f:
            f.write(b"ok")

    monkeypatch.setattr("backend.run_job.export_video", fake_export)
    monkeypatch.setattr("backend.run_job.burn", lambda *a, **k: (_ for _ in ()).throw(AssertionError("burn")))
    make_captions(
        str(src),
        {"kind": "none", "use_fillers": True, "show_opener": False, "duration": 1.2},
        str(out),
        words=[
            {"text": "um", "start": 0.1, "end": 0.3},
            {"text": "Hello.", "start": 0.4, "end": 0.8},
        ],
        opener="",
    )
    assert "Hello." in grabbed["ass"]
    body = grabbed["ass"].split("[Events]", 1)[-1]
    assert "\num\n" not in body and ",um" not in body.split("Dialogue: 0")[-1]


def test_paths_and_folder(tmp_path):
    blob = "C:\\clips\0a.mp4\0b.mov\0\0"
    assert paths_from_nulls(blob) == [os.path.join("C:\\clips", "a.mp4"), os.path.join("C:\\clips", "b.mov")]
    assert paths_from_nulls("C:\\clips\\one.mp4\0\0") == ["C:\\clips\\one.mp4"]
    (tmp_path / "a.mp4").write_bytes(b"x")
    (tmp_path / "note.txt").write_text("no", encoding="utf-8")
    (tmp_path / "b.MKV").write_bytes(b"x")
    found = list_videos(str(tmp_path))
    assert len(found) == 2
    assert list_videos(str(tmp_path / "missing")) == []


def test_plan_and_read(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from backend.api import create_app

    monkeypatch.setattr("backend.store.PATH", str(tmp_path / "settings.json"))
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")

    def fake(path, cfg, on_progress=None, hear=None, talker_cls=None):
        if on_progress:
            on_progress(50, "Reading speech")
        return {
            "words": [{"text": "Hello", "start": 0.1, "end": 0.4}],
            "opener": "Hello",
            "duration": 1,
            "width": 1280,
            "height": 720,
            "language": "en",
        }

    monkeypatch.setattr("backend.api.read_speech", fake)
    with TestClient(create_app()) as client:
        plan = client.post(
            "/plan",
            json={
                "words": [
                    {"text": "um", "start": 0.1, "end": 0.3},
                    {"text": "Hi.", "start": 0.4, "end": 0.6},
                ],
                "pause_sec": 0.6,
                "dictionary": "",
                "duration": 1,
            },
        )
        assert plan.status_code == 200
        assert plan.json()["fillers"][0]["text"] == "um"
        res = client.post("/read", json={"path": str(video)})
        assert res.status_code == 200
        job_id = res.json()["id"]
        job = {}
        for _ in range(30):
            job = client.get("/captions/" + job_id).json()
            if job["status"] != "running":
                break
        assert job["status"] == "done"
        assert job["words"][0]["text"] == "Hello"
        assert job["progress"] == 100
        assert job["width"] == 1280


def test_burn_and_cut_a_generated_clip(tmp_path):
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("ffmpeg is not on PATH")
    src = tmp_path / "talk.mp4"
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=320x180:d=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-shortest",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(src),
    ]
    made = subprocess.run(cmd, capture_output=True, text=True)
    if made.returncode != 0:
        pytest.skip("could not build a test clip")
    out = tmp_path / "talk-caps.mp4"
    words = [
        {"text": "Hello", "start": 0.2, "end": 0.5},
        {"text": "um", "start": 0.6, "end": 0.8},
        {"text": "there.", "start": 1.2, "end": 1.6},
    ]
    seen = []

    def on_progress(pct, stage):
        seen.append((pct, stage))

    make_captions(
        str(src),
        {
            "kind": "none",
            "style": "pop",
            "preset": "original",
            "show_opener": True,
            "opener_sec": 1,
            "word_place": "bottom",
            "save_subs": True,
        },
        str(out),
        words=words,
        opener="Hello there.",
        cuts=[{"start": 0.6, "end": 0.8, "kind": "filler"}],
        on_progress=on_progress,
    )
    assert out.is_file() and out.stat().st_size > 1000
    assert (tmp_path / "talk-caps.srt").is_file()
    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    duration = float(probe.stdout.strip())
    assert 1.4 < duration < 1.95
    tags = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format_tags=title,comment",
            "-of",
            "default=nw=1",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert tags.stdout.count("Made with capburn") >= 2
    assert seen[-1][0] == 100
    assert any(stage == "Encoding" for _pct, stage in seen)


def test_marked_word_keeps_its_colour(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [
            {"text": "Mark", "start": 0.2, "end": 0.5, "color": "#ff5100"},
            {"text": "is", "start": 0.5, "end": 0.7},
            {"text": "Maryland", "start": 0.7, "end": 1.1, "color": "#ff5100"},
        ],
        "",
        1,
        {
            "style": "shake",
            "show_opener": False,
            "opener_color": "#ffe500",
            "word_color": "#7d1748",
            "spoken_color": "#ffffff",
        },
    )
    text = path.read_text(encoding="utf-8")
    assert text.count("&H000051FF") >= 2
    for line in text.splitlines():
        if "Mark" in line or "Maryland" in line:
            assert "&H0000E5FF" not in line
    # "is" has no colour of its own, and on this style it is the word being read
    plain = [ln for ln in text.splitlines() if ln.endswith("is")]
    assert plain and "&H00FFFFFF" in plain[0]
    assert "&H0000E5FF" not in plain[0]


def test_line_goes_back_to_the_word_colour(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [
            {"text": "Power", "start": 0.1, "end": 0.4},
            {"text": "is", "start": 0.4, "end": 0.6, "color": "#0000ff"},
            {"text": "out", "start": 0.6, "end": 0.9},
        ],
        "Tonight",
        2,
        {
            "style": "line",
            "word_color": "#ff0000",
            "spoken_color": "#ffffff",
            "opener_color": "#00ff00",
        },
    )
    text = path.read_text(encoding="utf-8")
    hook = [ln for ln in text.splitlines() if ln.startswith("Style: Hook")][0]
    assert "&H0000FF00" in hook
    assert "Tonight" in text
    rows = [ln for ln in text.splitlines() if "Power" in ln and "out" in ln]
    assert len(rows) == 3
    assert r"{\c&H00FFFFFF&}Power" in rows[0]
    assert r"{\c&H00FF0000&}is" in rows[0]
    assert r"{\c&H000000FF&}out" in rows[0]
    assert r"{\c&H000000FF&}Power" in rows[1]
    assert r"{\c&H00FFFFFF&}is" in rows[1]
    assert r"{\c&H00FF0000&}is" in rows[2]
    assert r"{\c&H00FFFFFF&}out" in rows[2]
    assert "&H0000FF00" not in rows[0]


def test_a_word_colour_survives_the_cut():
    from backend.words import as_words

    words = [
        {"text": "Power", "start": 0.0, "end": 0.4, "color": "#ff0000"},
        {"text": "is", "start": 0.4, "end": 0.6, "color": "nope"},
        {"text": "out.", "start": 0.6, "end": 0.9},
    ]
    kept = as_words(words)
    assert kept[0]["color"] == "#ff0000"
    assert "color" not in kept[1]
    shifted = shift_words(words, [{"start": 0.0, "end": 1.0}])
    assert shifted[0]["color"] == "#ff0000"
    assert "color" not in shifted[1]


def test_bounce_and_karaoke(tmp_path):
    from backend.store import _tidy

    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [
            {"text": "Power", "start": 0.1, "end": 0.4},
            {"text": "is", "start": 0.4, "end": 0.6},
        ],
        "",
        1,
        {"style": "bounce", "show_opener": False},
    )
    text = path.read_text(encoding="utf-8")
    assert r"\fscx" in text and r"\t(" in text
    assert "Power" in text
    write_ass(
        str(path),
        [
            {"text": "Power", "start": 0.1, "end": 0.4},
            {"text": "is", "start": 0.4, "end": 0.6},
            {"text": "out", "start": 0.6, "end": 0.9},
            {"text": "now", "start": 0.9, "end": 1.2},
        ],
        "",
        1,
        {"style": "karaoke", "show_opener": False, "keywords": "out"},
    )
    karaoke = path.read_text(encoding="utf-8")
    assert r"\alpha" in karaoke
    assert _tidy({"style": "bounce"})["style"] == "bounce"
    assert _tidy({"style": "nope"})["style"] == "pop"


def test_cached_model_does_not_pretend_to_download(monkeypatch):
    import backend.hear as hear

    notes = []
    monkeypatch.setattr(hear, "_ready", lambda size: "C:/models/small")
    monkeypatch.setattr(hear, "_loaded", {})

    def fetch(*_a, **_k):
        raise AssertionError("fetched")

    monkeypatch.setattr(hear, "_fetch", fetch)

    class Fake:
        def transcribe(self, _path, **_kwargs):
            return [], type("Info", (), {"language": "en"})()

    monkeypatch.setattr("faster_whisper.WhisperModel", lambda *_a, **_k: Fake())
    hear.transcribe("clip.mp4", "small", on_progress=lambda _pct, stage: notes.append(stage))
    assert notes[0] == "Loading the speech model"
    assert "Downloading the speech model" not in notes


def test_missing_model_says_downloading(monkeypatch):
    import backend.hear as hear

    notes = []
    monkeypatch.setattr(hear, "_ready", lambda size: "")
    monkeypatch.setattr(hear, "_loaded", {})

    def fetch(_size, on_progress):
        on_progress(12, "Downloading the speech model")
        return "C:/models/medium"

    monkeypatch.setattr(hear, "_fetch", fetch)

    class Seg:
        text = "Power"
        start = 0.0
        end = 0.4
        words = None

    class Fake:
        def transcribe(self, _path, **_kwargs):
            return [Seg()], type("Info", (), {"language": "en"})()

    monkeypatch.setattr("faster_whisper.WhisperModel", lambda *_a, **_k: Fake())
    hear.transcribe("clip.mp4", "medium", on_progress=lambda pct, stage: notes.append((pct, stage)))
    assert notes[0] == (1, "Downloading the medium speech model")
    assert (40, "Loading the speech model") in notes
    assert notes[-1][1] == "Reading speech"
    assert notes[-1][0] >= 45
