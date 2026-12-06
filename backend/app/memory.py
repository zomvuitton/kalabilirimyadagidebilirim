"""Çok duyulu anı kartı (Sensory Memories'ten): başlık, mekân, tarih, duygu, yoğunluk, ortam sesi, kokular.

Bu bilgiler üç yerde kullanılır:
- storyboard: LLM'e bağlam (mekân, zaman, duyusal detaylar görsellere yansır; duygu müziğin havasını belirler)
- kurgu: ortam sesi katmanı (FFmpeg ile yerelde üretilir, kredi harcamaz)
- arayüz: görsel tema (palet + parçacık türü + tempo) bekleme sahnesinde ve arşiv kartlarında
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Mood = Literal["nostaljik", "huzurlu", "heyecanli", "melankolik", "neseli"]
Sound = Literal["yok", "dalga", "yagmur", "kafe", "orman", "gece"]

MOOD_MUSIC = {
    "nostaljik": "nostalgic warm",
    "huzurlu": "calm peaceful ambient",
    "heyecanli": "upbeat energetic",
    "melankolik": "melancholic soft piano",
    "neseli": "joyful bright",
}
MOOD_PALETTES = {
    "nostaljik": ["#1f1c2c", "#928dab", "#f6d365"],
    "huzurlu": ["#0f2027", "#2c5364", "#74ebd5"],
    "heyecanli": ["#2b1055", "#7597de", "#ff6a88"],
    "melankolik": ["#141e30", "#243b55", "#89a7c2"],
    "neseli": ["#1d2b64", "#f8cdda", "#ffd200"],
}
SOUND_WORDS = {
    "dalga": "sea waves", "yagmur": "rain", "kafe": "busy cafe", "orman": "wind in a forest", "gece": "quiet night",
}


class MemoryMeta(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=120)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    mood: Mood = "nostaljik"
    intensity: int = Field(default=3, ge=1, le=5)
    sound: Sound = "yok"
    scents: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("title", "location", mode="before")
    @classmethod
    def _blank(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v

    @field_validator("date", mode="before")
    @classmethod
    def _blank_date(cls, v):
        return v or None

    @field_validator("scents", mode="before")
    @classmethod
    def _split(cls, v):
        if isinstance(v, str):
            v = v.split(",")
        return [s.strip()[:40] for s in v or [] if s and s.strip()][:10]


def context_text(meta: MemoryMeta) -> str:
    """LLM için bağlam satırları (boş alanlar atlanır)."""
    lines = []
    if meta.title:
        lines.append(f"Title: {meta.title}")
    if meta.location:
        lines.append(f"Place: {meta.location}")
    if meta.date:
        lines.append(f"Date: {meta.date}")
    lines.append(f"Feeling: {meta.mood} (intensity {meta.intensity}/5)")
    if meta.sound != "yok":
        lines.append(f"Ambient sound: {SOUND_WORDS[meta.sound]}")
    if meta.scents:
        lines.append(f"Smells remembered: {', '.join(meta.scents)}")
    return "\n".join(lines)


def visual_theme(meta: MemoryMeta, story: str = "") -> dict:
    """Sensory Memories'teki generateVisualTheme'in aynısı."""
    text = f"{story} {' '.join(meta.scents)}".lower()
    if meta.sound == "yagmur" or "yağmur" in text or "toprak" in text:
        particle = "rain"
    elif meta.sound == "dalga" or "deniz" in text or "sahil" in text:
        particle = "waves"
    elif meta.sound == "kafe" or "kahve" in text or "çay" in text:
        particle = "steam"
    elif meta.sound == "orman" or "çam" in text or "orman" in text:
        particle = "fireflies"
    else:
        particle = "stars"
    return {
        "palette": MOOD_PALETTES[meta.mood],
        "particleType": particle,
        "tempo": "fast" if meta.mood in {"heyecanli", "neseli"} else "slow",
    }
