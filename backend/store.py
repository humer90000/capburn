import json
import os
import threading

from backend.burn import PLACES, STYLES, as_bool, ass_colour

_lock = threading.Lock()
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# PATH = os.path.join("data", "settings.json")
PATH = os.path.join(ROOT, "data", "settings.json")

WHISPER_SIZES = ("tiny", "base", "small", "medium", "large")
PRESETS = ("original", "tiktok", "reels", "shorts", "youtube")

DEFAULTS = {
    "kind": "none",
    "base_url": "",
    "api_key": "",
    "model": "",
    "whisper_model": "small",
    "opener_sec": 2.0,
    "show_opener": True,
    "word_color": "#ffffff",
    "spoken_color": "#ffffff",
    "opener_color": "#ffe500",
    "word_place": "middle",
    "style": "pop",
    "preset": "original",
    "keywords": "",
    "keyword_color": "#7dff6b",
    "dictionary": "",
    "pause_sec": 0.6,
    "loudness": False,
    "save_subs": False,
}


def settings_path():
    # the window passes a user folder; tests and the dev page keep PATH
    data = os.environ.get("CAPBURN_DATA")
    if data:
        return os.path.join(data, "settings.json")
    return PATH


def _tidy(cfg):
    data = dict(DEFAULTS)
    data.update({k: cfg[k] for k in DEFAULTS if k in cfg})
    kind = str(data.get("kind") or "").strip().lower()
    if kind not in ("none", "ollama", "lmstudio", "cloud"):
        kind = "none"
    data["kind"] = kind
    size = str(data.get("whisper_model") or "").strip().lower()
    if size in ("large-v1", "large-v2", "large-v3"):
        size = "large"
    data["whisper_model"] = size if size in WHISPER_SIZES else "small"
    data["show_opener"] = as_bool(data.get("show_opener"), True)
    data["word_color"] = ass_colour(data.get("word_color"), "ffffff")[1]
    data["spoken_color"] = ass_colour(data.get("spoken_color"), "ffffff")[1]
    data["opener_color"] = ass_colour(data.get("opener_color"), "ffe500")[1]
    spot = (data.get("word_place") or "").strip().lower()
    data["word_place"] = spot if spot in PLACES else "middle"
    try:
        sec = float(data.get("opener_sec"))
    except (TypeError, ValueError):
        sec = 2.0
    if sec < 0:
        sec = 0.0
    data["opener_sec"] = sec
    style = str(data.get("style") or "").strip().lower()
    data["style"] = style if style in STYLES else "pop"
    preset = str(data.get("preset") or "").strip().lower()
    data["preset"] = preset if preset in PRESETS else "original"
    data["keywords"] = str(data.get("keywords") or "")
    data["keyword_color"] = ass_colour(data.get("keyword_color"), "7dff6b")[1]
    data["dictionary"] = str(data.get("dictionary") or "")
    data["loudness"] = as_bool(data.get("loudness"), False)
    data["save_subs"] = as_bool(data.get("save_subs"), False)
    try:
        gap = float(data.get("pause_sec"))
    except (TypeError, ValueError):
        gap = 0.6
    if gap < 0.2:
        gap = 0.2
    if gap > 3:
        gap = 3.0
    data["pause_sec"] = gap
    return data


def load():
    path = settings_path()
    if not os.path.isfile(path):
        return dict(DEFAULTS)
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeError):
        return dict(DEFAULTS)
    if not isinstance(raw, dict):
        return dict(DEFAULTS)
    return _tidy(raw)


def save(cfg):
    path = settings_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    data = _tidy(cfg)
    with _lock:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    return data
