import shutil
import time

import pytest
from fastapi.testclient import TestClient

from app.pipeline import run
from app.pipeline.util import media_duration

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg gerekli")

MEMORY = ("Bugün parkta kızıma bisiklet sürmeyi öğrettim. Arkasından tutup koştum. "
          "Sonra bıraktım ve tek başına gitti. Dönüp bana el salladı.")


async def test_mock_pipeline_produces_vertical_mp4(gen, tmp_path):
    _, sb = await run.plan(gen, text=MEMORY, job_id="t1")
    out = await run.render(gen, sb, "sinematik", tmp_path / "job", job_id="t1")
    assert out.exists()
    assert media_duration(out) >= 3 * len(sb.scenes) - 0.5
    assert gen.ledger.spent() == 0


def test_api_flow_requires_approval_before_render(settings):
    from app.main import app

    with TestClient(app) as client:
        job = client.post("/memories", data={"text": MEMORY, "style": "anime"}).json()
        job = _wait(client, job["id"], {"awaiting_approval", "failed"})
        assert job["status"] == "awaiting_approval", job["error"]
        assert job["video_url"] is None
        assert not any(job["scene_images"])  # onaydan önce görsel üretilmedi

        sb = job["storyboard"]
        sb["scenes"][0]["narration"] = "Düzenlenmiş ilk sahne."
        assert client.put(f"/jobs/{job['id']}/storyboard", json=sb).status_code == 200

        assert client.post(f"/jobs/{job['id']}/approve").status_code == 200
        job = _wait(client, job["id"], {"done", "failed"})
        assert job["status"] == "done", job["error"]
        assert job["storyboard"]["scenes"][0]["narration"] == "Düzenlenmiş ilk sahne."
        resp = client.get(job["video_url"])
        assert resp.status_code == 200 and resp.headers["content-type"] == "video/mp4"

        assert client.post(f"/jobs/{job['id']}/approve").status_code == 409
        assert client.get("/budget").json()["total_spent_usd"] == 0


def test_api_rejects_empty_input(settings):
    from app.main import app

    with TestClient(app) as client:
        assert client.post("/memories", data={"style": "anime"}).status_code == 422
        assert client.post("/memories", data={"text": "x", "style": "yok"}).status_code == 422


def _wait(client, job_id, states, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in states:
            return job
        time.sleep(0.3)
    raise AssertionError(f"İş zaman aşımına uğradı: {job}")
