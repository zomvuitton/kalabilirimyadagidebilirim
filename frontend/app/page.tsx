"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import MemoryCanvas, { type VisualTheme } from "./MemoryCanvas";
import SettingsPanel from "./SettingsPanel";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const CAMERAS: Record<string, string> = { zoom_in: "Yakınlaş", zoom_out: "Uzaklaş", pan_left: "Sola kay", pan_right: "Sağa kay" };
const STYLE_NAMES: Record<string, string> = { sinematik: "Sinematik", illustrasyon: "İllüstrasyon", anime: "Anime", belgesel: "Belgesel" };
const MOODS: Record<string, string> = { nostaljik: "Nostaljik", huzurlu: "Huzurlu", heyecanli: "Heyecanlı", melankolik: "Melankolik", neseli: "Neşeli" };
const SOUNDS: Record<string, string> = { yok: "Yok", dalga: "Dalga Sesi", yagmur: "Yağmur Sesi", kafe: "Kafe Uğultusu", orman: "Orman Rüzgarı", gece: "Gece Sessizliği" };
const SCENT_CHIPS = ["Deniz Tuzu", "Yağmur Sonrası Toprak", "Taze Kahve", "Çam Ormanı", "Anne Yemeği", "Odun Ateşi"];
const STEPS: [string, string][] = [
  ["images", "Sahne görselleri"],
  ["clips", "Video klipler"],
  ["music", "Müzik"],
  ["composing", "Kurgu"],
  ["done", "Hazır"],
];
const STATUS: Record<string, string> = {
  planning: "Planlanıyor",
  awaiting_approval: "Onay bekliyor",
  rendering: "Üretiliyor",
  done: "Video hazır",
  failed: "Hata",
};
const DEFAULT_THEME: VisualTheme = { palette: ["#1f1c2c", "#928dab", "#f6d365"], particleType: "stars", tempo: "slow" };

type Scene = { index: number; narration: string; image_prompt: string; motion_prompt: string; camera: string; seed: number | null };
type Storyboard = { title: string; character: string; mood: string; scenes: Scene[] };
type Meta = { title: string | null; location: string | null; date: string | null; mood: string; intensity: number; sound: string; scents: string[] };
type Job = {
  id: string;
  created: string;
  status: "planning" | "awaiting_approval" | "rendering" | "done" | "failed";
  step: string;
  detail: string;
  style: string;
  transcript: string | null;
  storyboard: Storyboard | null;
  error: string | null;
  scene_images: (string | null)[];
  video_url: string | null;
  cost_usd: number;
  mock_cost_usd: number | null;
  estimate_usd: number | null;
  mode: string;
  meta: Meta;
  visual_theme: VisualTheme;
  has_photo: boolean;
};
type Budget = {
  mode: string;
  phase: string;
  total_remaining_usd: number;
  phases: Record<string, { spent_usd: number; limit_usd: number; remaining_usd: number }>;
  typical_video_usd: number;
  videos_left_estimate: number | null;
};

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, init);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `İstek başarısız (${res.status})`);
  }
  return res.json();
}

const media = (path: string | null | undefined) => (path ? `${API}${path}` : null);

export default function Home() {
  // Anı kartı
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("");
  const [date, setDate] = useState("");
  const [text, setText] = useState("");
  const [mood, setMood] = useState("nostaljik");
  const [intensity, setIntensity] = useState(4);
  const [sound, setSound] = useState("yok");
  const [scents, setScents] = useState<Set<string>>(new Set());
  const [customScent, setCustomScent] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [style, setStyle] = useState("sinematik");
  const [styles, setStyles] = useState<string[]>(Object.keys(STYLE_NAMES));

  // Ses kaydı
  const [audio, setAudio] = useState<Blob | null>(null);
  const [recording, setRecording] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const audioUrl = useMemo(() => (audio ? URL.createObjectURL(audio) : null), [audio]);
  useEffect(() => () => { if (audioUrl) URL.revokeObjectURL(audioUrl); }, [audioUrl]);

  const [job, setJob] = useState<Job | null>(null);
  const [draft, setDraft] = useState<Storyboard | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [budget, setBudget] = useState<Budget | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const stageRef = useRef<HTMLElement | null>(null);

  const refreshSide = useCallback(() => {
    api<Budget>("/budget").then(setBudget).catch(() => {});
    api<Job[]>("/jobs").then(setJobs).catch(() => {});
  }, []);

  useEffect(() => {
    api<string[]>("/styles").then(setStyles).catch((e) => setError(`API'ye ulaşılamadı: ${e.message}`));
    refreshSide();
  }, [refreshSide]);

  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed" || job.status === "awaiting_approval") return;
    const t = setInterval(async () => {
      try {
        const next = await api<Job>(`/jobs/${job.id}`);
        setJob(next);
        if (next.status === "awaiting_approval") setDraft(next.storyboard);
        if (next.status !== "planning" && next.status !== "rendering") refreshSide();
      } catch (e) {
        setError((e as Error).message);
      }
    }, 1200);
    return () => clearInterval(t);
  }, [job, refreshSide]);

  function toggleScent(s: string) {
    const next = new Set(scents);
    if (next.has(s)) next.delete(s);
    else next.add(s);
    setScents(next);
  }

  async function toggleRecording() {
    if (recording) {
      recorder.current?.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        setAudio(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
        setRecording(false);
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
      setTimeout(() => rec.state === "recording" && rec.stop(), 3 * 60 * 1000);
    } catch {
      setError("Mikrofona erişilemedi");
    }
  }

  function resetForm() {
    setTitle(""); setLocation(""); setDate(""); setText(""); setMood("nostaljik"); setIntensity(4);
    setSound("yok"); setScents(new Set()); setCustomScent(""); setPhoto(null); setAudio(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const allScents = [...scents, ...customScent.split(",").map((s) => s.trim()).filter(Boolean)];
      const form = new FormData();
      form.append("style", style);
      form.append("title", title);
      form.append("location", location);
      form.append("date", date);
      form.append("mood", mood);
      form.append("intensity", String(intensity));
      form.append("sound", sound);
      form.append("scents", Array.from(new Set(allScents)).join(","));
      if (photo) form.append("photo", photo, photo.name);
      if (audio) form.append("audio", audio, audio.type.includes("mp4") ? "kayit.m4a" : "kayit.webm");
      else form.append("text", text);
      const created = await api<Job>("/memories", { method: "POST", body: form });
      setJob(created);
      setDraft(null);
      resetForm();
      refreshSide();
      setTimeout(() => stageRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function approve() {
    if (!job || !draft) return;
    setBusy(true);
    setError(null);
    try {
      await api<Job>(`/jobs/${job.id}/storyboard`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draft),
      });
      setJob(await api<Job>(`/jobs/${job.id}/approve`, { method: "POST" }));
      setTimeout(() => stageRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function regenerate(index: number) {
    if (!job) return;
    setError(null);
    try {
      setJob(await api<Job>(`/jobs/${job.id}/scenes/${index}/regenerate`, { method: "POST" }));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function openJob(id: string) {
    const j = await api<Job>(`/jobs/${id}`);
    setJob(j);
    setDraft(j.status === "awaiting_approval" ? j.storyboard : null);
    setTimeout(() => stageRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
  }

  function closeJob() {
    setJob(null);
    setDraft(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function updateScene(i: number, patch: Partial<Scene>) {
    if (!draft) return;
    setDraft({ ...draft, scenes: draft.scenes.map((s, k) => (k === i ? { ...s, ...patch } : s)) });
  }

  function removeScene(i: number) {
    if (!draft || draft.scenes.length <= 3) return;
    setDraft({ ...draft, scenes: draft.scenes.filter((_, k) => k !== i) });
  }

  const stepIndex = job ? STEPS.findIndex(([k]) => k === job.step) : -1;
  const firstImage = job?.scene_images.find(Boolean) ?? null;
  const phase = budget?.phases[budget.phase];

  return (
    <div className="app-container">
      <header className="app-header">
        <div className="brand">
          <span className="brand-dot" />
          <h1>Sensory Memories</h1>
        </div>
        <p className="subtitle">Anılarını yaşadığın gibi hatırla: görerek, duyarak, kokusunu alarak. Sonra videosunu izle.</p>
        {budget && (
          <div className="budget-strip">
            <span className={`meta-pill ${budget.mode === "real" ? "pill-real" : "pill-mock"}`}>
              {budget.mode === "mock" ? "Mock mod · kredi harcanmaz" : "Gerçek mod"}
            </span>
            {phase && (
              <span className="meta-pill">
                {budget.phase}: {phase.spent_usd.toFixed(2)} / {phase.limit_usd.toFixed(0)} USD
              </span>
            )}
            <span className="meta-pill">Toplam kalan {budget.total_remaining_usd.toFixed(2)} USD</span>
            {budget.videos_left_estimate != null && (
              <span className="meta-pill">≈ {budget.videos_left_estimate} video daha · ~{budget.typical_video_usd.toFixed(2)} USD/video</span>
            )}
          </div>
        )}
      </header>

      <SettingsPanel api={API} onChange={refreshSide} />

      {error && <div className="card glass error-card">{error}</div>}

      {!job && (
        <section className="card glass">
          <div className="section-header">
            <h2>1. Anını Anlat</h2>
            <span className="badge">Çok Duyulu Kart</span>
          </div>

          <form onSubmit={submit}>
            <div className="form-row">
              <div className="form-group">
                <label htmlFor="title">Anı Başlığı</label>
                <input id="title" type="text" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="Örn: Bozcaada'da Gün Batımı (boşsa biz öneririz)" />
              </div>
              <div className="form-group">
                <label htmlFor="location">Mekân / Şehir</label>
                <input id="location" type="text" value={location} maxLength={120} onChange={(e) => setLocation(e.target.value)} placeholder="Örn: Çanakkale" />
              </div>
              <div className="form-group">
                <label htmlFor="date">Tarih</label>
                <input id="date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </div>
            </div>

            <div className="form-group">
              <label htmlFor="story">Anını Anlat *</label>
              <textarea
                id="story"
                rows={4}
                value={text}
                maxLength={4000}
                onChange={(e) => setText(e.target.value)}
                disabled={!!audio || recording}
                placeholder="O an neredeydin, neler hissettin, etrafta neler oluyordu?"
              />
              <div className="inline-row">
                <button type="button" className="btn-glass" onClick={toggleRecording} disabled={busy}>
                  {recording ? "■ Kaydı durdur" : audio ? "🎙 Yeniden kaydet" : "🎙 Sesli anlat"}
                </button>
                {recording && <span className="rec">● Kaydediliyor (en fazla 3 dk)</span>}
                {audio && !recording && (
                  <>
                    <audio controls src={audioUrl ?? undefined} />
                    <button type="button" className="btn-glass" onClick={() => setAudio(null)}>Kaydı sil</button>
                  </>
                )}
              </div>
            </div>

            <div className="form-row">
              <div className="form-group">
                <label htmlFor="mood">Duygu</label>
                <select id="mood" value={mood} onChange={(e) => setMood(e.target.value)}>
                  {Object.entries(MOODS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label htmlFor="intensity">Duygu Yoğunluğu: {intensity}/5</label>
                <input id="intensity" type="range" min={1} max={5} value={intensity} onChange={(e) => setIntensity(Number(e.target.value))} />
              </div>
              <div className="form-group">
                <label htmlFor="sound">Ortam Sesi Katmanı</label>
                <select id="sound" value={sound} onChange={(e) => setSound(e.target.value)}>
                  {Object.entries(SOUNDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </div>
            </div>

            <div className="form-group">
              <label>Koku Hafızası Etiketleri (seç ya da yaz)</label>
              <div className="scent-chips">
                {SCENT_CHIPS.map((s) => (
                  <button type="button" key={s} className={`chip ${scents.has(s) ? "active" : ""}`} onClick={() => toggleScent(s)}>{s}</button>
                ))}
              </div>
              <input type="text" value={customScent} onChange={(e) => setCustomScent(e.target.value)} placeholder="Başka bir koku (virgülle ayırabilirsin)..." />
            </div>

            <div className="form-row">
              <div className="form-group">
                <label htmlFor="photo">Fotoğraf Ekle (isteğe bağlı · ilk sahne olur)</label>
                <input id="photo" type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
              </div>
              <div className="form-group">
                <label htmlFor="style">Görsel Stil</label>
                <select id="style" value={style} onChange={(e) => setStyle(e.target.value)}>
                  {styles.map((s) => <option key={s} value={s}>{STYLE_NAMES[s] ?? s}</option>)}
                </select>
              </div>
            </div>

            <div className="form-actions">
              <button type="submit" className="btn-primary" disabled={busy || recording || (!audio && !text.trim())}>
                Anıyı Sahnelere Böl ✨
              </button>
            </div>
          </form>
        </section>
      )}

      {job && (
        <section ref={stageRef} className="visualizer-wrapper">
          <div className="visualizer-stage">
            <MemoryCanvas theme={job.visual_theme ?? DEFAULT_THEME} intensity={job.meta?.intensity ?? 3} backgroundUrl={media(firstImage)} />
            <div className="stage-overlay">
              <div className="stage-top">
                <div className="stage-meta">
                  {job.meta?.location && <span className="meta-pill">📍 {job.meta.location}</span>}
                  {job.meta?.date && <span className="meta-pill">📅 {job.meta.date}</span>}
                  <span className="meta-pill mood-pill">{MOODS[job.meta?.mood] ?? job.meta?.mood} ({job.meta?.intensity}/5)</span>
                  <span className="meta-pill">{STATUS[job.status]}</span>
                </div>
                <div className="stage-controls">
                  {job.video_url && <a className="btn-glass" href={media(job.video_url) ?? undefined} download>⬇ İndir</a>}
                  <button className="btn-glass" onClick={closeJob}>+ Yeni Anı</button>
                </div>
              </div>

              <div className="stage-center">
                {job.status === "done" && job.video_url ? (
                  <div className="stage-video-row">
                    <video
                      key={`${job.id}-${job.storyboard?.scenes.map((s) => s.seed).join("-")}`}
                      className="stage-video"
                      controls
                      autoPlay
                      playsInline
                      src={media(job.video_url) ?? undefined}
                    />
                    <div className="stage-text">
                      <h2>{job.storyboard?.title}</h2>
                      <p>{job.transcript}</p>
                      <p className="cost">
                        Bu video {job.cost_usd.toFixed(3)} USD
                        {job.mock_cost_usd != null && ` · gerçek modda ~${job.mock_cost_usd.toFixed(2)} USD`}
                      </p>
                    </div>
                  </div>
                ) : (
                  <div className="stage-text">
                    <h2>{job.storyboard?.title ?? job.meta?.title ?? "Anın hazırlanıyor"}</h2>
                    {job.status === "planning" && <p>{job.detail}…</p>}
                    {job.status === "awaiting_approval" && <p>Sahneler hazır. Aşağıdan kontrol edip onayla.</p>}
                    {job.status === "failed" && <p className="err">Hata: {job.error}</p>}
                    {job.status === "rendering" && (
                      <ul className="steps">
                        {STEPS.map(([k, label], i) => (
                          <li key={k} className={i < stepIndex ? "done" : i === stepIndex ? "cur" : ""}>
                            {i < stepIndex ? "✓" : i === stepIndex ? "●" : "○"} {label}
                            {i === stepIndex ? ` · ${job.detail}` : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>

              <div className="stage-bottom">
                <div className="scent-tags">
                  {(job.meta?.scents?.length ? job.meta.scents : ["Doğal Atmosfer"]).map((s) => (
                    <span key={s} className="scent-badge">🌿 {s}</span>
                  ))}
                  {job.meta?.sound && job.meta.sound !== "yok" && <span className="scent-badge">🔊 {SOUNDS[job.meta.sound]}</span>}
                </div>
                <div className={`audio-wave ${job.status === "rendering" || job.status === "planning" ? "" : "paused"}`}>
                  <span /><span /><span /><span /><span />
                </div>
              </div>
            </div>
          </div>

          {job.scene_images.some(Boolean) && (
            <div className="thumbs">
              {job.scene_images.map((src, i) => (
                <figure key={i}>
                  {src ? <img src={`${media(src)}?v=${job.storyboard?.scenes[i]?.seed}`} alt={`Sahne ${i + 1}`} /> : <div className="ph" />}
                  <figcaption>
                    Sahne {i + 1}
                    {i === 0 && job.has_photo ? " · fotoğrafın" : ""}
                    {job.status === "done" && !(i === 0 && job.has_photo) && (
                      <> · <button className="link" onClick={() => regenerate(i)}>yenile</button></>
                    )}
                  </figcaption>
                </figure>
              ))}
            </div>
          )}
        </section>
      )}

      {job?.status === "awaiting_approval" && draft && (
        <section className="card glass">
          <div className="section-header">
            <h2>2. Sahneleri Onayla</h2>
            <span className="badge">{draft.scenes.length} sahne</span>
          </div>
          <p className="muted">
            Anlatımı düzeltebilir, kamera hareketini değiştirebilir ya da sahne silebilirsin. Görsel ve video üretimi yalnızca
            onayladıktan sonra başlar.
          </p>
          <div className="form-group">
            <label>Başlık</label>
            <input type="text" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
          </div>
          {draft.scenes.map((s, i) => (
            <div className="scene-row" key={i}>
              <span className="scene-num">{i + 1}</span>
              <textarea rows={2} value={s.narration} maxLength={300} onChange={(e) => updateScene(i, { narration: e.target.value })} />
              <select value={s.camera} onChange={(e) => updateScene(i, { camera: e.target.value })}>
                {Object.entries(CAMERAS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <button className="btn-glass" onClick={() => removeScene(i)} disabled={draft.scenes.length <= 3}>Sil</button>
            </div>
          ))}
          <div className="form-actions spread">
            {job.estimate_usd != null && (
              <span className="muted">
                Tahmini maliyet <b>{job.estimate_usd.toFixed(2)} USD</b>
                {job.mode === "mock" ? " (mock modda harcanmaz)" : ""}
              </span>
            )}
            <button className="btn-primary" onClick={approve} disabled={busy}>Onayla ve Canlandır ✨</button>
          </div>
        </section>
      )}

      <section className="archive-section">
        <div className="section-header">
          <h2>Anı Arşivi</h2>
          <span className="badge">{jobs.length} Anı</span>
        </div>
        <div className="memory-grid">
          {jobs.map((j) => {
            const thumb = j.scene_images.find(Boolean);
            const [c0, c1, c2] = (j.visual_theme ?? DEFAULT_THEME).palette;
            return (
              <button key={j.id} className={`memory-card ${job?.id === j.id ? "selected" : ""}`} onClick={() => openJob(j.id)}>
                <div
                  className="memory-thumb"
                  style={thumb ? { backgroundImage: `url(${media(thumb)})` } : { background: `linear-gradient(135deg, ${c0}, ${c1}, ${c2})` }}
                >
                  <span className="meta-pill">{STATUS[j.status]}</span>
                </div>
                <h3>{j.storyboard?.title ?? j.meta?.title ?? "Başlıksız anı"}</h3>
                <p>{j.transcript ?? ""}</p>
                <div className="memory-card-footer">
                  <span>📍 {j.meta?.location ?? "Bilinmeyen Mekân"}</span>
                  <span>{MOODS[j.meta?.mood] ?? ""}</span>
                </div>
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
}
