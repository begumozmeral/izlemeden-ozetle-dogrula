"""Streamlit arayüzü.  Çalıştırmak için:  streamlit run app.py"""

import os
import random

import streamlit as st

from agent import MODEL, Step, requests_today, run_agent
from url_guard import is_youtube, validate_source

st.set_page_config(page_title="İzlemeden Özetle & Doğrula", page_icon="🔍", layout="wide")

# --- Görünüm (CSS) -----------------------------------------------------------
st.markdown(
    """
<style>
.hero {
    background: linear-gradient(120deg, #7C3AED 0%, #DB2777 55%, #F59E0B 100%);
    border-radius: 22px; padding: 30px 34px; color: white; margin-bottom: 22px;
    box-shadow: 0 10px 30px rgba(124, 58, 237, .25);
}
.hero h1 { color: white; margin: 0 0 6px 0; font-size: 2.3rem; }
.hero p  { margin: 0 0 16px 0; font-size: 1.08rem; opacity: .95; }
.chip {
    display: inline-block; background: rgba(255,255,255,.2); border: 1px solid rgba(255,255,255,.35);
    border-radius: 999px; padding: 5px 14px; margin: 0 8px 6px 0; font-size: .92rem;
}
div.stButton > button[kind="primary"] {
    background: linear-gradient(90deg, #7C3AED, #DB2777); border: none; font-weight: 700;
    border-radius: 12px; padding: .6rem 1.4rem; transition: transform .15s ease;
}
div.stButton > button[kind="primary"]:hover { transform: translateY(-2px) scale(1.02); }
.stat {
    border-radius: 16px; padding: 16px; text-align: center; color: #1F1335;
    box-shadow: 0 4px 14px rgba(0,0,0,.06);
}
.stat .n { font-size: 2rem; font-weight: 800; line-height: 1.1; }
.stat .l { font-size: .9rem; opacity: .8; }
.ok   { background: #DCFCE7; } .bad  { background: #FEE2E2; }
.meh  { background: #FEF3C7; } .info { background: #EDE9FE; }
section[data-testid="stSidebar"] { background: linear-gradient(180deg, #F1E8FF 0%, #FCE7F3 100%); }
</style>
""",
    unsafe_allow_html=True,
)

st.markdown(
    """
<div class="hero">
  <h1>🔍 İzlemeden Özetle & Doğrula</h1>
  <p>45 dakikalık videoyu izlemeye vaktin yok mu? Linki yapıştır, ajan senin yerine izlesin,
  özetlesin ve iddiaları internetten kontrol etsin. 🕵️‍♀️</p>
  <span class="chip">🎬 YouTube videoları</span>
  <span class="chip">📰 Haber & makaleler</span>
  <span class="chip">🔎 Kaynaklı doğrulama</span>
</div>
""",
    unsafe_allow_html=True,
)

if not os.getenv("GEMINI_API_KEY"):
    st.error("GEMINI_API_KEY bulunamadı. Proje klasöründeki .env dosyasına anahtarını ekle.")
    st.stop()

# --- Yan menü ----------------------------------------------------------------
MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium"]
MODEL_LABELS = {
    "gemini-3.5-flash-lite": "⚡ 3.5 Flash-Lite · hızlı & tasarruflu",
    "gemini-3.8-flash": "🧠 3.8 Flash · daha iyi doğrulama",
    "gemini-helium": "💎 Helium · en güçlü (günde 20 istek)",
}
st.sidebar.markdown("## ⚙️ Ayarlar")
default = MODELS.index(MODEL) if MODEL in MODELS else 0
model = st.sidebar.selectbox("Model", MODELS, index=default, format_func=MODEL_LABELS.get)
usage_box = st.sidebar.empty()


def show_usage() -> None:
    usage_box.metric(
        "📊 Bugünkü istek (bu model)",
        requests_today(model),
        help="Uygulamanın kendi sayımı; Pasifik saatiyle gece yarısı (TR ~11:00) sıfırlanır. "
        "Kesin kalan kota için: aistudio.google.com/rate-limit",
    )


show_usage()
st.sidebar.markdown(
    """
### 🧰 Ajanın araçları
- 🎬 **get_youtube_transcript** — altyazıyı çeker
- 📰 **read_webpage** — sayfayı okur
- 🔎 **web_search** — iddiaları arar

### 🏷️ Kararlar
✅ Doğrulandı · ❌ Çürütüldü · ⚠️ Belirsiz

[Kalan kotayı AI Studio'da gör ↗](https://aistudio.google.com/rate-limit)
"""
)

# --- Girdi -------------------------------------------------------------------
with st.container(border=True):
    st.markdown("#### 🔗 Neyi özetleyelim?")
    url = st.text_input(
        "Link", placeholder="https://www.youtube.com/watch?v=...", label_visibility="collapsed"
    )
    request = st.text_area(
        "💬 İsteğin (isteğe bağlı)",
        placeholder="Ör: Ana fikirleri çıkar, 'X' iddiasını özellikle kontrol et.",
        height=80,
    )
    col_a, col_b = st.columns([3, 1])
    with col_a:
        summary_only = st.toggle(
            "📝 Sadece özetle (doğrulama yapma)",
            help="Açıkken ajana arama aracı verilmez; daha hızlıdır ve çok daha az API isteği harcar.",
        )
    with col_b:
        go = st.button("🚀 Özetle & Doğrula", type="primary", disabled=not url, width="stretch")

TOOL_LOOK = {
    "get_youtube_transcript": ("🎬", "Video izleniyor"),
    "read_webpage": ("📰", "Sayfa okunuyor"),
    "web_search": ("🔎", "İnternette aranıyor"),
}
WAIT_LINES = [
    "🍿 Patlamış mısırı hazırla, ajan senin yerine izliyor...",
    "🕵️‍♀️ Ajan ipuçlarının peşinde...",
    "📚 Kaynaklar karıştırılıyor...",
    "🧐 İddialar mercek altında...",
]


def verdict_counts(report: str) -> tuple[int, int, int]:
    rows = [line for line in report.splitlines() if line.lstrip().startswith("|")]
    return (
        sum("✅" in r for r in rows),
        sum("❌" in r for r in rows),
        sum("⚠️" in r for r in rows),
    )


def stat_card(css: str, number, label: str) -> str:
    return f'<div class="stat {css}"><div class="n">{number}</div><div class="l">{label}</div></div>'


# --- Çalıştırma --------------------------------------------------------------
if go:
    # Girdi doğrulama: ajan başlamadan, API isteği harcamadan
    with st.spinner("🔐 Link kontrol ediliyor..."):
        problem = validate_source(url)
    if problem:
        st.error(f"🚫 {problem}")
        st.stop()
    url = url.strip()
    default_request = (
        "Bu içeriğin ana fikirlerini çıkar."
        if summary_only
        else "Bu içeriğin ana fikirlerini çıkar ve önemli iddiaları doğrula."
    )
    message = f"Link: {url}\n\n{request.strip() or default_request}"

    with st.status(random.choice(WAIT_LINES), expanded=True) as status:

        def show_step(step: Step) -> None:
            emoji, label = TOOL_LOOK.get(step.tool, ("🛠️", step.tool))
            mark = "✅" if step.ok else "⚠️"
            st.markdown(f"{emoji} **{label}** {mark} <small>— {step.summary}</small>", unsafe_allow_html=True)

        try:
            result = run_agent(message, on_step=show_step, model=model, summary_only=summary_only)
        except Exception as e:
            show_usage()
            status.update(label="😵 Bir şeyler ters gitti", state="error")
            st.error(f"{type(e).__name__}: {e}")
            st.stop()

        show_usage()
        status.update(
            label=f"🎉 Tamamlandı! ({len(result.steps)} araç çağrısı, {result.api_requests} API isteği)",
            state="complete",
            expanded=False,
        )

    st.balloons()

    ok, bad, meh = verdict_counts(result.report)
    cols = st.columns(4)
    cards = [
        ("ok", ok, "✅ Doğrulandı"),
        ("bad", bad, "❌ Çürütüldü"),
        ("meh", meh, "⚠️ Belirsiz"),
        ("info", len(result.steps), "🛠️ Araç çağrısı"),
    ]
    for col, (css, n, label) in zip(cols, cards):
        col.markdown(stat_card(css, n, label), unsafe_allow_html=True)

    st.write("")
    if is_youtube(url):
        left, right = st.columns([2, 1])
        with right:
            st.video(url)
        report_area = left
    else:
        report_area = st.container()

    with report_area:
        with st.container(border=True):
            st.markdown(result.report)
        st.download_button("📥 Raporu indir (.md)", result.report, file_name="rapor.md")
