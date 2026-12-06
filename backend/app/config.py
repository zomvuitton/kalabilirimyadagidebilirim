"""Ayarlar ve model kayıt defteri.

Görsel ve video modelleri "Egg Club × fal Model Guide" önerilerinden (fiyatlar 6 Aralık 2026 liste fiyatı).
STT, LLM, TTS ve müzik o rehberde yok: bunların adları ve fiyatları tahmindir, Faz 0'da doğrulanmalı.
Fiyatlar YAKLAŞIKTIR: model sayfasında görünen fiyat geçerlidir.
Bütçe defteri bu tahminlerle çalışır; fal panelindeki gerçek bakiyeyle haftalık karşılaştırın.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

TOTAL_CREDIT_USD = 100.0
# Hedef: 5 AI klipli en az 10 video. "alpha" = bu 10 videonun kilitli payı (10 × 6 USD tavan).
VIDEO_TARGET = 10
PHASE_LIMITS_USD: dict[str, float] = {
    "benchmark": 10.0,
    "dev": 20.0,
    "alpha": 60.0,
    "reserve": 10.0,
}


@dataclass(frozen=True)
class ModelSpec:
    endpoint: str
    est_usd: float  # çağrı başına sabit tahmin
    usd_per_1k_chars: float = 0.0  # TTS gibi metin uzunluğuna göre fiyatlananlar
    params: dict = field(default_factory=dict, hash=False, compare=False)  # ör. çözünürlük

    def estimate(self, args: dict) -> float:
        chars = len(str(args.get("text", "")))
        return round(self.est_usd + self.usd_per_1k_chars * chars / 1000, 5)


DEFAULT_MODELS: dict[str, ModelSpec] = {
    "stt": ModelSpec("fal-ai/wizper", 0.01),
    # fal-ai/any-llm kaldırıldı; yerine OpenRouter yönlendiricisi (token başına ücret, storyboard ~0,001 USD).
    "llm": ModelSpec("openrouter/router", 0.005),
    # Rehber: FLUX 3 Klein = taslak/varsayılan (~0,009 USD, 1K), H3 Image = final (~0,023 USD, 2K)
    "image_draft": ModelSpec("blackforestlabs/flux-3/klein/text-to-image", 0.009),
    "image_final": ModelSpec("minimax/h3-image/text-to-image", 0.023),
    "tts": ModelSpec("fal-ai/elevenlabs/tts/multilingual-v2", 0.0, usd_per_1k_chars=0.10),
    "music": ModelSpec("fal-ai/stable-audio", 0.02),
    # Rehber: H3 Max = video varsayılanı. Taslak 480p (0,05 USD/sn), final 768p (0,08 USD/sn); 5 sn klip.
    # 1080p ve FLUX 3 Max (0,85 USD/klip) yalnızca rezervden "kahraman" çekimler için.
    "video_draft": ModelSpec("minimax/h3-max/image-to-video", 0.25, params={"resolution": "480P"}),
    "video_final": ModelSpec("minimax/h3-max/image-to-video", 0.40, params={"resolution": "768P"}),
}


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "evet", "on"}


def _models_from_env() -> dict[str, ModelSpec]:
    models = dict(DEFAULT_MODELS)
    for kind, spec in DEFAULT_MODELS.items():
        endpoint = os.getenv(f"MODEL_{kind.upper()}") or spec.endpoint
        usd = os.getenv(f"MODEL_{kind.upper()}_USD")
        models[kind] = replace(spec, endpoint=endpoint, est_usd=float(usd) if usd else spec.est_usd,
                               params=dict(spec.params))
    return models


@dataclass
class Settings:
    mode: str = "mock"
    phase: str = "dev"
    quality: str = "draft"
    media_dir: Path = Path("media")
    db_path: Path = Path("lifesound.db")
    llm_model: str = "anthropic/claude-haiku-5.5,google/gemini-3-flash-preview,deepseek/deepseek-v4.1-flash"  # virgülle ayrılmış: ilki çalışmazsa sıradaki
    tts_voice: str = "Aria"
    enable_music: bool = True
    captions: bool = True
    max_parallel: int = 4
    models: dict[str, ModelSpec] = field(default_factory=lambda: dict(DEFAULT_MODELS))
    fal_key: str | None = field(default=None, repr=False)
    motion: str = "ai_video"  # ai_video: sahneler AI klip · ken_burns: durağan görsel + kamera hareketi
    scene_count: int = 5
    max_job_usd: float = 6.0  # bir videonun tahmini maliyeti bunu aşarsa üretim başlamaz

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        # ENV_FILE verilirse yalnızca o okunur (testler gerçek .env'deki anahtarı görmesin diye).
        load_dotenv(os.getenv("ENV_FILE") or find_dotenv(usecwd=True))
        settings = cls(
            mode=os.getenv("FAL_MODE", "mock").strip().lower(),
            phase=os.getenv("BUDGET_PHASE", "dev").strip().lower(),
            quality=os.getenv("QUALITY", "draft").strip().lower(),
            media_dir=Path(os.getenv("MEDIA_DIR", "media")),
            db_path=Path(os.getenv("DB_PATH", "lifesound.db")),
            llm_model=os.getenv("LLM_MODEL") or "anthropic/claude-haiku-5.5,google/gemini-3-flash-preview,deepseek/deepseek-v4.1-flash",
            tts_voice=os.getenv("TTS_VOICE", "Aria"),
            enable_music=_bool(os.getenv("ENABLE_MUSIC"), True),
            captions=_bool(os.getenv("CAPTIONS"), True),
            max_parallel=int(os.getenv("MAX_PARALLEL", "4")),
            models=_models_from_env(),
            fal_key=os.getenv("FAL_KEY") or None,
            motion=os.getenv("MOTION", "ai_video").strip().lower(),
            scene_count=int(os.getenv("SCENES", "5")),
            max_job_usd=float(os.getenv("MAX_JOB_USD", "6")),
        )
        settings = replace(settings, **overrides)
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.mode not in {"mock", "real"}:
            raise ValueError(f"FAL_MODE 'mock' ya da 'real' olmalı, gelen: {self.mode!r}")
        if self.quality not in {"draft", "final"}:
            raise ValueError(f"QUALITY 'draft' ya da 'final' olmalı, gelen: {self.quality!r}")
        if self.phase not in PHASE_LIMITS_USD:
            raise ValueError(f"BUDGET_PHASE şunlardan biri olmalı: {', '.join(PHASE_LIMITS_USD)}")
        if self.motion not in {"ai_video", "ken_burns"}:
            raise ValueError("MOTION 'ai_video' ya da 'ken_burns' olmalı")
        if not 3 <= self.scene_count <= 8:
            raise ValueError("Sahne sayısı 3 ile 8 arasında olmalı")
        if self.mode == "real" and not self.fal_key:
            raise ValueError("Gerçek mod için fal API anahtarı gerekli (arayüzden ya da .env içinde FAL_KEY)")

    @property
    def key_hint(self) -> str | None:
        if not self.fal_key:
            return None
        k = self.fal_key
        return f"{k[:4]}…{k[-4:]}" if len(k) > 10 else "••••"
