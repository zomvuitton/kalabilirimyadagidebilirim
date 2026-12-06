"""Pipeline'ın iki aşaması.

plan():   girdi (metin/ses) → transkript → storyboard.  Ucuz; kullanıcı onayı bekler.
render(): onaylı storyboard → görseller + seslendirme (paralel) → AI klipler + müzik (paralel) → kurgu → MP4.
Pahalı üretim yalnızca render() içinde, yani onaydan sonra yapılır.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Callable

from ..generation_client import GenerationClient
from ..memory import MemoryMeta
from ..schemas import Storyboard
from . import audio, compose, images, storyboard, stt, video
from .util import media_duration

Progress = Callable[[str, str], None]
CLIP_SECONDS = 5.0


def _noop(step: str, detail: str) -> None:
    pass


def estimate_render_usd(gen: GenerationClient, sb: Storyboard) -> float:
    """Onaylı storyboard'un gerçek modda tahmini maliyeti (önbellek hesaba katılmaz: üst sınır)."""
    s = gen.settings
    n = len(sb.scenes)
    total = n * gen.spec("image").est_usd
    total += sum(gen.spec("tts").estimate({"text": sc.narration}) for sc in sb.scenes)
    if s.motion == "ai_video":
        total += n * gen.spec("video").est_usd
    if s.enable_music:
        total += gen.spec("music").est_usd
    return round(total, 4)


def typical_estimate_usd(gen: GenerationClient) -> float:
    """Ortalama bir video (ayarlı sahne sayısı, ~80 karakter anlatım) için tahmin."""
    sb = Storyboard.model_validate({"title": "x", "scenes": [
        {"narration": "x" * 80, "image_prompt": "x x x"} for _ in range(gen.settings.scene_count)]})
    return estimate_render_usd(gen, sb)


async def plan(gen: GenerationClient, *, text: str | None = None, audio_path: Path | None = None,
               job_id: str | None = None, progress: Progress = _noop,
               meta: MemoryMeta | None = None) -> tuple[str, Storyboard]:
    if audio_path is not None:
        progress("transcribing", "Ses kaydı metne çevriliyor")
        transcript = await stt.transcribe(gen, audio_path, job_id=job_id)
    elif text and text.strip():
        transcript = text.strip()
    else:
        raise ValueError("Metin ya da ses kaydı gerekli")
    progress("planning", "Anı sahnelere bölünüyor")
    sb = await storyboard.make_storyboard(gen, transcript, job_id=job_id, meta=meta)
    return transcript, sb


async def render(gen: GenerationClient, sb: Storyboard, style: str, job_dir: Path, *,
                 job_id: str | None = None, progress: Progress = _noop,
                 meta: MemoryMeta | None = None, photo: Path | None = None) -> Path:
    job_dir.mkdir(parents=True, exist_ok=True)
    n = len(sb.scenes)
    counts = {"images": 0, "clips": 0}

    def counter(step: str, label: str):
        def done(index: int, path: Path) -> None:
            counts[step] += 1
            progress(step, f"{label}: {counts[step]}/{n}")
        return done

    progress("images", f"Sahne görselleri: 0/{n}")
    image_paths, narration_paths = await asyncio.gather(
        images.render_images(gen, sb, style, job_dir, job_id=job_id,
                             on_done=counter("images", "Sahne görselleri"), photo=photo),
        audio.render_narration(gen, sb, job_dir, job_id=job_id),
    )

    ai = gen.settings.motion == "ai_video"
    min_scene = CLIP_SECONDS if ai else compose.MIN_SCENE_S
    total = sum(max(min_scene, media_duration(p) + compose.TAIL_PAD_S) for p in narration_paths)
    if ai:
        progress("clips", f"Video klipler: 0/{n}")
    clip_paths, music = await asyncio.gather(
        video.render_clips(gen, sb, image_paths, job_dir, job_id=job_id,
                           on_done=counter("clips", "Video klipler")),
        audio.render_music(gen, sb, total, job_dir, job_id=job_id),
    )

    progress("composing", "Video kurgulanıyor")
    scenes = [
        compose.SceneAssets(image=img, narration=narr, camera=scene.camera, clip=clip,
                            caption=scene.narration if gen.settings.captions else None)
        for scene, img, narr, clip in zip(sb.scenes, image_paths, narration_paths, clip_paths)
    ]
    out = await asyncio.to_thread(compose.compose_video, scenes, music, job_dir / "work", job_dir / "video.mp4",
                                  meta.sound if meta else None)
    progress("done", "Video hazır")
    return out
