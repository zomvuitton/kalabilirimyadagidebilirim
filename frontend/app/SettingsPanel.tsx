"use client";

import { useEffect, useState } from "react";

export type AppSettings = {
  mode: "mock" | "real";
  quality: "draft" | "final";
  motion: "ai_video" | "ken_burns";
  phase: string;
  phases: Record<string, number>;
  has_key: boolean;
  key_hint: string | null;
};

const PHASE_NAMES: Record<string, string> = {
  benchmark: "Kıyaslama",
  dev: "Geliştirme",
  alpha: "İç test",
  reserve: "Rezerv",
};

type Props = {
  api: string;
  onChange: () => void;
};

export default function SettingsPanel({ api, onChange }: Props) {
  const [s, setS] = useState<AppSettings | null>(null);
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(true);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetch(`${api}/settings`)
      .then((r) => r.json())
      .then((data: AppSettings) => {
        setS(data);
        if (!data.has_key) setOpen(true);
      })
      .catch(() => {});
  }, [api]);

  async function save(patch: Record<string, unknown>, okText: string) {
    setSaving(true);
    setMsg(null);
    try {
      const res = await fetch(`${api}/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Kaydedilemedi");
      setS(body);
      setKey("");
      setMsg({ ok: true, text: okText });
      onChange();
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setSaving(false);
    }
  }

  if (!s) return null;

  return (
    <section className="card settings">
      <div className="settings-head" onClick={() => setOpen(!open)}>
        <h2>Ayarlar</h2>
        <span className="small">
          {s.mode === "real" ? "Gerçek mod" : "Mock mod"} · {s.quality === "final" ? "final kalite" : "taslak kalite"} ·{" "}
          {s.has_key ? `anahtar ${s.key_hint}` : "anahtar yok"} {open ? "▲" : "▼"}
        </span>
      </div>

      {open && (
        <div className="settings-body">
          <label className="field">
            <span>fal.ai API anahtarı</span>
            <div className="row" style={{ marginTop: 4 }}>
              <input
                type="password"
                autoComplete="off"
                placeholder={s.has_key ? `Kayıtlı: ${s.key_hint} (değiştirmek için yenisini girin)` : "fal.ai → Dashboard → Keys"}
                value={key}
                onChange={(e) => setKey(e.target.value)}
                style={{ flex: 1, minWidth: 240 }}
              />
              <button className="primary" disabled={saving || !key.trim()} onClick={() => save({ fal_key: key, remember }, "Anahtar kaydedildi. İlk gerçek üretimde doğrulanacak.")}>
                Kaydet
              </button>
              {s.has_key && (
                <button disabled={saving} onClick={() => save({ clear_key: true }, "Anahtar silindi, mock moda geçildi.")}>
                  Sil
                </button>
              )}
            </div>
            <label className="check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              Bu bilgisayarda hatırla (.env dosyasına yazılır)
            </label>
          </label>

          <div className="field">
            <span>Mod</span>
            <div className="seg">
              <button className={s.mode === "mock" ? "on" : ""} disabled={saving} onClick={() => save({ mode: "mock", remember }, "Mock mod: kredi harcanmaz.")}>
                Mock (ücretsiz)
              </button>
              <button
                className={s.mode === "real" ? "on real" : ""}
                disabled={saving || !s.has_key}
                title={s.has_key ? "" : "Önce API anahtarı girin"}
                onClick={() => save({ mode: "real", remember }, "Gerçek mod açık: üretimler fal kredisi harcar.")}
              >
                Gerçek (kredi harcar)
              </button>
            </div>
          </div>

          <div className="field">
            <span>Sahneler</span>
            <div className="seg">
              <button className={s.motion === "ai_video" ? "on" : ""} disabled={saving} onClick={() => save({ motion: "ai_video", remember }, "Her sahne 5 sn'lik AI video klip olacak.")}>
                AI video klip
              </button>
              <button className={s.motion === "ken_burns" ? "on" : ""} disabled={saving} onClick={() => save({ motion: "ken_burns", remember }, "Durağan görsel + kamera hareketi (çok ucuz).")}>
                Görsel + kamera hareketi
              </button>
            </div>
            <p className="small">Rehber önerisi: görünümü önce ucuz görsellerle bulun, AI klibi son denemede açın.</p>
          </div>

          <div className="row">
            <label className="field" style={{ flex: 1 }}>
              <span>Kalite</span>
              <select value={s.quality} disabled={saving} onChange={(e) => save({ quality: e.target.value, remember }, "Kalite güncellendi.")}>
                <option value="draft">Taslak: FLUX 3 Klein + H3 Max 480p</option>
                <option value="final">Final: H3 Image + H3 Max 768p</option>
              </select>
            </label>
            <label className="field" style={{ flex: 1 }}>
              <span>Bütçe kalemi</span>
              <select value={s.phase} disabled={saving} onChange={(e) => save({ phase: e.target.value, remember }, "Bütçe kalemi güncellendi.")}>
                {Object.entries(s.phases).map(([k, limit]) => (
                  <option key={k} value={k}>
                    {PHASE_NAMES[k] ?? k} ({limit} USD)
                  </option>
                ))}
              </select>
            </label>
          </div>

          {msg && <p className={msg.ok ? "okmsg" : "err"}>{msg.text}</p>}
          <p className="small">Anahtar yalnızca bu bilgisayardaki sunucuda tutulur ve arayüze geri gönderilmez.</p>
        </div>
      )}
    </section>
  );
}
