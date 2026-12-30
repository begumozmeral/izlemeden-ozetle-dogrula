"""read_webpage aracı: bir web sayfasının ana metnini (menü, reklam vb. olmadan) çıkarır."""

import re
from functools import lru_cache

import trafilatura

from url_guard import SUPPORTED_HINT, blocked_reason

# Bir sayfadan modele gönderilecek en fazla karakter
MAX_CHARS = 12_000
# Kullanıcının linkinde bundan az kelime varsa "makale yok" sayılır
MIN_ARTICLE_WORDS = 150
# Sayfa kendini ürün olarak tanıtıyor mu? (Open Graph veya schema.org işaretleri)
PRODUCT_MARKERS = re.compile(
    r'property=["\']og:type["\']\s+content=["\'](og:)?product|"@type"\s*:\s*"Product"',
    re.IGNORECASE,
)

DECLARATION = {
    "name": "read_webpage",
    "description": (
        "Bir web sayfasını (makale, haber, blog) açar ve ana metnini döndürür. "
        "Kullanıcının verdiği makale linkini okumak ve arama sonuçlarındaki kaynakları "
        "doğrulamak için kullan. Sosyal medya ve e-ticaret siteleri açılamaz."
    ),
    "parameters_json_schema": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Okunacak sayfanın tam adresi"},
        },
        "required": ["url"],
    },
}


@lru_cache(maxsize=32)
def _download(url: str) -> str | None:
    """Sayfayı indirir. Önbellek sayesinde ön kontrol ve ajan aynı sayfayı iki kez indirmez."""
    return trafilatura.fetch_url(url)


def check_article(url: str) -> str | None:
    """Katman 3: Kullanıcının linki okunabilir bir makale mi? Sorun yoksa None döndürür."""
    try:
        html = _download(url)
    except Exception:
        html = None
    if not html:
        return "Sayfa açılamadı (erişim engeli, ödeme duvarı veya geçersiz link)."
    if PRODUCT_MARKERS.search(html):
        return f"Bu bir ürün sayfası gibi görünüyor. {SUPPORTED_HINT}"
    text = trafilatura.extract(html, url=url, include_comments=False) or ""
    if len(text.split()) < MIN_ARTICLE_WORDS:
        return f"Bu sayfada özetlenecek bir makale bulunamadı. {SUPPORTED_HINT}"
    return None


def read_webpage(url: str) -> dict:
    # Engel listesi ajanın doğrulama için açtığı sayfalara da uygulanır
    reason = blocked_reason(url)
    if reason:
        return {"url": url, "error": f"Bu kaynak kullanılamaz: {reason} Başka bir kaynak seç."}

    try:
        downloaded = _download(url)
    except Exception as e:
        return {"url": url, "error": f"Sayfa indirilemedi: {e}"}
    if not downloaded:
        return {"url": url, "error": "Sayfa indirilemedi (erişim engeli, ödeme duvarı veya geçersiz link)."}

    text = trafilatura.extract(downloaded, url=url, include_comments=False)
    if not text:
        return {"url": url, "error": "Sayfadan okunabilir metin çıkarılamadı (JavaScript ile yükleniyor olabilir)."}

    metadata = trafilatura.extract_metadata(downloaded, default_url=url)
    return {
        "url": url,
        "title": metadata.title if metadata else None,
        "date": metadata.date if metadata else None,
        "truncated": len(text) > MAX_CHARS,
        "text": text[:MAX_CHARS],
    }
