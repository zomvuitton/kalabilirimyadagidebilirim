"""Faz 0 model kıyaslaması: aynı anılar için modelleri yan yana karşılaştırır.

Çıktı: benchmark_out/<zaman>/index.html (galeri) + summary.csv (model başına maliyet ve süre).
Harcama 'benchmark' bütçe kalemine (15 USD) yazılır.

Örnek:
  uv run python scripts/benchmark.py --limit 5                                   # mock, 0 USD
  uv run python scripts/benchmark.py --limit 5 --real \
      --image-models blackforestlabs/flux-3/klein/text-to-image,minimax/h3-image/text-to-image \
      --tts-models fal-ai/elevenlabs/tts/multilingual-v2
Not: flux dışındaki görsel modelleri farklı parametre adları kullanabilir (ör. aspect_ratio);
yeni model eklerken fal sayfasındaki şemaya bakıp IMAGE_ARG_OVERRIDES'a ekleyin.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import html
import sys
import time
from datetime import datetime
from pathlib import Path

from app.config import Settings
from app.generation_client import GenerationClient
from app.pipeline import stt
from app.pipeline.images import image_args
from app.pipeline.storyboard import make_storyboard
from app.pipeline.util import first_url
from app.schemas import full_image_prompt

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".ogg", ".webm"}
IMAGE_ARG_OVERRIDES: dict[str, dict] = {
    # "fal-ai/imagen4/preview": {"aspect_ratio": "9:16", "image_size": None},
}


def wer(ref: str, hyp: str) -> float:
    r, h = ref.lower().split(), hyp.lower().split()
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(1, len(r))


def args_for(model: str, prompt: str, seed: int) -> dict:
    args, _ = image_args(model, prompt, seed)
    for k, v in IMAGE_ARG_OVERRIDES.get(model, {}).items():
        if v is None:
            args.pop(k, None)
        else:
            args[k] = v
    return args


async def bench(a, gen: GenerationClient, out: Path) -> None:
    files = sorted(p for p in a.memories.glob("*.txt"))[: a.limit]
    audios = sorted(p for p in a.memories.iterdir() if p.suffix.lower() in AUDIO_EXT)
    image_models = [m.strip() for m in a.image_models.split(",") if m.strip()]
    tts_models = [m.strip() for m in a.tts_models.split(",") if m.strip()]
    stats = {m: {"kind": "image", "n": 0, "seconds": 0.0} for m in image_models}
    stats |= {m: {"kind": "tts", "n": 0, "seconds": 0.0} for m in tts_models}
    sections, stt_rows = [], []

    for path in files:
        memory = path.read_text(encoding="utf-8")
        sb = await make_storyboard(gen, memory, job_id="bench:llm")
        cells: dict[str, list[Path]] = {}
        for model in image_models:
            t0 = time.monotonic()
            cells[model] = await asyncio.gather(*(
                gen.generate_file("image", args_for(model, full_image_prompt(sb, s, a.style), s.seed or 0),
                                  out / "img" / f"{path.stem}_{s.index}_{model.replace('/', '_')}",
                                  default_suffix=".png", endpoint=model, job_id=f"bench:{model}",
                                  pick=lambda r: r["images"][0]["url"])
                for s in sb.scenes))
            stats[model]["n"] += len(sb.scenes)
            stats[model]["seconds"] += time.monotonic() - t0
        voices = {}
        for model in tts_models:
            t0 = time.monotonic()
            voices[model] = await gen.generate_file(
                "tts", {"text": sb.scenes[0].narration, "voice": gen.settings.tts_voice},
                out / "audio" / f"{path.stem}_{model.replace('/', '_')}", default_suffix=".mp3",
                endpoint=model, job_id=f"bench:{model}",
                pick=lambda r: first_url(r, prefer=("audio", "audio_url")))
            stats[model]["n"] += 1
            stats[model]["seconds"] += time.monotonic() - t0
        sections.append(render_section(path.stem, sb, cells, voices, out))
        print(f"  {path.name}: {len(sb.scenes)} sahne")

    for audio in audios:
        ref = audio.with_suffix(".txt")
        hyp = await stt.transcribe(gen, audio, job_id="bench:stt")
        score = wer(ref.read_text(encoding="utf-8"), hyp) if ref.exists() else None
        stt_rows.append((audio.name, hyp, score))

    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["model", "tür", "üretim", "tahmini_usd", "ortalama_sn"])
        for model, s in stats.items():
            cost = gen.ledger.job_cost(f"bench:{model}", gen.settings.mode)
            w.writerow([model, s["kind"], s["n"], f"{cost:.4f}", f"{s['seconds'] / max(1, s['n']):.2f}"])
    (out / "index.html").write_text(render_page(image_models, sections, stt_rows), encoding="utf-8")


def render_section(name, sb, cells, voices, out: Path) -> str:
    rel = lambda p: html.escape(str(p.relative_to(out)))
    head = "".join(f"<th>{html.escape(m)}</th>" for m in cells)
    rows = "".join(
        f"<tr><td class=n>{html.escape(s.narration)}<br><small>{html.escape(s.image_prompt)}</small></td>"
        + "".join(f"<td><img src='{rel(cells[m][s.index])}'></td>" for m in cells) + "</tr>"
        for s in sb.scenes)
    audio = "".join(f"<p>{html.escape(m)}: <audio controls src='{rel(p)}'></audio></p>" for m, p in voices.items())
    return f"<h2>{html.escape(name)} · {html.escape(sb.title)}</h2>{audio}<table><tr><th>Sahne</th>{head}</tr>{rows}</table>"


def render_page(models, sections, stt_rows) -> str:
    stt_html = ""
    if stt_rows:
        stt_html = "<h2>Ses → metin</h2><table><tr><th>Dosya</th><th>Transkript</th><th>WER</th></tr>" + "".join(
            f"<tr><td>{html.escape(n)}</td><td>{html.escape(t)}</td><td>{'' if s is None else f'{s:.0%}'}</td></tr>"
            for n, t, s in stt_rows) + "</table>"
    return ("<!doctype html><meta charset=utf-8><title>Faz 0 kıyaslama</title><style>"
            "body{font-family:system-ui;margin:24px}table{border-collapse:collapse;margin-bottom:32px}"
            "td,th{border:1px solid #ddd;padding:6px;vertical-align:top}img{width:220px}"
            ".n{max-width:280px;font-size:14px}small{color:#777}</style>"
            "<h1>Faz 0 model kıyaslaması</h1><p>Her görsele 1–5 puan verin: anıya sadakat, "
            "karakter tutarlılığı, estetik. Toplam maliyet ve süre için summary.csv.</p>"
            + stt_html + "".join(sections))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--memories", type=Path, default=Path("eval/memories"))
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--image-models",
                    default="blackforestlabs/flux-3/klein/text-to-image,minimax/h3-image/text-to-image")
    ap.add_argument("--tts-models", default="")
    ap.add_argument("--style", default="sinematik")
    ap.add_argument("--real", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()

    settings = Settings.from_env(phase="benchmark", **({"mode": "real"} if a.real else {}))
    gen = GenerationClient(settings)
    n_mem = min(a.limit, len(list(a.memories.glob("*.txt"))))
    n_models = len([m for m in a.image_models.split(",") if m.strip()])
    approx = n_mem * 6 * n_models * settings.models["image_final"].est_usd + n_mem * 0.02
    left = gen.ledger.summary()["phases"]["benchmark"]["remaining_usd"]
    print(f"Mod: {settings.mode} · {n_mem} anı × {n_models} görsel modeli · üst tahmin ~{approx:.2f} USD "
          f"· benchmark bütçesinde kalan {left:.2f} USD")
    if settings.mode == "real" and not a.yes and input("Devam? [e/h] ").strip().lower() not in {"e", "evet", "y"}:
        return 1

    out = Path("benchmark_out") / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    asyncio.run(bench(a, gen, out))
    print(f"Galeri: {out / 'index.html'}\nÖzet: {out / 'summary.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
