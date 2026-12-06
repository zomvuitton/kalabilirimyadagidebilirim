import dataclasses
import time

from fastapi.testclient import TestClient

from app.config import PHASE_LIMITS_USD, VIDEO_TARGET
from app.pipeline import run
from app.pipeline.util import media_duration

MEMORY = ("Sabah babamla iskeleye gittik. Vapura bindik. Martılara simit attık. "
          "Karşıda balık ekmek yedik. Akşam eve döndük. Çok mutluyduk. Bir daha gideceğiz.")


async def test_five_ai_clips_make_the_video(gen, tmp_path):
    assert gen.settings.motion == "ai_video" and gen.settings.scene_count == 5
    _, sb = await run.plan(gen, text=MEMORY, job_id="v1")
    assert len(sb.scenes) == 5 and all(s.motion_prompt for s in sb.scenes)
    out = await run.render(gen, sb, "sinematik", tmp_path / "job", job_id="v1")
    assert len(list((tmp_path / "job").glob("clip_*.mp4"))) == 5
    assert media_duration(out) >= 5 * 5 - 0.5  # her sahne en az klip süresi kadar


def test_budget_split_guarantees_ten_videos_at_cap(settings):
    assert sum(PHASE_LIMITS_USD.values()) == 100
    assert PHASE_LIMITS_USD["alpha"] >= VIDEO_TARGET * settings.max_job_usd


def test_typical_video_fits_cap_in_both_qualities(gen):
    for quality in ("draft", "final"):
        gen.settings = dataclasses.replace(gen.settings, quality=quality)
        assert run.typical_estimate_usd(gen) <= gen.settings.max_job_usd


async def test_upload_reuses_url_for_same_file(gen, tmp_path, monkeypatch):
    gen.settings = dataclasses.replace(gen.settings, mode="real", fal_key="k")
    calls = []

    class FakeFal:
        async def upload_file(self, path):
            calls.append(path)
            return f"https://cdn.example/{len(calls)}"

    monkeypatch.setattr(gen, "_fal_client", lambda: FakeFal())
    f = tmp_path / "a.png"
    f.write_bytes(b"same")
    assert await gen.upload(f) == await gen.upload(f)
    assert len(calls) == 1


def test_approve_refused_when_over_cap_or_budget(settings, monkeypatch):
    from app.main import app

    with TestClient(app) as client:
        job = client.post("/memories", data={"text": MEMORY}).json()
        for _ in range(100):
            job = client.get(f"/jobs/{job['id']}").json()
            if job["status"] == "awaiting_approval":
                break
            time.sleep(0.2)
        assert job["estimate_usd"] > 0
        assert client.get("/budget").json()["videos_left_estimate"] >= VIDEO_TARGET

        s = app.state.settings
        s.mode, s.fal_key = "real", "k"
        s.max_job_usd = job["estimate_usd"] / 2
        r = client.post(f"/jobs/{job['id']}/approve")
        assert r.status_code == 409 and "sınır" in r.json()["detail"]

        s.max_job_usd = 6.0
        app.state.gen.ledger.record(mode="real", phase=s.phase, kind="x", endpoint="x",
                                    est_usd=PHASE_LIMITS_USD[s.phase] - 0.01, job_id=None)
        r = client.post(f"/jobs/{job['id']}/approve")
        assert r.status_code == 409 and "kaldı" in r.json()["detail"]
        assert client.get(f"/jobs/{job['id']}").json()["status"] == "awaiting_approval"  # hiçbir şey üretilmedi
