"""Arayüzsüz uçtan uca çalıştırma.

Örnekler:
  uv run python scripts/run_pipeline.py eval/memories/01.txt            # mock, 0 USD
  uv run python scripts/run_pipeline.py eval/memories/01.txt --real     # gerçek fal, taslak kalite
  uv run python scripts/run_pipeline.py kayit.m4a --real --final --style anime
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

from app.config import Settings
from app.generation_client import GenerationClient
from app.pipeline import run
from app.schemas import STYLES

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".ogg", ".webm", ".aac", ".flac"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Anıdan videoya pipeline")
    ap.add_argument("input", type=Path, help=".txt anı metni ya da ses kaydı")
    ap.add_argument("--style", default="sinematik", choices=sorted(STYLES))
    ap.add_argument("--real", action="store_true", help="Gerçek fal çağrıları (kredi harcar)")
    ap.add_argument("--final", action="store_true", help="Final kalite modeller")
    ap.add_argument("--phase", help="Bütçe kalemi: benchmark|dev|alpha|reserve")
    ap.add_argument("--yes", action="store_true", help="Storyboard onayını sormadan devam et")
    a = ap.parse_args()

    overrides = {}
    if a.real:
        overrides["mode"] = "real"
    if a.final:
        overrides["quality"] = "final"
    if a.phase:
        overrides["phase"] = a.phase
    try:
        settings = Settings.from_env(**overrides)
    except ValueError as exc:
        print(f"Ayar hatası: {exc}", file=sys.stderr)
        return 2
    gen = GenerationClient(settings)
    job_id = f"cli-{uuid.uuid4().hex[:8]}"
    job_dir = settings.media_dir / "jobs" / job_id

    print(f"Mod: {settings.mode} · kalite: {settings.quality} · bütçe kalemi: {settings.phase} · iş: {job_id}")
    progress = lambda step, detail: print(f"  [{step}] {detail}")
    t0 = time.monotonic()

    is_audio = a.input.suffix.lower() in AUDIO_EXT
    transcript, sb = asyncio.run(run.plan(
        gen, text=None if is_audio else a.input.read_text(encoding="utf-8"),
        audio_path=a.input if is_audio else None, job_id=job_id, progress=progress))

    print(f"\nStoryboard: {sb.title}")
    for s in sb.scenes:
        print(f"  {s.index + 1}. [{s.camera}] {s.narration}")
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "storyboard.json").write_text(sb.model_dump_json(indent=2), encoding="utf-8")

    if not a.yes and input("\nOnaylıyor musunuz? [e/h] ").strip().lower() not in {"e", "evet", "y", "yes"}:
        print("İptal edildi; görsel ve ses üretilmedi.")
        return 1

    out = asyncio.run(run.render(gen, sb, a.style, job_dir, job_id=job_id, progress=progress))
    elapsed = time.monotonic() - t0
    real_cost = gen.ledger.job_cost(job_id, "real")
    mock_cost = gen.ledger.job_cost(job_id, "mock")
    print(f"\nVideo: {out}")
    print(f"Süre: {elapsed:.1f} sn · bu iş: {real_cost:.4f} USD"
          + (f" (gerçek modda ~{mock_cost:.4f} USD tutardı)" if settings.mode == "mock" else ""))
    print("Bütçe:", json.dumps(gen.ledger.summary()["phases"][settings.phase], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
