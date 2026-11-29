import json
import urllib.error
import urllib.request


PRESETS = {
    "ollama": "http://127.0.0.1:11434/v1",
    "lmstudio": "http://127.0.0.1:1234/v1",
}


def resolve_base(kind, base_url=""):
    kind = (kind or "").strip().lower()
    if kind == "cloud":
        url = (base_url or "").strip()
        if not url:
            raise ValueError("cloud needs an address")
        return url.rstrip("/")
    if kind in PRESETS:
        url = (base_url or "").strip() or PRESETS[kind]
        return url.rstrip("/")
    raise ValueError("unknown kind: %s" % kind)


def ready(cfg):
    kind = (cfg.get("kind") or "").strip().lower()
    if kind == "none":
        return False
    if not (cfg.get("model") or "").strip():
        return False
    if kind == "cloud" and not (cfg.get("api_key") or "").strip():
        return False
    return kind in ("cloud", "ollama", "lmstudio")


def list_models(kind, base_url="", api_key="", timeout=4):
    kind = (kind or "").strip().lower()
    if kind in ("", "none"):
        return []
    base = resolve_base(kind, base_url)
    req = urllib.request.Request(base.rstrip("/") + "/models", method="GET")
    req.add_header("Accept", "application/json")
    key = (api_key or "").strip()
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError("model list answered %s" % e.code) from e
    except urllib.error.URLError as e:
        raise RuntimeError("nothing is listening at that address") from e
    rows = []
    if isinstance(payload, dict):
        rows = payload.get("data") or payload.get("models") or []
    names = []
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, str) and row.strip():
                names.append(row.strip())
            elif isinstance(row, dict):
                name = row.get("id") or row.get("name") or ""
                if str(name).strip():
                    names.append(str(name).strip())
    return names


def chat_url(base):
    return base.rstrip("/") + "/chat/completions"


class Talker:
    def __init__(self, cfg, timeout=60):
        self.cfg = cfg
        self.timeout = timeout

    def complete(self, prompt):
        base = resolve_base(self.cfg.get("kind"), self.cfg.get("base_url"))
        body = {
            "model": self.cfg.get("model"),
            "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}],
        }
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(chat_url(base), data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        key = (self.cfg.get("api_key") or "").strip()
        if key:
            req.add_header("Authorization", "Bearer " + key)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError("model answered %s: %s" % (e.code, detail)) from e
        except urllib.error.URLError as e:
            raise RuntimeError("model is down: %s" % e.reason) from e
        try:
            return payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise RuntimeError("weird model response") from e
