"""Görsel → 5 sn AI video klip (sahne başına bir klip, paralel)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from ..generation_client import GenerationClient
from ..schemas import Storyboard
from .util import first_url

NEGATIVE = "blurry, distorted faces, extra limbs, text, watermark, low quality"


def clip_args(spec, prompt: str, image_url: str, seed: int | None) -> dict:
    """Modeller farklı parametre adları kullanıyor; yeni model eklerken fal API sayfasındaki şemaya bakın."""
    args = {"prompt": prompt, "image_url": image_url}
    if "h3-max" in spec.endpoint:
        # Rehber kuralı: 5 sn, final dışında düşük çözünürlük. H3 Max klibin kendi sesini de üretir; kurguda atılır.
        args |= {"duration": 5, "resolution": spec.params.get("resolution", "480P"),
                 "prompt_expansion_mode": "balanced", "enable_safety_checker": True}
        if seed is not None:
            args["seed"] = seed
    elif "kling" in spec.endpoint:
        args |= {"duration": "5", "negative_prompt": NEGATIVE}
    return args


async def render_clips(gen: GenerationClient, storyboard: Storyboard, images: list[Path], job_dir: Path, *,
                       job_id: str | None = None, on_done=None) -> list[Path | None]:
    if gen.settings.motion != "ai_video":
        return [None] * len(images)
    sem = asyncio.Semaphore(gen.settings.max_parallel)
    spec = gen.spec("video")

    async def one(scene, image: Path) -> Path:
        async with sem:
            image_url = await gen.upload(image)
            prompt = scene.motion_prompt or scene.image_prompt
            if storyboard.character:
                prompt = f"{prompt}. Keep the main character consistent: {storyboard.character}"
            path = await gen.generate_file(
                "video", clip_args(spec, prompt, image_url, scene.seed),
                job_dir / f"clip_{scene.index:02d}", default_suffix=".mp4", job_id=job_id,
                pick=lambda r: first_url(r, prefer=("video",)),
            )
            if on_done:
                on_done(scene.index, path)
            return path

    return list(await asyncio.gather(*(one(s, img) for s, img in zip(storyboard.scenes, images))))
