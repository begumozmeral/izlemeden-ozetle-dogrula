# İzlemeden Özetle & Doğrula Ajanı

Bir YouTube videosunun veya web makalesinin linkini alan, içeriği özetleyen ve içindeki
önemli iddiaları internetten doğrulayan basit bir yapay zekâ ajanı.

## Kurulum

```bash
cd ai-ozet-dogrula-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

1. [Google AI Studio](https://aistudio.google.com/apikey) üzerinden ücretsiz bir Gemini API anahtarı al.
2. `.env` dosyasına yaz:
   ```
   GEMINI_API_KEY=anahtarın
   ```
3. İsteğe bağlı: farklı bir model için `.env` içine `GEMINI_MODEL=...` ekle (varsayılan: `gemini-3.5-flash-lite`; alternatifler: `gemini-3.8-flash`, `gemini-helium`). Ücretsiz kotalar model başına ayrıdır; arayüzde yan menüden de model seçilebilir.

## Kullanım

**Web arayüzü:**
```bash
streamlit run app.py
```

**Komut satırı:**
```bash
python agent.py "https://www.youtube.com/watch?v=... Ana fikirleri çıkar, X iddiasını kontrol et"
```

## Mimari

```
Kullanıcı (link + istek)
      │
      ▼
┌──────────────┐   araç çağrısı    ┌─────────────────────────────┐
│  agent.py    │ ────────────────► │ tools/                      │
│  (döngü)     │                   │  youtube.py  → altyazı      │
│      ▲       │ ◄──────────────── │  webpage.py  → sayfa metni  │
│      │       │   araç sonucu     │  search.py   → web araması  │
│      ▼       │                   └─────────────────────────────┘
│  Gemini      │
└──────────────┘
      │
      ▼
Rapor: Özet + Ana fikirler + İddia tablosu (✅ / ❌ / ⚠️ + kaynaklar)
```

**Agent döngüsü (`agent.py`):**
1. Kullanıcının mesajı ve sistem talimatı (`prompts.py`) modele gönderilir.
2. Model bir araç çağırmak isterse (`function_call`), ilgili Python fonksiyonu çalıştırılır.
3. Sonuç modele geri gönderilir; model bir sonraki adıma kendisi karar verir.
4. Model araç çağırmadan cevap verdiğinde bu cevap son rapordur.
5. Güvenlik için en fazla 15 model çağrısı yapılır.

Döngü, SDK'nın otomatik modu kapatılarak elle yazılmıştır; böylece her araç çağrısı
kaydedilir ve arayüzde canlı gösterilir.

| Dosya | Görev |
|---|---|
| `app.py` | Streamlit arayüzü |
| `agent.py` | Agent döngüsü ve araç kaydı |
| `prompts.py` | Sistem talimatı: adımlar, karar kuralları, rapor biçimi |
| `tools/youtube.py` | `get_youtube_transcript`: `youtube-transcript-api` ile altyazı |
| `tools/webpage.py` | `read_webpage`: `trafilatura` ile ana metin çıkarma |
| `tools/search.py` | `web_search`: DuckDuckGo araması (`ddgs`, anahtar gerektirmez) |

## Sınırlılıklar

- Altyazısı olmayan videolar işlenemez; otomatik altyazılarda yazım hataları olabilir.
- YouTube otomatik istekleri zaman zaman engelleyebilir.
- Ödeme duvarlı veya JavaScript ile yüklenen sayfalar okunamayabilir.
- Gemini ücretsiz katmanında dakikalık/günlük istek sınırı vardır; ayrıca ücretsiz katmanda
  gönderilen veriler Google tarafından ürün geliştirmede kullanılabilir.
- Doğrulama kararları arama sonuçlarının kalitesine bağlıdır; kesin doğruluk garantisi vermez.

## Teknik doküman

Kodun ayrıntılı açıklaması (fonksiyonlar, tasarım kararları, test sonuçları, mimari şeması): [Teknik_Ozet.pdf](Teknik_Ozet.pdf)
