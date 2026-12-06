"""Seslendirme (sahne başına TTS) ve arka plan müziği."""

from __future__ import annotations

import asyncio
from pathlib import Path

from ..generation_client import GenerationClient
from ..schemas import Storyboard
from .util import first_url

MAX_MUSIC_SECONDS = 47  # stable-audio üst sınırı; kurguda döngüyle uzatılır


async def render_narration(gen: GenerationClient, storyboard: Storyboard, job_dir: Path, *,
                           job_id: str | None = None) -> list[Path]:
    sem = asyncio.Semaphore(gen.settings.max_parallel)

    async def one(scene) -> Path:
        async with sem:
            return await gen.generate_file(
                "tts", {"text": scene.narration, "voice": gen.settings.tts_voice},
                job_dir / f"narration_{scene.index:02d}", default_suffix=".mp3", job_id=job_id,
                pick=lambda r: first_url(r, prefer=("audio", "audio_url")),
            )

    return list(await asyncio.gather(*(one(s) for s in storyboard.scenes)))


async def render_music(gen: GenerationClient, storyboard: Storyboard, seconds: float, job_dir: Path, *,
                       job_id: str | None = None) -> Path | None:
    if not gen.settings.enable_music:
        return None
    return await gen.generate_file(
        "music",
        {"prompt": f"{storyboard.mood}, gentle instrumental background music, no vocals",
         "seconds_total": int(min(MAX_MUSIC_SECONDS, seconds + 2))},
        job_dir / "music", default_suffix=".wav", job_id=job_id,
        pick=lambda r: first_url(r, prefer=("audio_file", "audio")),
    )
