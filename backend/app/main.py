"""HTTP API.

  POST /memories                 metin ya da ses dosyası + stil → iş (storyboard üretimi başlar)
  GET  /jobs, /jobs/{id}         durum, storyboard, maliyet
  PUT  /jobs/{id}/storyboard     onaydan önce sahneleri düzenle
  POST /jobs/{id}/approve        pahalı üretimi başlat
  POST /jobs/{id}/scenes/{i}/regenerate   tek sahneyi yeni seed ile yeniden üret (yeniden onay)
  GET  /jobs/{id}/video          MP4
  GET  /budget                   harcama özeti
  GET/POST /settings             mod, kalite, bütçe kalemi, fal API anahtarı
  GET  /styles
Çalıştırma: uv run uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
import os
import random
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal

from dotenv import find_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .budget import connect
from .config import PHASE_LIMITS_USD, VIDEO_TARGET, Settings
from .generation_client import GenerationClient
from .jobs import JobRunner, JobStore
from .memory import MemoryMeta, visual_theme
from .pipeline.run import estimate_render_usd, typical_estimate_usd
from .schemas import STYLES, Storyboard

MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_PHOTO_BYTES = 15 * 1024 * 1024
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_TEXT_CHARS = 4000

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    conn = connect(settings.db_path)
    gen = GenerationClient(settings)
    store = JobStore(conn)
    app.state.settings = settings
    app.state.gen = gen
    app.state.store = store
    app.state.runner = JobRunner(gen, store)
    app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")
    logging.getLogger("lifesound").info("Mod=%s kalite=%s bütçe=%s", settings.mode, settings.quality, settings.phase)
    yield


app = FastAPI(title="Anıdan Videoya", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["*"],
                   allow_headers=["*"])


def _job_or_404(job_id: str) -> dict:
    job = app.state.store.get(job_id)
    if not job:
        raise HTTPException(404, "İş bulunamadı")
    return job


def _public(job: dict) -> dict:
    settings: Settings = app.state.settings
    ledger = app.state.gen.ledger
    job_dir = app.state.runner.job_dir(job["id"])
    scene_images = []
    if job["storyboard"]:
        for i in range(len(job["storyboard"]["scenes"])):
            found = sorted(job_dir.glob(f"scene_{i:02d}.*"))
            scene_images.append(f"/media/jobs/{job['id']}/{found[0].name}" if found else None)
    return {
        "id": job["id"], "created": job["created"], "status": job["status"], "step": job["step"],
        "detail": job["detail"], "style": job["style"], "transcript": job["transcript"],
        "storyboard": job["storyboard"], "error": job["error"], "scene_images": scene_images,
        "video_url": f"/jobs/{job['id']}/video" if job["status"] == "done" else None,
        "cost_usd": ledger.job_cost(job["id"], "real"),
        "mock_cost_usd": ledger.job_cost(job["id"], "mock") if settings.mode == "mock" else None,
        "mode": settings.mode,
        "meta": job["meta"],
        "visual_theme": visual_theme(MemoryMeta.model_validate(job["meta"]), job["transcript"] or ""),
        "has_photo": bool(job["photo_path"]),
        "estimate_usd": estimate_render_usd(app.state.gen, Storyboard.model_validate(job["storyboard"]))
        if job["storyboard"] else None,
    }


@app.get("/styles")
def styles() -> list[str]:
    return list(STYLES)


def _render_guard(job: dict) -> None:
    """Gerçek modda: video başına tavanı ve seçili bütçe kaleminin kalanını kontrol eder."""
    s: Settings = app.state.settings
    if s.mode != "real":
        return
    est = estimate_render_usd(app.state.gen, Storyboard.model_validate(job["storyboard"]))
    if est > s.max_job_usd:
        raise HTTPException(409, f"Bu video tahmini {est:.2f} USD; video başına sınır {s.max_job_usd:.2f} USD. "
                                 "Sahne sayısını ya da kaliteyi düşürün.")
    remaining = app.state.gen.ledger.summary()["phases"][s.phase]["remaining_usd"]
    if est > remaining:
        raise HTTPException(409, f"'{s.phase}' bütçesinde {remaining:.2f} USD kaldı, bu video ~{est:.2f} USD")


@app.get("/budget")
def budget() -> dict:
    s: Settings = app.state.settings
    summary = app.state.gen.ledger.summary()
    typical = typical_estimate_usd(app.state.gen)
    remaining = summary["phases"][s.phase]["remaining_usd"]
    return {"mode": s.mode, "phase": s.phase, **summary,
            "typical_video_usd": typical, "max_job_usd": s.max_job_usd, "video_target": VIDEO_TARGET,
            "videos_left_estimate": int(remaining // typical) if typical > 0 else None}


class SettingsUpdate(BaseModel):
    mode: Literal["mock", "real"] | None = None
    quality: Literal["draft", "final"] | None = None
    motion: Literal["ai_video", "ken_burns"] | None = None
    phase: str | None = None
    fal_key: str | None = Field(default=None, max_length=200)
    remember: bool = False  # anahtarı ve modu .env dosyasına da yaz
    clear_key: bool = False


def _settings_public() -> dict:
    s: Settings = app.state.settings
    return {
        "mode": s.mode, "quality": s.quality, "phase": s.phase, "motion": s.motion,
        "scene_count": s.scene_count, "max_job_usd": s.max_job_usd,
        "phases": PHASE_LIMITS_USD, "has_key": bool(s.fal_key), "key_hint": s.key_hint,
        "models": {k: v.endpoint for k, v in s.models.items()}, "llm_model": s.llm_model,
    }


def _write_env(values: dict[str, str | None]) -> None:
    """.env satırlarını günceller (None → satırı siler). .env gitignore'dadır."""
    path = Path(os.getenv("ENV_FILE") or find_dotenv(usecwd=True) or Path.cwd() / ".env")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, seen = [], set()
    for line in lines:
        name = line.split("=", 1)[0].strip()
        if name in values:
            seen.add(name)
            if values[name] is not None:
                out.append(f"{name}={values[name]}")
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in values.items() if k not in seen and v is not None]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    path.chmod(0o600)


@app.get("/settings")
def get_settings() -> dict:
    return _settings_public()


@app.post("/settings")
def update_settings(body: SettingsUpdate) -> dict:
    """Yerel kullanım içindir: sunucuyu internete açmadan önce kimlik doğrulama eklenmeli."""
    store: JobStore = app.state.store
    if any(j["status"] in {"planning", "rendering"} for j in store.list(20)):
        raise HTTPException(409, "Devam eden bir üretim var; bitince ayarları değiştirin")
    s: Settings = app.state.settings
    candidate = replace(s)
    if body.clear_key:
        candidate.fal_key, candidate.mode = None, "mock"
    if body.fal_key is not None and body.fal_key.strip():
        candidate.fal_key = body.fal_key.strip()
    for name in ("mode", "quality", "phase", "motion"):
        if getattr(body, name) is not None:
            setattr(candidate, name, getattr(body, name))
    try:
        candidate.validate()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    # GenerationClient aynı Settings nesnesini kullanıyor: yerinde güncelle.
    for name in ("fal_key", "mode", "quality", "phase", "motion"):
        setattr(s, name, getattr(candidate, name))
    if body.clear_key:
        _write_env({"FAL_KEY": None, "FAL_MODE": "mock"})
    elif body.remember:
        _write_env({"FAL_KEY": s.fal_key, "FAL_MODE": s.mode, "QUALITY": s.quality, "BUDGET_PHASE": s.phase,
                    "MOTION": s.motion})
    logging.getLogger("lifesound").info("Ayarlar: mod=%s kalite=%s bütçe=%s anahtar=%s",
                                        s.mode, s.quality, s.phase, "var" if s.fal_key else "yok")
    return _settings_public()


@app.post("/memories")
async def create_memory(text: str | None = Form(None), style: str = Form("sinematik"),
                        audio: UploadFile | None = File(None), photo: UploadFile | None = File(None),
                        title: str | None = Form(None), location: str | None = Form(None),
                        date: str | None = Form(None), mood: str = Form("nostaljik"),
                        intensity: int = Form(3), sound: str = Form("yok"),
                        scents: str | None = Form(None)) -> dict:
    try:
        meta = MemoryMeta.model_validate({"title": title, "location": location, "date": date, "mood": mood,
                                          "intensity": intensity, "sound": sound, "scents": scents or ""})
    except ValueError as exc:
        raise HTTPException(422, f"Anı kartı geçersiz: {exc}") from exc
    if style not in STYLES:
        raise HTTPException(422, f"Bilinmeyen stil: {style}")
    if text and len(text) > MAX_TEXT_CHARS:
        raise HTTPException(422, f"Metin en fazla {MAX_TEXT_CHARS} karakter olabilir")
    if not (text and text.strip()) and audio is None:
        raise HTTPException(422, "Metin ya da ses kaydı gerekli")

    store: JobStore = app.state.store
    runner: JobRunner = app.state.runner
    photo_data = None
    if photo is not None and photo.filename:
        photo_suffix = Path(photo.filename).suffix.lower()
        if photo_suffix not in PHOTO_EXT:
            raise HTTPException(422, "Fotoğraf JPG, PNG ya da WEBP olmalı")
        photo_data = await photo.read()
        if len(photo_data) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "Fotoğraf çok büyük (en fazla 15 MB)")
    job_id = store.create(style=style, input_text=text, audio_path=None, meta=meta)
    if photo_data is not None:
        ppath = runner.job_dir(job_id) / f"photo{photo_suffix}"
        ppath.parent.mkdir(parents=True, exist_ok=True)
        ppath.write_bytes(photo_data)
        store.update(job_id, photo_path=str(ppath))
    if audio is not None:
        data = await audio.read()
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Ses kaydı çok büyük (en fazla 25 MB)")
        suffix = Path(audio.filename or "kayit.webm").suffix or ".webm"
        path = runner.job_dir(job_id) / f"input{suffix}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        store.update(job_id, audio_path=str(path))
    runner.start_plan(job_id)
    return _public(store.get(job_id))


@app.get("/jobs")
def list_jobs() -> list[dict]:
    return [_public(j) for j in app.state.store.list()]


@app.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return _public(_job_or_404(job_id))


@app.put("/jobs/{job_id}/storyboard")
def edit_storyboard(job_id: str, storyboard: Storyboard) -> dict:
    job = _job_or_404(job_id)
    if job["status"] != "awaiting_approval":
        raise HTTPException(409, "Storyboard yalnızca onaydan önce düzenlenebilir")
    app.state.store.update(job_id, storyboard=storyboard)
    return _public(app.state.store.get(job_id))


@app.post("/jobs/{job_id}/approve")
async def approve(job_id: str) -> dict:
    job = _job_or_404(job_id)
    if job["status"] != "awaiting_approval":
        raise HTTPException(409, f"İş onay beklemiyor (durum: {job['status']})")
    _render_guard(job)
    app.state.runner.start_render(job_id)
    return _public(app.state.store.get(job_id))


@app.post("/jobs/{job_id}/scenes/{index}/regenerate")
async def regenerate_scene(job_id: str, index: int) -> dict:
    """Sahnenin seed'ini değiştirir ve yeniden üretir. Diğer sahneler önbellekten gelir (ek maliyet yok)."""
    job = _job_or_404(job_id)
    if job["status"] not in {"done", "failed"} or not job["storyboard"]:
        raise HTTPException(409, "Yalnızca tamamlanmış ya da başarısız işlerde sahne yenilenir")
    sb = Storyboard.model_validate(job["storyboard"])
    if not 0 <= index < len(sb.scenes):
        raise HTTPException(404, "Sahne yok")
    _render_guard(job)
    sb.scenes[index].seed = random.randint(10_000, 2**31 - 1)
    for old in app.state.runner.job_dir(job_id).glob(f"scene_{index:02d}.*"):
        old.unlink()
    app.state.store.update(job_id, storyboard=sb, error=None)
    app.state.runner.start_render(job_id)
    return _public(app.state.store.get(job_id))


@app.get("/jobs/{job_id}/video")
def video(job_id: str):
    job = _job_or_404(job_id)
    if job["status"] != "done" or not job["video_path"] or not Path(job["video_path"]).exists():
        raise HTTPException(404, "Video henüz hazır değil")
    return FileResponse(job["video_path"], media_type="video/mp4", filename=f"ani-{job_id}.mp4")
