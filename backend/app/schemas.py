"""Storyboard sözleşmesi: ekibin ortak dili.

LLM bu şemaya uyan JSON üretir; kullanıcı onay ekranında bunu düzenler;
görsel, ses ve kurgu adımları yalnızca bu nesneyi okur.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Camera = Literal["zoom_in", "zoom_out", "pan_left", "pan_right"]

STYLES: dict[str, str] = {
    "sinematik": "cinematic film still, 35mm photography, natural light, shallow depth of field",
    "illustrasyon": "warm storybook illustration, soft watercolor textures, gentle colors",
    "anime": "anime style key visual, vibrant colors, detailed background",
    "belgesel": "candid documentary photograph, realistic, muted natural colors",
}


class Scene(BaseModel):
    index: int = 0
    narration: str = Field(min_length=1, max_length=300, description="Türkçe anlatım, 1–2 cümle")
    image_prompt: str = Field(min_length=3, max_length=800, description="İngilizce görsel tarifi")
    camera: Camera = "zoom_in"
    motion_prompt: str = Field(default="", max_length=400, description="İngilizce: klipte ne hareket ediyor")
    seed: int | None = Field(default=None, description="Aynı seed + prompt önbellekten döner")

    @field_validator("narration", "image_prompt")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())


class Storyboard(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    character: str = Field(default="", max_length=400, description="Her sahnede aynı karakter tarifi")
    mood: str = Field(default="warm nostalgic", max_length=120, description="Müzik için ruh hali")
    scenes: list[Scene] = Field(min_length=3, max_length=8)

    @model_validator(mode="after")
    def _number_scenes(self) -> "Storyboard":
        for i, scene in enumerate(self.scenes):
            scene.index = i
            if scene.seed is None:
                scene.seed = 1000 + i
        return self


def full_image_prompt(storyboard: Storyboard, scene: Scene, style: str) -> str:
    parts = [STYLES.get(style, STYLES["sinematik"])]
    if storyboard.character:
        parts.append(f"Main character: {storyboard.character}")
    parts.append(scene.image_prompt)
    parts.append("vertical composition, no text, no watermark")
    return ". ".join(p.rstrip(". ") for p in parts)
