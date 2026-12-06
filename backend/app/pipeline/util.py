"""Ortak yardımcılar: indirme, URL bulma, ffmpeg/ffprobe çağrıları, font yükleme."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx
from PIL import ImageFont

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def first_url(result, prefer: tuple[str, ...] = ()) -> str:
    """fal sonuçlarında ilk dosya URL'sini bulur (modeller farklı anahtarlar kullanabiliyor)."""
    if isinstance(result, dict):
        for key in prefer:
            if key in result:
                try:
                    return first_url(result[key])
                except ValueError:
                    pass
        if isinstance(result.get("url"), str):
            return result["url"]
        for value in result.values():
            try:
                return first_url(value)
            except ValueError:
                continue
    elif isinstance(result, list):
        for item in result:
            try:
                return first_url(item)
            except ValueError:
                continue
    elif isinstance(result, str) and result.startswith(("http://", "https://", "file://")):
        return result
    raise ValueError("Sonuçta dosya URL'si bulunamadı")


def suffix_from_url(url: str, default: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    return suffix if suffix and len(suffix) <= 5 else default


async def fetch_to(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(url)
    if parsed.scheme == "file":
        src = Path(unquote(parsed.path))
        if not src.exists():
            raise FileNotFoundError(src)
        shutil.copyfile(src, dest)
        return dest
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        async with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with dest.open("wb") as fh:
                async for chunk in resp.aiter_bytes():
                    fh.write(chunk)
    return dest


class FFmpegError(RuntimeError):
    pass


def run_ffmpeg(args: list[str]) -> None:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg hatası ({proc.returncode}): {proc.stderr[-2000:]}")


async def run_ffmpeg_async(args: list[str]) -> None:
    await asyncio.to_thread(run_ffmpeg, args)


def media_duration(path: Path) -> float:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise FFmpegError(f"Süre okunamadı: {path}: {proc.stderr[-500:]}")
    return float(proc.stdout.strip())
