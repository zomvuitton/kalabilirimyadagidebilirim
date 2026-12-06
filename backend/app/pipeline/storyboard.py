"""Anlatı → Storyboard JSON (fal LLM uç noktası)."""

from __future__ import annotations

import json
import logging
import re

from pydantic import ValidationError

from ..generation_client import GenerationClient
from ..memory import MOOD_MUSIC, MemoryMeta, context_text
from ..schemas import Storyboard

log = logging.getLogger("lifesound.storyboard")

# AI klipler 5 sn; anlatım buna sığmalı (Türkçe ~15 karakter/sn).
NARRATION_CHARS = {"ai_video": 90, "ken_burns": 200}


def system_prompt(scene_count: int, motion: str) -> str:
    max_chars = NARRATION_CHARS.get(motion, 200)
    return f"""You turn a personal memory into a short vertical video storyboard.
Return ONLY a JSON object, no markdown, matching exactly:
{{
  "title": "short Turkish title",
  "character": "English visual description of the narrator kept identical in every scene (age range, hair, clothing); neutral if unknown",
  "mood": "2-4 English words for background music",
  "scenes": [
    {{"narration": "Turkish, first person, one short sentence, max {max_chars} characters",
     "image_prompt": "English, concrete visual description of the opening frame: setting, action, time of day, lighting. Refer to the narrator as 'the main character'. No text in the image.",
     "motion_prompt": "English, what moves during the next 5 seconds (people, water, light, camera); simple and physically plausible",
     "camera": "zoom_in | zoom_out | pan_left | pan_right"}}
  ]
}}
Rules:
- Exactly {scene_count} scenes in chronological order; together the narrations retell the whole memory.
- Stay faithful: do not invent major events, people or places that are not in the memory.
- Never depict real public figures. Keep everything safe for all ages.
- Vary camera moves between consecutive scenes."""


def build_prompt(memory: str, meta: MemoryMeta | None = None) -> str:
    context = ""
    if meta is not None:
        context = ("Context from the memory card (use place, time and sensory details in the image prompts):\n"
                   f"{context_text(meta)}\n")
    return f"{context}Memory (may be Turkish):\n<ani>\n{memory.strip()}\n</ani>\nReturn the JSON storyboard."


def parse_storyboard(raw: str) -> Storyboard:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("LLM çıktısında JSON bulunamadı")
    return Storyboard.model_validate(json.loads(text[start:end + 1]))


def llm_models(setting: str) -> list[str]:
    return [m.strip() for m in setting.split(",") if m.strip()]


async def _ask(gen: GenerationClient, system: str, prompt: str, *, job_id: str | None, use_cache: bool) -> str:
    """Modelleri sırayla dener: biri kaldırılmış ya da hata veriyorsa sıradakine geçer."""
    errors = []
    for model in llm_models(gen.settings.llm_model):
        try:
            result = await gen.run(
                "llm",
                {"model": model, "system_prompt": system, "prompt": prompt, "temperature": 0.4, "max_tokens": 2000},
                job_id=job_id, use_cache=use_cache,
            )
            return result.get("output", "")
        except Exception as exc:  # noqa: BLE001 — bütçe hatası dahil hepsini topla
            if exc.__class__.__name__ == "BudgetExceeded":
                raise
            log.warning("LLM modeli %s başarısız: %s", model, exc)
            errors.append(f"{model}: {str(exc)[:200]}")
    raise RuntimeError("Sahne planlayıcı modellerin hiçbiri yanıt vermedi. LLM_MODEL ayarını kontrol edin. "
                       + " | ".join(errors))


def _apply_meta(sb: Storyboard, meta: MemoryMeta | None) -> Storyboard:
    if meta is not None:
        if meta.title:
            sb.title = meta.title
        sb.mood = MOOD_MUSIC[meta.mood]  # müziğin havasını kullanıcının seçtiği duygu belirler
    return sb


async def make_storyboard(gen: GenerationClient, memory: str, *, job_id: str | None = None,
                          meta: MemoryMeta | None = None) -> Storyboard:
    n, motion = gen.settings.scene_count, gen.settings.motion
    prompt = build_prompt(memory, meta)
    last_error: Exception | None = None
    fallback: Storyboard | None = None
    for attempt in range(2):
        if last_error is not None:
            prompt = (f"{build_prompt(memory, meta)}\n\nYour previous answer was invalid: {last_error}. "
                      "Return only valid JSON matching the schema.")
        raw = await _ask(gen, system_prompt(n, motion), prompt, job_id=job_id, use_cache=attempt == 0)
        try:
            sb = parse_storyboard(raw)
        except (ValueError, ValidationError) as exc:
            last_error = exc
            continue
        if len(sb.scenes) == n:
            return _apply_meta(sb, meta)
        fallback = sb
        last_error = ValueError(f"expected exactly {n} scenes, got {len(sb.scenes)}")
    if fallback is not None:
        log.warning("Storyboard %d sahne yerine %d sahneyle kabul edildi", n, len(fallback.scenes))
        return _apply_meta(fallback, meta)
    raise ValueError(f"Geçerli storyboard üretilemedi: {last_error}")
