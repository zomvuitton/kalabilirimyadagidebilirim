"""Sahne görselleri: paralel üretim, iş klasörüne indirme."""

from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image, ImageOps

from ..generation_client import GenerationClient
from ..schemas import Storyboard, full_image_prompt


# 9:16. H3 Image en az 655.360 piksel istiyor; 2K sınıfı boyut final kalite için.
SIZE_1K = {"width": 576, "height": 1024}
SIZE_2K = {"width": 1152, "height": 2048}


def image_args(endpoint: str, prompt: str, seed: int | None) -> tuple[dict, str | None]:
    """(modele gidecek parametreler, önbellek etiketi). Parametre adları fal API sayfalarından."""
    if "h3-image" in endpoint:
        # H3 Image seed almıyor: seed'i önbellek etiketine koyuyoruz ki "sahneyi yenile" yeni görsel üretsin.
        return {"prompt": prompt, "image_size": SIZE_2K, "num_images": 1, "output_format": "jpeg"}, f"seed:{seed}"
    return {
        "prompt": prompt,
        "image_size": SIZE_1K,
        "num_images": 1,
        "seed": seed,
        "enable_safety_checker": True,
        "output_format": "jpeg",
    }, None


def use_photo(photo: Path, dest: Path) -> Path:
    """Kullanıcının fotoğrafı ilk sahne olur: yön düzeltilir, EXIF (konum vb.) atılır, JPEG'e çevrilir."""
    with Image.open(photo) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((2048, 2048))
        img.save(dest, "JPEG", quality=92)
    return dest


async def render_images(gen: GenerationClient, storyboard: Storyboard, style: str, job_dir: Path, *,
                        job_id: str | None = None, on_done=None, photo: Path | None = None) -> list[Path]:
    sem = asyncio.Semaphore(gen.settings.max_parallel)

    async def one(scene) -> Path:
        if photo is not None and scene.index == 0:
            path = await asyncio.to_thread(use_photo, photo, job_dir / "scene_00.jpg")
            if on_done:
                on_done(scene.index, path)
            return path
        async with sem:
            prompt = full_image_prompt(storyboard, scene, style)
            args, tag = image_args(gen.spec("image").endpoint, prompt, scene.seed)
            path = await gen.generate_file(
                "image", args, job_dir / f"scene_{scene.index:02d}", default_suffix=".jpg", job_id=job_id,
                pick=lambda r: r["images"][0]["url"], cache_tag=tag,
            )
            if on_done:
                on_done(scene.index, path)
            return path

    return list(await asyncio.gather(*(one(s) for s in storyboard.scenes)))
