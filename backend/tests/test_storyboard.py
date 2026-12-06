import json

import pytest
from pydantic import ValidationError

from app.mock import mock_storyboard
from app.pipeline.storyboard import make_storyboard, parse_storyboard
from app.schemas import Storyboard, full_image_prompt

MEMORY = ("Sabah sahile indim. Deniz çok sakindi. Bir martı yanıma kondu. "
          "Kahvemi içtim. Güneş yükseldi. Eve döndüm.")


def test_parse_accepts_fenced_json_and_numbers_scenes():
    raw = "```json\n" + json.dumps(mock_storyboard(MEMORY), ensure_ascii=False) + "\n```"
    sb = parse_storyboard(raw)
    assert 4 <= len(sb.scenes) <= 6
    assert [s.index for s in sb.scenes] == list(range(len(sb.scenes)))
    assert all(s.seed is not None for s in sb.scenes)


def test_rejects_bad_camera_and_too_few_scenes():
    with pytest.raises(ValidationError):
        Storyboard.model_validate({"title": "x", "scenes": [
            {"narration": "a", "image_prompt": "abc", "camera": "spin"}] * 3})
    with pytest.raises(ValidationError):
        Storyboard.model_validate({"title": "x", "scenes": [{"narration": "a", "image_prompt": "abc"}]})


def test_parse_without_json_raises():
    with pytest.raises(ValueError):
        parse_storyboard("üzgünüm, yapamam")


def test_full_prompt_keeps_character_in_every_scene():
    sb = Storyboard.model_validate(mock_storyboard(MEMORY) | {"character": "a woman in a red coat"})
    for scene in sb.scenes:
        assert "a woman in a red coat" in full_image_prompt(sb, scene, "anime")


async def test_make_storyboard_retries_once_on_invalid_output(gen, monkeypatch):
    calls = []

    async def fake_run(kind, args, **kw):
        calls.append(kw.get("use_cache"))
        if len(calls) == 1:
            return {"output": "geçersiz"}
        return {"output": json.dumps(mock_storyboard(MEMORY), ensure_ascii=False)}

    monkeypatch.setattr(gen, "run", fake_run)
    sb = await make_storyboard(gen, MEMORY)
    assert len(calls) == 2 and calls[1] is False  # ikinci deneme önbellekten gelmemeli
    assert sb.scenes


async def test_falls_back_to_next_llm_model_when_first_is_gone(gen, monkeypatch):
    gen.settings.llm_model = "gone/model, good/model"
    tried = []

    async def fake_run(kind, args, **kw):
        tried.append(args["model"])
        if args["model"] == "gone/model":
            raise RuntimeError("gone/model is no longer available on OpenRouter")
        return {"output": json.dumps(mock_storyboard(MEMORY), ensure_ascii=False)}

    monkeypatch.setattr(gen, "run", fake_run)
    sb = await make_storyboard(gen, MEMORY)
    assert tried == ["gone/model", "good/model"] and len(sb.scenes) == 5


async def test_reports_all_models_when_none_work(gen, monkeypatch):
    gen.settings.llm_model = "a/x,b/y"

    async def fake_run(kind, args, **kw):
        raise RuntimeError("no provider")

    monkeypatch.setattr(gen, "run", fake_run)
    with pytest.raises(RuntimeError, match="a/x.*b/y"):
        await make_storyboard(gen, MEMORY)
