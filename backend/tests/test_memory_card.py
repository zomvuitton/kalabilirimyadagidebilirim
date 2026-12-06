import io
import time

from fastapi.testclient import TestClient
from PIL import Image

from app.memory import MemoryMeta, context_text, visual_theme
from app.pipeline import run
from app.pipeline.util import media_duration

STORY = ("Akşamüstü sahilde oturduk. Deniz kokusu vardı. Dalgalar kayalara vuruyordu. "
         "Güneş batarken sustuk. Sonra eve yürüdük.")


def test_meta_parsing_and_theme():
    meta = MemoryMeta.model_validate({"title": "  ", "date": "", "mood": "huzurlu", "sound": "dalga",
                                      "scents": "Deniz Tuzu, , Güneş Kremi"})
    assert meta.title is None and meta.date is None
    assert meta.scents == ["Deniz Tuzu", "Güneş Kremi"]
    theme = visual_theme(meta, STORY)
    assert theme["particleType"] == "waves" and theme["tempo"] == "slow"
    assert "sea waves" in context_text(meta) and "Deniz Tuzu" in context_text(meta)


async def test_title_and_mood_from_card_and_ambient_layer(gen, tmp_path):
    meta = MemoryMeta(title="Bozcaada", mood="melankolik", sound="yagmur")
    _, sb = await run.plan(gen, text=STORY, job_id="m1", meta=meta)
    assert sb.title == "Bozcaada" and "melancholic" in sb.mood
    out = await run.render(gen, sb, "sinematik", tmp_path / "job", job_id="m1", meta=meta)
    assert media_duration(out) > 20


async def test_photo_becomes_first_scene(gen, tmp_path):
    photo = tmp_path / "foto.png"
    Image.new("RGB", (800, 600), (200, 50, 50)).save(photo)
    _, sb = await run.plan(gen, text=STORY, job_id="p1")
    await run.render(gen, sb, "sinematik", tmp_path / "job", job_id="p1", photo=photo)
    with Image.open(tmp_path / "job" / "scene_00.jpg") as first:
        assert first.getpixel((10, 10))[0] > 150  # kırmızı: kullanıcının fotoğrafı
    assert gen.ledger.job_cost("p1", "mock") > 0


def test_api_accepts_memory_card_with_photo(settings):
    from app.main import app

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (0, 0, 255)).save(buf, "PNG")
    with TestClient(app) as client:
        r = client.post("/memories", data={"text": STORY, "title": "Gün Batımı", "location": "Bozcaada",
                                           "date": "2024-08-18", "mood": "huzurlu", "intensity": "4",
                                           "sound": "dalga", "scents": "Deniz Tuzu"},
                        files={"photo": ("foto.png", buf.getvalue(), "image/png")})
        assert r.status_code == 200, r.text
        job = r.json()
        assert job["meta"]["location"] == "Bozcaada" and job["has_photo"]
        assert job["visual_theme"]["particleType"] == "waves"
        for _ in range(100):
            job = client.get(f"/jobs/{job['id']}").json()
            if job["status"] != "planning":
                break
            time.sleep(0.2)
        assert job["storyboard"]["title"] == "Gün Batımı"

        bad = client.post("/memories", data={"text": STORY, "mood": "kızgın"})
        assert bad.status_code == 422
