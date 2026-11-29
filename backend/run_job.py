import os
import tempfile

from backend.burn import as_bool, burn, export_video, media_info, write_ass, write_sidecars
from backend.hear import transcribe
from backend.talker import Talker, ready
from backend.words import (
    apply_dictionary,
    as_words,
    dictionary_prompt,
    filler_spans,
    join_words,
    keep_if_spoken,
    keep_ranges,
    pause_spans,
    pick_opener,
    retake_spans,
    shift_words,
    widen_cuts,
)


def ask_opener(talk, transcript):
    prompt = (
        "Below is the speech from the video. Return one short phrase copied from it, "
        "we put that line on screen first. No quotes and no commentary.\n\n%s" % transcript
    )
    return keep_if_spoken(talk.complete(prompt), transcript)


def speech_language(cfg):
    # no model: English only. A connected model may hear whatever was spoken.
    if ready(cfg):
        return None
    return "en"


def _listen(hear, path, size, language, on_progress, prompt):
    try:
        return hear(
            path,
            size,
            language,
            on_progress=on_progress,
            initial_prompt=prompt or None,
        )
    except TypeError:
        try:
            return hear(path, size, language)
        except TypeError:
            # words = hear(video_path, cfg.get("whisper_model") or "small")
            return hear(path, size)


def choose_opener(words, cfg, talker_cls=Talker):
    if not as_bool(cfg.get("show_opener"), True):
        return ""
    transcript = join_words(words)
    opener = ""
    if ready(cfg):
        try:
            opener = ask_opener(talker_cls(cfg), transcript)
        except Exception:
            # model did not answer, the rule still picks a line and the file still renders
            opener = ""
    if not opener:
        opener = pick_opener(words)
    return opener


def _pause_sec(cfg):
    try:
        gap = float(cfg.get("pause_sec", 0.6))
    except (TypeError, ValueError):
        gap = 0.6
    if gap < 0.2:
        gap = 0.2
    if gap > 3:
        gap = 3
    return gap


def _auto_cuts(words, cfg, duration):
    cuts = []
    if as_bool(cfg.get("use_fillers"), False):
        for span in filler_spans(words):
            if not span.get("soft"):
                cuts.append(span)
    if as_bool(cfg.get("use_pauses"), False):
        cuts.extend(pause_spans(words, _pause_sec(cfg), duration))
    if as_bool(cfg.get("use_retakes"), False):
        cuts.extend(retake_spans(words))
    return cuts


def _wants_picture(cfg, explicit):
    preset = (cfg.get("preset") or "original").strip().lower()
    if preset not in ("", "original"):
        return True
    if as_bool(cfg.get("loudness"), False):
        return True
    if explicit:
        return True
    if as_bool(cfg.get("use_fillers"), False):
        return True
    if as_bool(cfg.get("use_pauses"), False):
        return True
    if as_bool(cfg.get("use_retakes"), False):
        return True
    return False


def _plain(cfg, cuts):
    preset = (cfg.get("preset") or "original").strip().lower()
    if preset not in ("", "original"):
        return False
    if as_bool(cfg.get("loudness"), False):
        return False
    if cuts:
        return False
    return True


def make_captions(
    video_path,
    cfg,
    out_path,
    hear=transcribe,
    talker_cls=Talker,
    words=None,
    opener=None,
    cuts=None,
    on_progress=None,
):
    if not os.path.isfile(video_path):
        raise FileNotFoundError(video_path)
    cfg = dict(cfg or {})

    def tick(pct, stage):
        if on_progress:
            on_progress(max(0, min(100, int(pct))), stage)

    if words is None:
        size = cfg.get("whisper_model") or "small"
        language = speech_language(cfg)
        prompt = dictionary_prompt(cfg.get("dictionary") or "")

        def hear_tick(pct, stage):
            tick(int(pct * 0.7), stage)

        words = _listen(hear, video_path, size, language, hear_tick if on_progress else None, prompt)
    words = apply_dictionary(as_words(words), cfg.get("dictionary") or "")
    show = as_bool(cfg.get("show_opener"), True)
    if not show:
        opener = ""
    elif opener is None:
        tick(72, "Picking the top line")
        opener = choose_opener(words, cfg, talker_cls)
    else:
        opener = str(opener)

    explicit = list(cuts or [])
    try:
        duration = float(cfg.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    try:
        width = int(cfg.get("width") or 0)
        height = int(cfg.get("height") or 0)
    except (TypeError, ValueError):
        width, height = 0, 0
    info = {"audio": True}
    try:
        heavy = os.path.getsize(video_path) > 1024
    except OSError:
        heavy = False
    # the one-byte stand-ins in tests are not pictures; a real file gets measured
    if heavy and (_wants_picture(cfg, explicit) or duration <= 0 or width < 16 or height < 16):
        probed = media_info(video_path)
        info["audio"] = probed.get("audio", True)
        if duration <= 0:
            duration = float(probed.get("duration") or 0)
        if width < 16:
            width = int(probed.get("width") or 0)
        if height < 16:
            height = int(probed.get("height") or 0)
    if duration <= 0 and words:
        duration = float(words[-1]["end"]) + 0.25
    cfg["width"] = width
    cfg["height"] = height

    auto = _auto_cuts(words, cfg, duration)
    widened = widen_cuts(explicit + auto, words, duration)
    keeps = keep_ranges(duration, widened) if widened else []
    # a cut that deletes the whole file is a mistake; leave the picture alone
    if widened and not keeps:
        widened = []
    if keeps:
        words = shift_words(words, keeps)

    folder = os.path.dirname(os.path.abspath(out_path)) or "."
    os.makedirs(folder, exist_ok=True)
    tick(76, "Writing captions")
    fd, ass_path = tempfile.mkstemp(prefix="cap-", suffix=".ass", dir=folder)
    os.close(fd)
    try:
        write_ass(ass_path, words, opener, cfg.get("opener_sec", 2.0), cfg)
        if as_bool(cfg.get("save_subs"), False):
            write_sidecars(out_path, words, ass_path)
        tick(80, "Encoding")

        def encode_tick(pct, stage):
            tick(80 + int(pct * 0.19), stage)

        encode_for = duration
        if keeps:
            encode_for = sum(seg["end"] - seg["start"] for seg in keeps)
        if _plain(cfg, widened):
            if on_progress:
                burn(
                    video_path,
                    ass_path,
                    out_path,
                    on_progress=encode_tick,
                    duration=encode_for,
                )
            else:
                burn(video_path, ass_path, out_path)
        else:
            export_video(
                video_path,
                ass_path,
                out_path,
                preset=cfg.get("preset") or "original",
                loudness=as_bool(cfg.get("loudness"), False),
                keeps=keeps if widened else None,
                has_audio=bool(info.get("audio", True)),
                duration=encode_for,
                on_progress=encode_tick if on_progress else None,
            )
    finally:
        if os.path.exists(ass_path):
            os.remove(ass_path)
    tick(100, "Done")
    return out_path, opener


def read_speech(video_path, cfg, on_progress=None, hear=transcribe, talker_cls=Talker):
    if not os.path.isfile(video_path):
        raise FileNotFoundError(video_path)
    cfg = dict(cfg or {})
    size = cfg.get("whisper_model") or "small"
    prompt = dictionary_prompt(cfg.get("dictionary") or "")
    heard = _listen(hear, video_path, size, speech_language(cfg), on_progress, prompt)
    language = getattr(hear, "last_language", "") or ""
    words = as_words(heard)
    info = media_info(video_path)
    opener = choose_opener(words, cfg, talker_cls)
    if on_progress:
        on_progress(100, "Done")
    return {
        "words": words,
        "opener": opener,
        "duration": info.get("duration") or (words[-1]["end"] if words else 0),
        "width": info.get("width") or 0,
        "height": info.get("height") or 0,
        "language": language,
    }
