import os
import subprocess
import threading
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.burn import ffmpeg_bin
from backend.pick import list_videos, pick_folder, pick_video, pick_videos
from backend.run_job import make_captions, read_speech
from backend.store import ROOT, load, save
from backend.talker import list_models
from backend.words import review

jobs = {}
_jobs_lock = threading.Lock()


class SettingsIn(BaseModel):
    kind: str = "none"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    whisper_model: str = "small"
    opener_sec: float = 2.0
    show_opener: bool = True
    word_color: str = "#ffffff"
    spoken_color: str = "#ffffff"
    opener_color: str = "#ffe500"
    word_place: str = "middle"
    style: str = "pop"
    preset: str = "original"
    keywords: str = ""
    keyword_color: str = "#7dff6b"
    dictionary: str = ""
    pause_sec: float = 0.6
    loudness: bool = False
    save_subs: bool = False


class ModelsIn(BaseModel):
    kind: str = "none"
    base_url: str = ""
    api_key: str = ""


class CaptionIn(BaseModel):
    path: str
    out: str = ""
    words: list | None = None
    opener: str | None = None
    cuts: list | None = None
    width: int = 0
    height: int = 0
    duration: float = 0
    use_fillers: bool = False
    use_pauses: bool = False
    use_retakes: bool = False


class ReadIn(BaseModel):
    path: str


class PlanIn(BaseModel):
    words: list = []
    duration: float = 0
    pause_sec: float = 0.6
    dictionary: str = ""


def _hide_key(cfg):
    cfg = dict(cfg)
    if cfg.get("api_key"):
        cfg["api_key"] = "set"
    return cfg


def _ffmpeg_ok():
    try:
        subprocess.run(
            [ffmpeg_bin(), "-hide_banner", "-version"],
            capture_output=True,
            timeout=8,
        )
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


def _touch(job_id, **fields):
    with _jobs_lock:
        job = jobs.get(job_id)
        if job:
            job.update(fields)


def _work(job_id, video_path, out_path, cfg, words, opener, cuts):
    def on_progress(pct, stage):
        _touch(job_id, progress=pct, stage=stage)

    try:
        saved, line = make_captions(
            video_path,
            cfg,
            out_path,
            words=words,
            opener=opener,
            cuts=cuts,
            on_progress=on_progress,
        )
        _touch(job_id, status="done", out=saved, opener=line, progress=100, stage="Done")
    except Exception as e:
        _touch(job_id, status="error", error=str(e))


def _read(job_id, video_path):
    def on_progress(pct, stage):
        _touch(job_id, progress=pct, stage=stage)

    try:
        result = read_speech(video_path, load(), on_progress=on_progress)
        _touch(
            job_id,
            status="done",
            progress=100,
            stage="Done",
            words=result["words"],
            opener=result["opener"],
            duration=result["duration"],
            width=result["width"],
            height=result["height"],
            language=result.get("language") or "",
        )
    except Exception as e:
        _touch(job_id, status="error", error=str(e))


def page_dir():
    env = os.environ.get("CAPBURN_PAGE")
    if env and os.path.isdir(env):
        return env
    bundled = os.path.join(ROOT, "frontend", "dist")
    if os.path.isdir(bundled):
        return bundled
    return ""


def create_app():
    app = FastAPI(title="capburn")

    @app.get("/health")
    def health():
        return {"ok": True, "ffmpeg": _ffmpeg_ok()}

    @app.get("/settings")
    def get_settings():
        # the key never goes back to the page in full
        return _hide_key(load())

    @app.put("/settings")
    def put_settings(body: SettingsIn):
        cfg = body.model_dump()
        if cfg.get("api_key") == "set":
            cfg["api_key"] = load().get("api_key") or ""
        return _hide_key(save(cfg))

    @app.post("/models")
    def models(body: ModelsIn):
        key = body.api_key
        if key == "set":
            key = load().get("api_key") or ""
        try:
            names = list_models(body.kind, body.base_url, key)
        except (RuntimeError, ValueError) as e:
            return {"models": [], "error": str(e)}
        return {"models": names, "error": ""}

    @app.post("/pick")
    def pick():
        return {"path": pick_video()}

    @app.post("/pick-many")
    def pick_many():
        return {"paths": pick_videos()}

    @app.post("/folder")
    def folder():
        chosen = pick_folder()
        return {"folder": chosen, "paths": list_videos(chosen)}

    @app.post("/plan")
    def plan(body: PlanIn):
        gap = body.pause_sec or load().get("pause_sec") or 0.6
        return review(body.words, gap, body.duration, body.dictionary)

    @app.post("/read")
    def start_read(body: ReadIn):
        video_path = body.path.strip()
        if not os.path.isfile(video_path):
            raise HTTPException(400, "file not found")
        job_id = uuid.uuid4().hex[:8]
        with _jobs_lock:
            jobs[job_id] = {
                "status": "running",
                "out": "",
                "error": "",
                "progress": 0,
                "stage": "Starting",
                "file": os.path.basename(video_path),
            }
        threading.Thread(target=_read, args=(job_id, video_path), daemon=True).start()
        return {"id": job_id}

    @app.post("/captions")
    def start_captions(body: CaptionIn):
        video_path = body.path.strip()
        if not os.path.isfile(video_path):
            raise HTTPException(400, "file not found")
        out_path = body.out.strip()
        if not out_path:
            root, ext = os.path.splitext(video_path)
            ext = ext or ".mp4"
            out_path = root + "-caps" + ext
        cfg = load()
        cfg["width"] = body.width
        cfg["height"] = body.height
        cfg["duration"] = body.duration
        cfg["use_fillers"] = body.use_fillers
        cfg["use_pauses"] = body.use_pauses
        cfg["use_retakes"] = body.use_retakes
        job_id = uuid.uuid4().hex[:8]
        with _jobs_lock:
            jobs[job_id] = {
                "status": "running",
                "out": out_path,
                "error": "",
                "progress": 0,
                "stage": "Starting",
                "file": os.path.basename(video_path),
            }
        threading.Thread(
            target=_work,
            args=(job_id, video_path, out_path, cfg, body.words, body.opener, body.cuts),
            daemon=True,
        ).start()
        return {"id": job_id, "out": out_path}

    @app.get("/captions/{job_id}")
    def caption_status(job_id: str):
        with _jobs_lock:
            job = jobs.get(job_id)
            if job:
                job = dict(job)
        if not job:
            raise HTTPException(404, "no such job")
        return job

    page = page_dir()
    if page:
        app.mount("/", StaticFiles(directory=page, html=True), name="page")
    else:
        @app.get("/")
        def no_page():
            return HTMLResponse("page is not built", status_code=503)

    return app
