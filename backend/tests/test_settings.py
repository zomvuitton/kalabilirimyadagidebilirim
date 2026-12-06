from fastapi.testclient import TestClient


def test_key_and_mode_from_ui(settings, tmp_path):
    from app.main import app

    with TestClient(app) as client:
        s = client.get("/settings").json()
        assert s["mode"] == "mock" and s["has_key"] is False

        # Anahtarsız gerçek moda geçilemez
        assert client.post("/settings", json={"mode": "real"}).status_code == 422

        r = client.post("/settings", json={"fal_key": "abcd1234-secret-wxyz", "mode": "real", "remember": True})
        assert r.status_code == 200
        body = r.json()
        assert body["mode"] == "real" and body["has_key"] and body["key_hint"] == "abcd…wxyz"
        assert "secret" not in r.text  # anahtar asla geri dönmez
        assert app.state.gen.settings.fal_key == "abcd1234-secret-wxyz"  # istemci aynı ayarı görür
        env = (tmp_path / ".env").read_text()
        assert "FAL_KEY=abcd1234-secret-wxyz" in env and "FAL_MODE=real" in env

        assert client.post("/settings", json={"phase": "yok"}).status_code == 422
        assert client.post("/settings", json={"quality": "final", "phase": "alpha"}).json()["phase"] == "alpha"

        r = client.post("/settings", json={"clear_key": True}).json()
        assert r["mode"] == "mock" and r["has_key"] is False
        assert "FAL_KEY" not in (tmp_path / ".env").read_text()
