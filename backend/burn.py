import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

from backend.words import phrase_groups


def ass_time(seconds):
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        seconds = 0
    if seconds < 0:
        seconds = 0
    cs_total = int(round(seconds * 100))
    s_total, cs = divmod(cs_total, 100)
    m_total, s = divmod(s_total, 60)
    h, m = divmod(m_total, 60)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_ass(text):
    text = text.replace("\\", r"\\")
    text = text.replace("{", r"\{").replace("}", r"\}")
    text = text.replace("\n", " ")
    return text


PLACES = {
    "bottom-left": 1,
    "bottom": 2,
    "bottom-right": 3,
    "left": 4,
    "middle": 5,
    "right": 6,
    "top-left": 7,
    "top": 8,
    "top-right": 9,
}


def ffmpeg_bin():
    return os.environ.get("CAPBURN_FFMPEG") or "ffmpeg"


def ffprobe_bin():
    ffmpeg = ffmpeg_bin()
    if os.path.isabs(ffmpeg) or os.sep in ffmpeg:
        folder = os.path.dirname(ffmpeg)
        name = "ffprobe.exe" if ffmpeg.lower().endswith(".exe") else "ffprobe"
        cand = os.path.join(folder, name)
        if os.path.isfile(cand):
            return cand
    return "ffprobe"


def media_info(path):
    cmd = [
        ffprobe_bin(),
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height",
        "-of",
        "json",
        path,
    ]
    info = {"width": 0, "height": 0, "duration": 0.0, "audio": False}
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        info["audio"] = True
        return info
    if proc.returncode != 0:
        info["audio"] = True
        return info
    try:
        import json

        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        info["audio"] = True
        return info
    try:
        info["duration"] = float((payload.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        info["duration"] = 0.0
    for stream in payload.get("streams") or []:
        if not isinstance(stream, dict):
            continue
        if stream.get("codec_type") == "audio":
            info["audio"] = True
        if stream.get("codec_type") == "video" and not info["width"]:
            try:
                info["width"] = int(stream.get("width") or 0)
                info["height"] = int(stream.get("height") or 0)
            except (TypeError, ValueError):
                info["width"] = 0
                info["height"] = 0
    return info


def stay_for(value, default=2.0):
    try:
        sec = float(value)
    except (TypeError, ValueError):
        return default
    if sec < 0:
        return 0.0
    return sec


def as_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no", "off")
    return bool(value)


def ass_colour(color, fallback="ffffff"):
    s = (color or "").strip().lower()
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3 and all(c in "0123456789abcdef" for c in s):
        s = s[0] * 2 + s[1] * 2 + s[2] * 2
    if len(s) != 6 or any(c not in "0123456789abcdef" for c in s):
        s = fallback
    return "&H00" + (s[4:6] + s[2:4] + s[0:2]).upper(), "#" + s


def frame_for(look):
    look = look or {}
    preset = (look.get("preset") or "original").strip().lower()
    if preset in ("tiktok", "reels", "shorts"):
        return 1080, 1920, "vertical", 78
    if preset == "youtube":
        return 1920, 1080, "wide", 52
    try:
        w = int(look.get("width") or 0)
        h = int(look.get("height") or 0)
    except (TypeError, ValueError):
        w, h = 0, 0
    if preset == "original" and w >= 16 and h >= 16:
        size = max(36, min(84, int(h * 0.065)))
        return w, h, "original", size
    return 1080, 1920, "plain", 78


def _margin(spot, opener, kind):
    if spot.startswith("top") and opener:
        margin = 170  # hook already uses the top edge
    elif spot.startswith("top"):
        margin = 90
    elif spot.startswith("bottom"):
        margin = 120
    else:
        margin = 80
    if kind == "vertical" and spot.startswith("bottom"):
        margin = 360  # clear the like and caption buttons
    elif kind == "wide" and spot.startswith("bottom"):
        margin = 72
    return margin


def _keywords(look):
    raw = (look or {}).get("keywords") or ""
    if isinstance(raw, (list, tuple)):
        parts = list(raw)
    else:
        parts = re.split(r"[,;\n]+", str(raw))
    return {p.strip().lower() for p in parts if str(p).strip()}


def _paint(text, colour):
    return r"{\c%s&}%s" % (colour, escape_ass(text))


def _own_colour(word):
    raw = str((word or {}).get("color") or "").strip()
    if not raw:
        return ""
    colour, stored = ass_colour(raw, "")
    if stored and len(stored) == 7:
        return colour
    return ""


def _spoken_line(group, active, word_colour, spoken, keywords, key_colour, dim=False):
    shown = [w for w in group if (w.get("text") or "").strip()]
    alone = len(shown) == 1
    bits = []
    for i, w in enumerate(group):
        token = (w.get("text") or "").strip()
        if not token:
            continue
        # rest colour is the word's own colour, or the word colour.
        # while that word is the one being read it uses the read colour, then goes back.
        # a word alone on screen keeps its own colour, so the colour you set is the one you see
        own = _own_colour(w)
        rest = own or word_colour
        if i == active and not (alone and own):
            colour = spoken
        else:
            colour = rest
        piece = _paint(token, colour)
        if dim and i != active and not own:
            piece = r"{\alpha&H99&}" + piece + r"{\alpha&H00&}"
        bits.append(piece)
    return " ".join(bits)


# whole cue moves. per-word scale inside one line is unreliable in libass
_LEAD = {
    "bounce": r"{\fscx68\fscy68\t(0,120,\fscx124\fscy124)\t(120,240,\fscx100\fscy100)}",
    "slam": r"{\fscx160\fscy160\t(0,140,\fscx100\fscy100)}",
    "rise": r"{\fscx76\fscy76\fad(140,70)\t(0,180,\fscx100\fscy100)}",
    "fade": r"{\fad(160,90)}",
    "shake": r"{\frz-8\t(0,50,\frz6)\t(50,110,\frz-3)\t(110,170,\frz0)}",
    "glow": r"{\bord8\blur1.4\t(0,160,\bord2\blur0)}",
    "beat": r"{\t(0,80,\fscx132\fscy132)\t(80,170,\fscx100\fscy100)}",
    "karaoke": r"{\fad(40,40)}",
}

_ONE = ("word", "bounce", "slam", "shake", "beat")
STYLES = ("word", "pop", "line", "karaoke", "bounce", "slam", "rise", "fade", "shake", "glow", "beat")


def _events(words, style, word_colour, spoken, keywords, key_colour):
    rows = []
    if style in _ONE:
        groups = [[w] for w in words]
    elif style == "line":
        groups = phrase_groups(words, 8)
    elif style == "karaoke":
        groups = phrase_groups(words, 4)
    else:
        groups = phrase_groups(words, 3)
    dim = style == "karaoke"
    for group in groups:
        for n, w in enumerate(group):
            text = _spoken_line(group, n, word_colour, spoken, keywords, key_colour, dim)
            if text:
                rows.append((w.get("start") or 0, w.get("end") or 0, text))
    return rows


def write_ass(path, words, opener, opener_sec=2.0, look=None):
    look = look or {}
    if not as_bool(look.get("show_opener"), True):
        opener = ""
    word_colour, _stored = ass_colour(look.get("word_color"), "ffffff")
    hook_colour, _stored = ass_colour(look.get("opener_color"), "ffe500")
    spoken_colour, _stored = ass_colour(look.get("spoken_color"), "ffffff")
    key_colour, _key_hex = ass_colour(look.get("keyword_color"), "7dff6b")
    spot = (look.get("word_place") or "middle").strip().lower()
    align = PLACES.get(spot, 5)
    if spot not in PLACES:
        spot = "middle"
    width, height, kind, font = frame_for(look)
    margin = _margin(spot, opener, kind)
    style = (look.get("style") or "word").strip().lower()
    if style not in STYLES:
        style = "word"
    keywords = _keywords(look)
    lead = _LEAD.get(style, "")
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: %d" % width,
        "PlayResY: %d" % height,
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # Style: Words,Arial,78,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,5,40,40,80,1
        "Style: Words,Arial,%d,%s,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,%d,40,40,%d,1"
        % (font, word_colour, align, margin),
        "Style: Hook,Arial,46,"
        + hook_colour
        + ",&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,2,0,8,50,50,70,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if opener:
        end = ass_time(stay_for(opener_sec))
        lines.append(
            f"Dialogue: 0,0:00:00.00,{end},Hook,,0,0,0,,{escape_ass(opener)}"
        )
    for start_s, end_s, text in _events(words, style, word_colour, spoken_colour, keywords, key_colour):
        try:
            start_s = float(start_s or 0)
        except (TypeError, ValueError):
            start_s = 0
        try:
            end_s = float(end_s or 0)
        except (TypeError, ValueError):
            end_s = start_s
        if end_s < start_s:
            end_s = start_s
        lines.append(
            "Dialogue: 1,%s,%s,Words,,0,0,0,,%s%s" % (ass_time(start_s), ass_time(end_s), lead, text)
        )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def srt_time(seconds):
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        seconds = 0
    if seconds < 0:
        seconds = 0
    ms_total = int(round(seconds * 1000))
    s_total, ms = divmod(ms_total, 1000)
    m_total, s = divmod(s_total, 60)
    h, m = divmod(m_total, 60)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def _cue_body(words):
    blocks = []
    for group in phrase_groups(words, 8):
        text = " ".join((w.get("text") or "").strip() for w in group).strip()
        if not text:
            continue
        start = float(group[0].get("start") or 0)
        end = float(group[-1].get("end") or 0)
        if end < start:
            end = start
        blocks.append((start, end, text))
    return blocks


def write_srt(path, words):
    lines = []
    for n, (start, end, text) in enumerate(_cue_body(words), start=1):
        lines.append("%d\n%s --> %s\n%s\n" % (n, srt_time(start), srt_time(end), text))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def write_vtt(path, words):
    lines = ["WEBVTT", ""]
    for start, end, text in _cue_body(words):
        a = srt_time(start).replace(",", ".")
        b = srt_time(end).replace(",", ".")
        lines.append("%s --> %s\n%s\n" % (a, b, text))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def write_sidecars(out_path, words, ass_path):
    root, _ext = os.path.splitext(out_path)
    srt = write_srt(root + ".srt", words)
    vtt = write_vtt(root + ".vtt", words)
    ass_out = root + ".ass"
    if ass_path and os.path.isfile(ass_path):
        shutil.copyfile(ass_path, ass_out)
    return [srt, vtt, ass_out]


def _num(value):
    return "%.3f" % float(value)


def video_chain(preset):
    preset = (preset or "original").strip().lower()
    if preset in ("tiktok", "reels", "shorts"):
        return "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
    if preset == "youtube":
        return "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1"
    return ""


def filter_complex(keeps, preset, ass_path, loudness, has_audio):
    chain = video_chain(preset)
    parts = []
    vlabels = []
    alabels = []
    for i, seg in enumerate(keeps):
        vlabels.append("[v%d]" % i)
        parts.append(
            "[0:v]trim=start=%s:end=%s,setpts=PTS-STARTPTS[v%d]"
            % (_num(seg["start"]), _num(seg["end"]), i)
        )
        if has_audio:
            alabels.append("[a%d]" % i)
            parts.append(
                "[0:a]atrim=start=%s:end=%s,asetpts=PTS-STARTPTS[a%d]"
                % (_num(seg["start"]), _num(seg["end"]), i)
            )
    n = len(keeps)
    if has_audio:
        mix = []
        for i in range(n):
            mix.append(vlabels[i])
            mix.append(alabels[i])
        parts.append("%sconcat=n=%d:v=1:a=1[vc][ac]" % ("".join(mix), n))
    else:
        parts.append("%sconcat=n=%d:v=1:a=0[vc]" % ("".join(vlabels), n))
    ops = [op for op in (chain, ass_filter(ass_path)) if op]
    parts.append("[vc]%s[v]" % ",".join(ops))
    audio_label = None
    if has_audio and loudness:
        parts.append("[ac]loudnorm=I=-16:TP=-1.5:LRA=11[a]")
        audio_label = "[a]"
    elif has_audio:
        audio_label = "[ac]"
    return ";".join(parts), audio_label


def _clock(hms):
    hms = (hms or "").strip()
    if not hms or hms == "N/A":
        return None
    try:
        h, m, s = hms.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    except ValueError:
        return None


def _read_progress(path, duration):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    seen = None
    for line in text.splitlines():
        if line.startswith("out_time="):
            seen = _clock(line.split("=", 1)[1])
        elif line.startswith("progress=") and line.strip() == "progress=end":
            return 100
    if seen is None or not duration:
        return None
    return max(0, min(99, int(seen / duration * 100)))


def run_ffmpeg(cmd, duration=0, on_progress=None, stage="Encoding"):
    if not on_progress:
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            err = (proc.stderr or "").strip().splitlines()
            tail = err[-1] if err else "ffmpeg failed"
            raise RuntimeError(tail)
        return
    fd, prog = tempfile.mkstemp(prefix="cap-pr-", suffix=".txt")
    os.close(fd)
    cmd = list(cmd)
    out = cmd[-1]
    cmd = cmd[:-1] + ["-progress", prog, "-nostats", out]
    proc = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
    )
    err_box = []

    def drain():
        err_box.append(proc.stderr.read() if proc.stderr else "")

    thread = threading.Thread(target=drain)
    thread.start()
    last = -1
    try:
        while proc.poll() is None:
            pct = _read_progress(prog, duration)
            if pct is not None and pct != last:
                last = pct
                on_progress(pct, stage)
            time.sleep(0.25)
        pct = _read_progress(prog, duration)
        if pct is not None and on_progress:
            on_progress(pct, stage)
    finally:
        thread.join(timeout=5)
        if os.path.exists(prog):
            os.remove(prog)
    if proc.returncode != 0:
        err = (err_box[0] if err_box else "").strip().splitlines()
        tail = err[-1] if err else "ffmpeg failed"
        raise RuntimeError(tail)


def ass_filter(path):
    # drawtext parked: on windows the drive colon splits the filter
    # return "drawtext=text='...'"
    p = os.path.abspath(path).replace("\\", "/")
    p = p.replace(":", r"\:")
    p = p.replace(",", r"\,")
    p = p.replace("'", r"\'")
    return "ass='" + p + "'"


MADE = "Made with capburn"


def _made_with():
    # title and comment are the fields Windows shows on the Details tab
    return [
        "-metadata",
        "title=" + MADE,
        "-metadata",
        "comment=" + MADE,
        "-metadata",
        "encoder=capburn",
    ]


def burn(video_path, ass_path, out_path, on_progress=None, duration=0):
    cmd = [
        ffmpeg_bin(),
        "-y",
        "-i",
        video_path,
        "-vf",
        ass_filter(ass_path),
        "-c:a",
        "copy",
    ]
    cmd += _made_with()
    cmd.append(out_path)
    if on_progress:
        def tick(pct, _stage):
            on_progress(pct, "Encoding")

        run_ffmpeg(cmd, duration, tick, "Encoding")
    else:
        # the short path the tests stub with subprocess.run
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            err = (proc.stderr or "").strip().splitlines()
            tail = err[-1] if err else "ffmpeg failed"
            raise RuntimeError(tail)
    return out_path


def _video_codec(out_path):
    ext = os.path.splitext(out_path)[1].lower()
    if ext == ".webm":
        return ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def _audio_codec(out_path):
    ext = os.path.splitext(out_path)[1].lower()
    if ext == ".webm":
        return ["-c:a", "libopus", "-b:a", "128k"]
    return ["-c:a", "aac", "-b:a", "160k"]


def export_video(
    video_path,
    ass_path,
    out_path,
    preset="original",
    loudness=False,
    keeps=None,
    has_audio=True,
    duration=0,
    on_progress=None,
):
    preset = (preset or "original").strip().lower()
    chain = video_chain(preset)
    keeps = list(keeps or [])
    full = (
        len(keeps) == 1
        and keeps[0]["start"] <= 0.02
        and duration
        and abs(keeps[0]["end"] - duration) < 0.08
    )
    if not keeps or full:
        vf = ",".join(op for op in (chain, ass_filter(ass_path)) if op)
        cmd = [ffmpeg_bin(), "-y", "-i", video_path, "-vf", vf or ass_filter(ass_path)]
        if has_audio and loudness:
            cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"] + _audio_codec(out_path)
        elif has_audio:
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-an"]
        cmd += _video_codec(out_path) + ["-movflags", "+faststart"] + _made_with() + [out_path]
    else:
        graph, audio_label = filter_complex(keeps, preset, ass_path, loudness, has_audio)
        cmd = [
            ffmpeg_bin(),
            "-y",
            "-i",
            video_path,
            "-filter_complex",
            graph,
            "-map",
            "[v]",
        ]
        if audio_label:
            cmd += ["-map", audio_label] + _audio_codec(out_path)
        else:
            cmd += ["-an"]
        cmd += _video_codec(out_path) + ["-movflags", "+faststart"] + _made_with() + [out_path]
    run_ffmpeg(cmd, duration, on_progress, "Encoding")
    return out_path
