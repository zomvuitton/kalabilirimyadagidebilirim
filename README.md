# Anıdan Videoya

Metin ya da ses kaydıyla anlatılan bir anıyı 9:16, seslendirmeli, müzikli kısa bir videoya çevirir.
Üretim modelleri fal.ai üzerinden çalışır. Yol haritası: https://claude.ai/artifact/Q7fNxJPjzWwb6yQNrGjh4x

## Sensory Memories ile birleşme

Arayüz tasarımı ve "çok duyulu anı kartı" `sensory-memories-mv-main/` reposundan alındı (o klasör referans olarak duruyor, çalıştırılmıyor):

- Kart alanları (başlık, mekân, tarih, duygu + yoğunluk, ortam sesi, koku etiketleri, fotoğraf) `backend/app/memory.py` içinde.
- Bu alanlar sahne planlayıcıya bağlam olarak gider; seçilen duygu müziğin havasını belirler, başlık verilirse video başlığı olur.
- Ortam sesi katmanı videoya FFmpeg ile yerelde eklenir (0 USD).
- Fotoğraf yüklenirse ilk sahne olur ve AI klibe çevrilir (EXIF/konum bilgisi silinir).
- Parçacıklı sahne (`frontend/app/MemoryCanvas.tsx`) video üretilirken bekleme ekranı, sonra videonun arka planıdır.

## Bütçe kuralı: varsayılan mod MOCK

Toplam kredi **100 USD**. Kod bunu şöyle korur:

- `FAL_MODE=mock` (varsayılan): fal çağrılmaz. Yer tutucu görseller, macOS `say` ile Türkçe ses üretilir. Arayüz, kurgu ve pipeline geliştirmesi bu modda yapılır, 0 USD harcanır.
- `FAL_MODE=real`: her çağrı önce bütçe defterine yazılır (`lifesound.db`). Faz limiti ya da 100 USD aşılacaksa çağrı **yapılmaz** (`BudgetExceeded`).
- Aynı model + parametre + seed tekrar üretilmez, önbellekten döner.
- Pahalı adımlar (görsel, ses, müzik) yalnızca kullanıcı storyboard'u onayladıktan sonra çalışır.

| Bütçe kalemi (`BUDGET_PHASE`) | Limit |
|---|---|
| `benchmark` | 15 USD |
| `dev` | 30 USD |
| `alpha` | 40 USD |
| `reserve` | 15 USD |

Fiyatlar `backend/app/config.py` içinde **tahmindir**. Faz 0'da fal fiyat sayfalarından doğrulayın ve defteri haftalık olarak fal panelindeki bakiyeyle karşılaştırın.
`FAL_KEY` yalnızca `.env` dosyasında durur. Repoya girmez; tek kişide (backend sahibi) tutulur.

## Hızlı başlangıç

```bash
./start.sh        # API (8000) + arayüz (3000) açılır, tarayıcı kendiliğinden açılır
```

fal API anahtarı arayüzdeki **Ayarlar** panelinden girilir. Aynı panelden mock/gerçek mod, kalite
ve bütçe kalemi değiştirilir. "Bu bilgisayarda hatırla" seçiliyse anahtar `.env` dosyasına yazılır (izin 600, gitignore'da).
Anahtar arayüze geri gönderilmez, yalnızca ilk ve son 4 karakteri gösterilir.
Ayar uç noktası yerel kullanım içindir: sunucuyu internete açmadan önce kimlik doğrulama eklenmeli.

## Kurulum

```bash
brew install ffmpeg uv
cp .env.example .env            # FAL_MODE=mock ile başlar
uv sync                         # Python 3.12 + bağımlılıklar
cd frontend && npm install
```

## Çalıştırma

```bash
# Arayüzsüz, uçtan uca (mock, 0 USD)
uv run python scripts/run_pipeline.py eval/memories/01.txt

# API + arayüz
uv run uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev      # http://localhost:3000

# Testler
uv run pytest
```

Gerçek üretim için `.env` içinde `FAL_KEY` girin ve tek seferlik `--real` kullanın:

```bash
uv run python scripts/run_pipeline.py eval/memories/01.txt --real            # taslak kalite (~0,05–0,10 USD)
uv run python scripts/run_pipeline.py eval/memories/01.txt --real --final    # final kalite
```

## Faz 0: model kıyaslaması

```bash
uv run python scripts/benchmark.py --limit 5                    # önce mock ile deneyin
uv run python scripts/benchmark.py --limit 5 --real \
  --image-models blackforestlabs/flux-3/klein/text-to-image,minimax/h3-image/text-to-image \
  --tts-models fal-ai/elevenlabs/tts/multilingual-v2
```

Çıktı `benchmark_out/<zaman>/index.html` (yan yana galeri) ve `summary.csv` (model başına maliyet ve süre).
Ses kayıtları (`eval/memories/NN.m4a` + aynı adlı `.txt`) varsa STT kelime hata oranı da hesaplanır.

## Mimari

```
backend/app/
  config.py              ayarlar, model kayıt defteri, tahmini fiyatlar, bütçe limitleri
  budget.py              harcama defteri + sonuç önbelleği (SQLite)
  generation_client.py   TEK fal giriş noktası: mock/real, önbellek, bütçe
  mock.py                kredisiz sahte üreticiler
  schemas.py             Storyboard sözleşmesi + stiller
  pipeline/
    stt.py               ses → metin
    storyboard.py        anlatı → storyboard JSON (fal LLM)
    images.py            sahne görselleri (paralel)
    audio.py             seslendirme + müzik
    compose.py           FFmpeg: Ken Burns + altyazı + ses → MP4
    run.py               plan() ve render() aşamaları
  jobs.py                iş durumu + asyncio yürütücü
  main.py                FastAPI uç noktaları
frontend/                Next.js: anlat/kaydet → onay → ilerleme → oynatıcı
scripts/                 run_pipeline.py, benchmark.py
eval/memories/           test anıları (hedef 20)
```

Model değiştirmek için kod değil ortam değişkeni yeterli: `MODEL_IMAGE_FINAL=fal-ai/...` ve `MODEL_IMAGE_FINAL_USD=0.03`.

## Kim neyle başlar

| Rol | İlk iş |
|---|---|
| Ürün lideri | `eval/memories/` içine 20 anı (5'i sesli), puanlama formu, haftalık bütçe raporu (`GET /budget`) |
| AI / prompt | `pipeline/storyboard.py` prompt'u, `scripts/benchmark.py` ile Faz 0 |
| Backend | `generation_client.py`, `jobs.py`, gerçek fal çağrılarının ilk doğrulaması |
| Medya | `pipeline/compose.py`: geçişler, altyazı stili, ses mikseri |
| Frontend | `frontend/app/page.tsx`: mock API ile tüm akış |
