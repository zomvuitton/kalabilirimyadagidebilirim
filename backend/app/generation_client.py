"""Tüm fal.ai çağrılarının TEK giriş noktası.

Her çağrı: önbellek kontrolü → (real ise) bütçe rezervasyonu → fal → defter + önbellek.
Pipeline kodu fal_client'ı asla doğrudan çağırmaz; model değişimi, maliyet takibi ve
mock/real geçişi burada tek yerden yönetilir.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Callable

from . import mock
from .budget import Ledger, ResultCache, connect
from .config import ModelSpec, Settings
from .pipeline.util import fetch_to, first_url, suffix_from_url

log = logging.getLogger("lifesound.gen")


class GenerationClient:
    def __init__(self, settings: Settings, ledger: Ledger | None = None, cache: ResultCache | None = None):
        self.settings = settings
        conn = None if (ledger and cache) else connect(settings.db_path)
        self.ledger = ledger or Ledger(conn)
        self.cache = cache or ResultCache(conn)
        self._fal = None
        self._fal_id = None

    # --- model seçimi -------------------------------------------------------------
    def spec(self, kind: str) -> ModelSpec:
        key = f"{kind}_{self.settings.quality}" if kind in {"image", "video"} else kind
        return self.settings.models[key]

    def _spec_for(self, kind: str, endpoint: str | None) -> ModelSpec:
        if endpoint is None:
            return self.spec(kind)
        for spec in self.settings.models.values():
            if spec.endpoint == endpoint:
                return spec
        # Kayıtta olmayan model (ör. benchmark'ta denenen): türün tahminini kullan.
        return ModelSpec(endpoint, self.spec(kind).est_usd, self.spec(kind).usd_per_1k_chars)

    def _key(self, endpoint: str, args: dict, tag: str | None = None) -> str:
        payload = json.dumps({"mode": self.settings.mode, "endpoint": endpoint, "args": args, "tag": tag},
                             sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()

    # --- çağrı --------------------------------------------------------------------
    async def run(self, kind: str, args: dict, *, job_id: str | None = None,
                  endpoint: str | None = None, use_cache: bool = True, cache_tag: str | None = None) -> dict:
        """cache_tag: modele gönderilmeyen ama önbellek kimliğine giren değer (ör. seed almayan modelde seed)."""
        spec = self._spec_for(kind, endpoint)
        est = spec.estimate(args)
        key = self._key(spec.endpoint, args, cache_tag)
        common = dict(phase=self.settings.phase, kind=kind, endpoint=spec.endpoint, job_id=job_id)

        if use_cache and (hit := self.cache.get(key)) is not None:
            self.ledger.record(mode=self.settings.mode, est_usd=est, cached=True, **common)
            return hit

        if self.settings.mode == "mock":
            result = await mock.run(kind, args, self.settings.media_dir)
            self.ledger.record(mode="mock", est_usd=est, **common)
        else:
            row_id = self.ledger.reserve(est_usd=est, **common)  # limit aşılırsa BudgetExceeded
            try:
                result = await self._call_fal(spec.endpoint, args)
            except Exception:
                self.ledger.cancel(row_id)
                raise
            log.info("fal %s ~%.4f USD (job=%s)", spec.endpoint, est, job_id)

        self.cache.put(key, spec.endpoint, result)
        return result

    async def generate_file(self, kind: str, args: dict, dest_stem: Path, *, default_suffix: str,
                            job_id: str | None = None, endpoint: str | None = None,
                            pick: Callable[[dict], str] = first_url, cache_tag: str | None = None) -> Path:
        """Üretir ve dosyayı indirir. Önbellekteki URL'nin süresi dolmuşsa bir kez yeniden üretir."""
        for attempt in range(2):
            result = await self.run(kind, args, job_id=job_id, endpoint=endpoint, use_cache=attempt == 0,
                                    cache_tag=cache_tag)
            url = pick(result)
            dest = dest_stem.with_suffix(suffix_from_url(url, default_suffix))
            try:
                return await fetch_to(url, dest)
            except Exception:
                if attempt == 1:
                    raise
                log.warning("Önbellekteki dosya alınamadı, yeniden üretiliyor: %s", url)
        raise RuntimeError("unreachable")

    async def upload(self, path: Path) -> str:
        """Aynı içerik bir kez yüklenir; sabit URL sayesinde sonraki adımların önbelleği tutar."""
        if self.settings.mode == "mock":
            return Path(path).resolve().as_uri()
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        key = f"upload:{digest}"
        if (hit := self.cache.get(key)) is not None:
            return hit["url"]
        url = await self._fal_client().upload_file(Path(path))
        self.cache.put(key, "upload", {"url": url})
        return url

    def _fal_client(self):
        """Anahtar arayüzden değişebilir; istemci anahtar ve event loop başına bir kez kurulur."""
        import fal_client

        if not self.settings.fal_key:
            raise RuntimeError("fal API anahtarı girilmemiş")
        ident = (self.settings.fal_key, id(asyncio.get_running_loop()))
        if self._fal is None or self._fal_id != ident:
            self._fal = fal_client.AsyncClient(key=self.settings.fal_key)
            self._fal_id = ident
        return self._fal

    async def _call_fal(self, endpoint: str, args: dict) -> dict:
        return await self._fal_client().subscribe(endpoint, arguments=args)

