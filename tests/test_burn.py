from backend.burn import ass_filter, ass_time, escape_ass, write_ass


def test_time_roll():
    assert ass_time(0) == "0:00:00.00"
    assert ass_time(65.2) == "0:01:05.20"
    assert ass_time(-1) == "0:00:00.00"


def test_escape():
    assert r"\{" in escape_ass("{x}")
    assert "\n" not in escape_ass("a\nb")


def test_filter_escapes_drive():
    filt = ass_filter(r"C:\clips\a.ass")
    assert filt.startswith("ass='")
    assert r"\:" in filt
    assert "\\" not in filt.replace(r"\:", "").replace(r"\,", "").replace(r"\'", "")


def test_write_ass(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [{"text": "hello", "start": 0.2, "end": 0.5}],
        "price is 400",
        2,
    )
    text = path.read_text(encoding="utf-8")
    assert "Style: Hook" in text
    assert "price is 400" in text
    assert "hello" in text
    assert "0:00:00.20" in text
    assert "&H00FFFFFF" in text
    assert ",5,40,40,80,1" in text


def test_write_ass_moves_the_word(tmp_path):
    path = tmp_path / "cap.ass"
    write_ass(
        str(path),
        [{"text": "hello", "start": 0.2, "end": 0.5}],
        "price is 400",
        2,
        {"show_opener": False, "word_color": "#40e0ff", "word_place": "bottom"},
    )
    text = path.read_text(encoding="utf-8")
    assert "price is 400" not in text
    assert "hello" in text
    assert ",Hook," not in text
    assert "&H00FFE040" in text
    assert ",2,40,40,120,1" in text
