"""Girdi doğrulama: ajan çalışmadan önce linkin desteklenip desteklenmediğini kontrol eder.

Katman 1: Link biçimi (http/https, geçerli alan adı)
Katman 2: Alan adı engel listesi (sosyal medya, e-ticaret, diğer video platformları, link kısaltıcılar)
Katman 3: Sayfa içeriği (ürün sayfası mı, okunabilir makale var mı) -> tools/webpage.py: check_article

Bu kontroller API isteği harcamaz ve modelin kararına bırakılmaz.
"""

from urllib.parse import urlparse

YOUTUBE_DOMAINS = {"youtube.com", "youtu.be", "youtube-nocookie.com"}

# Alan adının kendisi veya alt alan adları (m.facebook.com, tr.instagram.com ...) engellenir
BLOCKED_DOMAINS = {
    "social": {
        "facebook.com", "fb.com", "fb.watch", "instagram.com", "tiktok.com", "twitter.com",
        "x.com", "linkedin.com", "reddit.com", "pinterest.com", "snapchat.com", "threads.net",
        "threads.com", "tumblr.com", "t.me", "telegram.org", "whatsapp.com", "discord.com",
        "discord.gg", "vk.com", "bsky.app", "eksisozluk.com",
    },
    "video": {"vimeo.com", "dailymotion.com", "twitch.tv", "kick.com", "rumble.com"},
    "shortener": {
        "bit.ly", "t.co", "tinyurl.com", "goo.gl", "ow.ly", "is.gd", "buff.ly",
        "rebrand.ly", "cutt.ly", "shorturl.at", "tiny.cc",
    },
}

# E-ticaret markaları her ülke uzantısında engellenir (amazon.com, amazon.com.tr, amazon.de ...)
ECOMMERCE_BRANDS = {
    "amazon", "trendyol", "hepsiburada", "n11", "ebay", "etsy", "aliexpress", "alibaba",
    "temu", "shein", "walmart", "ciceksepeti", "gittigidiyor", "sahibinden", "letgo",
    "getir", "yemeksepeti", "akakce", "cimri", "pazarama", "morhipo", "boyner",
    "mediamarkt", "vatanbilgisayar", "teknosa", "migros", "a101", "bim", "lcwaikiki", "koton",
}

MESSAGES = {
    "social": "Sosyal medya paylaşımları desteklenmiyor.",
    "ecommerce": "Alışveriş / e-ticaret siteleri desteklenmiyor.",
    "video": "Şu an yalnızca YouTube videoları destekleniyor.",
    "shortener": "Kısaltılmış linkler desteklenmiyor; lütfen linkin tam adresini girin.",
}

SUPPORTED_HINT = "Desteklenen linkler: YouTube videoları ve haber / blog / makale sayfaları."


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _matches(host: str, domains: set[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def is_youtube(url: str) -> bool:
    return _matches(_host(url), YOUTUBE_DOMAINS)


def blocked_reason(url: str) -> str | None:
    """Katman 2: Link engelli bir kategorideyse kullanıcıya gösterilecek mesajı döndürür."""
    host = _host(url)
    for category, domains in BLOCKED_DOMAINS.items():
        if _matches(host, domains):
            return MESSAGES[category]
    if any(label in ECOMMERCE_BRANDS for label in host.split(".")):
        return MESSAGES["ecommerce"]
    return None


def check_url(url: str) -> str | None:
    """Katman 1 + 2: Sorun yoksa None, varsa kullanıcıya gösterilecek hata mesajını döndürür."""
    url = url.strip()
    if not url:
        return "Lütfen bir link girin."
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or "." not in (parsed.hostname or ""):
        return f"Bu geçerli bir web linki değil (http:// veya https:// ile başlamalı). {SUPPORTED_HINT}"

    reason = blocked_reason(url)
    if reason:
        return f"{reason} {SUPPORTED_HINT}"

    if is_youtube(url):
        from tools.youtube import extract_video_id  # döngüsel içe aktarmayı önlemek için burada

        if not extract_video_id(url):
            return "Bu bir YouTube video linki değil (kanal veya oynatma listesi linkleri desteklenmiyor)."
    elif parsed.path.strip("/") == "":
        return "Bu bir sitenin ana sayfası; lütfen belirli bir makalenin veya haberin linkini girin."
    return None


def validate_source(url: str) -> str | None:
    """Kullanıcının linki için üç katmanın hepsi. Sorun yoksa None döndürür."""
    error = check_url(url)
    if error or is_youtube(url):
        return error

    from tools.webpage import check_article  # Katman 3

    return check_article(url.strip())
