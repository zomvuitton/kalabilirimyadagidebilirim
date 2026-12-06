import dataclasses

import pytest

from app.budget import BudgetExceeded, Ledger, ResultCache, connect
from app.config import PHASE_LIMITS_USD
from app.generation_client import GenerationClient


@pytest.fixture
def real_gen(settings, monkeypatch):
    monkeypatch.setenv("FAL_KEY", "test-key")
    real = dataclasses.replace(settings, mode="real", fal_key="test-key")
    conn = connect(real.db_path)
    gen = GenerationClient(real, Ledger(conn), ResultCache(conn))
    gen.fal_calls = []

    async def fake_fal(endpoint, args):
        gen.fal_calls.append(endpoint)
        return {"images": [{"url": "https://example.invalid/x.png"}]}

    monkeypatch.setattr(gen, "_call_fal", fake_fal)
    return gen


async def test_real_call_is_recorded_and_cached(real_gen):
    args = {"prompt": "a cat", "seed": 1}
    await real_gen.run("image", args, job_id="j1")
    await real_gen.run("image", args, job_id="j1")
    assert len(real_gen.fal_calls) == 1  # ikinci çağrı önbellekten
    assert real_gen.ledger.job_cost("j1") == pytest.approx(real_gen.spec("image").est_usd)


async def test_refuses_when_phase_budget_exhausted(real_gen):
    ledger = real_gen.ledger
    ledger.record(mode="real", phase="dev", kind="image", endpoint="x",
                  est_usd=PHASE_LIMITS_USD["dev"] - 0.001, job_id=None)
    with pytest.raises(BudgetExceeded):
        await real_gen.run("image", {"prompt": "a dog", "seed": 2})
    assert real_gen.fal_calls == []  # fal hiç çağrılmadı


async def test_refuses_when_total_credit_exhausted(real_gen):
    for phase in ("benchmark", "alpha", "reserve"):
        real_gen.ledger.record(mode="real", phase=phase, kind="x", endpoint="x",
                               est_usd=PHASE_LIMITS_USD[phase], job_id=None)
    real_gen.ledger.record(mode="real", phase="dev", kind="x", endpoint="x", est_usd=29.999, job_id=None)
    with pytest.raises(BudgetExceeded):
        await real_gen.run("image", {"prompt": "a bird", "seed": 3})


async def test_failed_call_releases_reservation(real_gen, monkeypatch):
    async def boom(endpoint, args):
        raise RuntimeError("fal down")

    monkeypatch.setattr(real_gen, "_call_fal", boom)
    with pytest.raises(RuntimeError):
        await real_gen.run("image", {"prompt": "x", "seed": 4}, job_id="j2")
    assert real_gen.ledger.job_cost("j2") == 0


async def test_mock_mode_never_counts_against_budget(gen):
    await gen.run("image", {"prompt": "mock", "seed": 1}, job_id="m1")
    assert gen.ledger.spent() == 0
    assert gen.ledger.job_cost("m1", "mock") > 0
