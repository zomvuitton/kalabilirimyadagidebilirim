"""Ses → metin (fal: Wizper/Whisper)."""

from __future__ import annotations

from pathlib import Path

from ..generation_client import GenerationClient


async def transcribe(gen: GenerationClient, audio_path: Path, *, job_id: str | None = None,
                     language: str = "tr") -> str:
    audio_url = await gen.upload(audio_path)
    result = await gen.run(
        "stt",
        {"audio_url": audio_url, "task": "transcribe", "language": language, "chunk_level": "segment"},
        job_id=job_id,
    )
    text = (result.get("text") or "").strip()
    if not text:
        raise ValueError("Ses kaydından metin çıkarılamadı")
    return text
