"""İş durumu (SQLite) ve basit asyncio iş yürütücüsü.

Durumlar: planning → awaiting_approval → rendering → done | failed
Faz 2'de çoklu worker gerekince Redis/arq'a taşınır; arayüz (JobStore/JobRunner) aynı kalır.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .generation_client import GenerationClient
from .memory import MemoryMeta
from .pipeline import run
from .schemas import Storyboard

log = logging.getLogger("lifesound.jobs")

FIELDS = ("id", "created", "status", "step", "detail", "style", "input_text", "audio_path",
          "transcript", "storyboard", "video_path", "error", "meta", "photo_path")


class JobStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, created TEXT, status TEXT, step TEXT, detail TEXT, style TEXT,
                input_text TEXT, audio_path TEXT, transcript TEXT, storyboard TEXT,
                video_path TEXT, error TEXT
            )"""
        )
        # Sensory Memories alanları sonradan eklendi: eski veritabanlarına sütun ekle.
        existing = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
        for col in ("meta", "photo_path"):
            if col not in existing:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")

    def create(self, *, style: str, input_text: str | None, audio_path: str | None,
               meta: MemoryMeta | None = None) -> str:
        job_id = uuid.uuid4().hex[:12]
        self.conn.execute(
            "INSERT INTO jobs (id, created, status, step, detail, style, input_text, audio_path, meta) "
            "VALUES (?, ?, 'planning', 'queued', 'Sırada', ?, ?, ?, ?)",
            (job_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), style, input_text, audio_path,
             (meta or MemoryMeta()).model_dump_json()),
        )
        return job_id

    def get(self, job_id: str) -> dict | None:
        row = self.conn.execute(f"SELECT {', '.join(FIELDS)} FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        job = dict(zip(FIELDS, row))
        job["storyboard"] = json.loads(job["storyboard"]) if job["storyboard"] else None
        job["meta"] = json.loads(job["meta"]) if job["meta"] else MemoryMeta().model_dump()
        return job

    def list(self, limit: int = 50) -> list[dict]:
        ids = [r[0] for r in self.conn.execute("SELECT id FROM jobs ORDER BY created DESC LIMIT ?", (limit,))]
        return [self.get(i) for i in ids]

    def update(self, job_id: str, **values) -> None:
        if "storyboard" in values and isinstance(values["storyboard"], Storyboard):
            values["storyboard"] = values["storyboard"].model_dump_json()
        cols = ", ".join(f"{k} = ?" for k in values)
        self.conn.execute(f"UPDATE jobs SET {cols} WHERE id = ?", (*values.values(), job_id))


class JobRunner:
    def __init__(self, gen: GenerationClient, store: JobStore):
        self.gen = gen
        self.store = store
        self._tasks: set[asyncio.Task] = set()

    def job_dir(self, job_id: str) -> Path:
        return self.gen.settings.media_dir / "jobs" / job_id

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _progress(self, job_id: str):
        return lambda step, detail: self.store.update(job_id, step=step, detail=detail)

    def start_plan(self, job_id: str) -> None:
        self._spawn(self._plan(job_id))

    def start_render(self, job_id: str) -> None:
        self.store.update(job_id, status="rendering", step="queued", detail="Sırada")
        self._spawn(self._render(job_id))

    async def _plan(self, job_id: str) -> None:
        job = self.store.get(job_id)
        try:
            transcript, sb = await run.plan(
                self.gen, text=job["input_text"],
                audio_path=Path(job["audio_path"]) if job["audio_path"] else None,
                job_id=job_id, progress=self._progress(job_id), meta=MemoryMeta.model_validate(job["meta"]))
            self.store.update(job_id, status="awaiting_approval", step="review",
                              detail="Storyboard onayınızı bekliyor", transcript=transcript, storyboard=sb)
        except Exception as exc:  # noqa: BLE001 — kullanıcıya gösterilecek
            log.exception("plan failed %s", job_id)
            self.store.update(job_id, status="failed", step="error", error=str(exc))

    async def _render(self, job_id: str) -> None:
        job = self.store.get(job_id)
        try:
            sb = Storyboard.model_validate(job["storyboard"])
            out = await run.render(self.gen, sb, job["style"], self.job_dir(job_id),
                                   job_id=job_id, progress=self._progress(job_id),
                                   meta=MemoryMeta.model_validate(job["meta"]),
                                   photo=Path(job["photo_path"]) if job["photo_path"] else None)
            self.store.update(job_id, status="done", video_path=str(out))
        except Exception as exc:  # noqa: BLE001
            log.exception("render failed %s", job_id)
            self.store.update(job_id, status="failed", step="error", error=str(exc))
