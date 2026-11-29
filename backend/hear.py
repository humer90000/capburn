import os
import threading

# xet sat at 0 bytes here, so the bar never left "Loading the speech model"
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

_loaded = {}
_load_lock = threading.Lock()

def _down_stage(size):
    return "Downloading the %s speech model" % (size or "small")


# close enough to move the bar before the real file size shows up
_BYTES = {
    "tiny": 75_000_000,
    "base": 148_000_000,
    "small": 484_000_000,
    "medium": 1_530_000_000,
    "large": 3_090_000_000,
}


def _ready(size):
    from faster_whisper.utils import download_model

    try:
        return download_model(size, local_files_only=True)
    except Exception:
        return ""


def _cache_bytes(size):
    import huggingface_hub
    from faster_whisper.utils import _MODELS

    repo = _MODELS.get(size) or ""
    if not repo:
        return 0
    folder = os.path.join(huggingface_hub.constants.HF_HUB_CACHE, "models--" + repo.replace("/", "--"))
    total = 0
    if not os.path.isdir(folder):
        return 0
    for dirpath, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def _fetch(size, on_progress):
    from faster_whisper.utils import download_model

    box = {}

    def run():
        try:
            box["path"] = download_model(size)
        except Exception as exc:
            box["err"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    expected = _BYTES.get(size) or 500_000_000
    last = 0
    while worker.is_alive():
        worker.join(0.4)
        if not on_progress:
            continue
        got = _cache_bytes(size)
        pct = 1 + int(min(got, expected) / expected * 36)
        pct = min(pct, 38)
        if pct != last:
            last = pct
            on_progress(pct, _down_stage(size))
    if box.get("err"):
        raise box["err"]
    return box.get("path") or ""


def _model(size, on_progress=None):
    from faster_whisper import WhisperModel

    size = size or "small"
    with _load_lock:
        hit = _loaded.get(size)
        if hit is not None:
            return hit
        path = _ready(size)
        if not path:
            if on_progress:
                on_progress(1, _down_stage(size))
            path = _fetch(size, on_progress)
            if on_progress:
                on_progress(40, "Loading the speech model")
        elif on_progress:
            on_progress(1, "Loading the speech model")
        hit = WhisperModel(path or size, device="cpu", compute_type="int8")
        _loaded[size] = hit
        return hit


def transcribe(video_path, model_size="small", language="en", on_progress=None, initial_prompt=None):
    size = model_size or "small"
    have = size in _loaded or bool(_ready(size))
    model = _model(size, on_progress)
    floor = 8 if have else 45
    if on_progress:
        on_progress(floor, "Reading speech")
    duration = 0.0
    if on_progress:
        from backend.burn import media_info

        duration = media_info(video_path).get("duration") or 0
    kwargs = {"word_timestamps": True}
    if language:
        kwargs["language"] = language
    if initial_prompt:
        kwargs["initial_prompt"] = initial_prompt
    segments, info = model.transcribe(video_path, **kwargs)
    words = []
    last = -1
    for seg in segments:
        if seg.words:
            for w in seg.words:
                text = (w.word or "").strip()
                if not text:
                    continue
                words.append({"text": text, "start": float(w.start), "end": float(w.end)})
        else:
            text = (seg.text or "").strip()
            if text:
                words.append({"text": text, "start": float(seg.start), "end": float(seg.end)})
        if on_progress and duration:
            pct = floor + int(min(float(seg.end or 0), duration) / duration * (98 - floor))
            pct = min(pct, 98)
            if pct != last:
                last = pct
                on_progress(pct, "Reading speech")
    # a list cannot carry the detected language, so it sits on the function
    transcribe.last_language = getattr(info, "language", "") or ""
    return words
