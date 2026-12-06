"""Mock üreticiler: fal'ı çağırmadan aynı biçimde sonuç döner, kredi harcamaz.

Frontend, kurgu ve pipeline geliştirmesi tamamen bu modda yapılır.
- stt: ses dosyasının yanındaki .txt dosyasını okur (yoksa sabit metin)
- llm: anı metnini cümlelere bölerek geçerli bir storyboard JSON'u üretir
- image: prompt'a göre renkli, numaralı bir yer tutucu görsel çizer
- tts: macOS'ta `say -v Yelda` (Türkçe), yoksa sessizlik
- music: sessizlik
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

from PIL import Image, ImageDraw

from .pipeline.util import load_font, run_ffmpeg

CAMERAS = ["zoom_in", "pan_right", "zoom_out", "pan_left"]


def _digest(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _split_sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if p.strip()]
    if len(parts) < 4:
        parts = [p.strip() for p in re.split(r"(?<=[.!?…,;])\s+", text) if p.strip()]
    while len(parts) < 4:
        parts.append(parts[-1] if parts else "Bir anı.")
    return parts


def mock_storyboard(memory: str, n: int = 5) -> dict:
    sentences = _split_sentences(memory)
    total = len(sentences)
    if total >= n:
        chunks = [" ".join(sentences[round(i * total / n):round((i + 1) * total / n)]) for i in range(n)]
    else:
        chunks = sentences + [sentences[-1]] * (n - total)
    return {
        "title": sentences[0][:60].rstrip(".,!? "),
        "character": "the narrator, an adult in casual everyday clothes",
        "mood": "warm nostalgic",
        "scenes": [
            {
                "narration": chunk[:220],
                "image_prompt": f"placeholder scene {i + 1}: {chunk[:120]}",
                "motion_prompt": "gentle natural movement, slow camera push in",
                "camera": CAMERAS[i % len(CAMERAS)],
            }
            for i, chunk in enumerate(chunks)
        ],
    }


def _mock_image(prompt: str, out_dir: Path) -> Path:
    key = _digest(prompt)
    dest = out_dir / f"img_{key}.png"
    if dest.exists():
        return dest
    w, h = 576, 1024
    hue = int(key[:2], 16)
    top = (40 + hue % 120, 60 + (hue * 3) % 120, 110 + (hue * 7) % 120)
    bottom = (15, 15, 30)
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)))
    font = load_font(26)
    draw.text((36, 60), "MOCK", font=load_font(48), fill=(255, 255, 255))
    words, line, y = prompt.split(), "", 140
    for word in words[:60]:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > w - 72:
            draw.text((36, y), line, font=font, fill=(235, 235, 245))
            line, y = word, y + 36
        else:
            line = trial
    if line:
        draw.text((36, y), line, font=font, fill=(235, 235, 245))
    img.save(dest)
    return dest


def _mock_tts(text: str, out_dir: Path) -> Path:
    key = _digest("tts", text)
    dest = out_dir / f"tts_{key}.m4a"
    if dest.exists():
        return dest
    if shutil.which("say"):
        aiff = out_dir / f"tts_{key}.aiff"
        proc = subprocess.run(["say", "-v", "Yelda", "-o", str(aiff), text], capture_output=True)
        if proc.returncode == 0 and aiff.exists():
            run_ffmpeg(["-i", str(aiff), "-c:a", "aac", str(dest)])
            aiff.unlink(missing_ok=True)
            return dest
    seconds = max(2.0, len(text) / 14)
    run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{seconds:.2f}",
                "-c:a", "aac", str(dest)])
    return dest


def _mock_silence(seconds: float, out_dir: Path) -> Path:
    dest = out_dir / f"music_{int(seconds)}.m4a"
    if not dest.exists():
        run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", str(seconds),
                    "-c:a", "aac", str(dest)])
    return dest


def _mock_clip(image_url: str, prompt: str, out_dir: Path) -> Path:
    """AI klibin yerine: görselden 5 sn'lik yakınlaşan klip."""
    from .pipeline.compose import FPS, scene_clip

    image = Path(unquote(urlparse(image_url).path))
    dest = out_dir / f"clip_{_digest(str(image), str(image.stat().st_mtime_ns), prompt)}.mp4"
    if not dest.exists():
        scene_clip(image, 5 * FPS, "zoom_in", None, dest)
    return dest


def _sync_run(kind: str, args: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    if kind == "stt":
        audio = Path(unquote(urlparse(args.get("audio_url", "")).path))
        sidecar = audio.with_suffix(".txt")
        text = sidecar.read_text(encoding="utf-8") if sidecar.exists() else (
            "Bugün sabah erkenden sahile indim. Deniz çok sakindi. "
            "Bir martı yanıma kondu. Kahvemi içip güneşin doğuşunu izledim."
        )
        return {"text": text.strip()}
    if kind == "llm":
        match = re.search(r"<ani>\s*(.*?)\s*</ani>", args.get("prompt", ""), re.S)
        memory = match.group(1) if match else args.get("prompt", "")
        count = re.search(r"Exactly (\d+) scenes", args.get("system_prompt", ""))
        n = int(count.group(1)) if count else 5
        return {"output": json.dumps(mock_storyboard(memory, n), ensure_ascii=False)}
    if kind == "image":
        path = _mock_image(args["prompt"], out_dir)
        return {"images": [{"url": path.resolve().as_uri(), "width": 576, "height": 1024}]}
    if kind == "tts":
        return {"audio": {"url": _mock_tts(args["text"], out_dir).resolve().as_uri()}}
    if kind == "video":
        return {"video": {"url": _mock_clip(args["image_url"], args.get("prompt", ""), out_dir).resolve().as_uri()}}
    if kind == "music":
        path = _mock_silence(float(args.get("seconds_total", 30)), out_dir)
        return {"audio_file": {"url": path.resolve().as_uri()}}
    raise ValueError(f"Mock'ta bilinmeyen tür: {kind}")


async def run(kind: str, args: dict, media_dir: Path) -> dict:
    return await asyncio.to_thread(_sync_run, kind, args, Path(media_dir) / "_mock")
