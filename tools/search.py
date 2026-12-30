"""web_search aracı: internette arama yapar (ücretsiz, API anahtarı gerektirmez)."""

import time

from ddgs import DDGS

from url_guard import blocked_reason

DECLARATION = {
    "name": "web_search",
    "description": (
        "İnternette arama yapar ve başlık, link, kısa özet listesi döndürür. "
        "İçerikte geçen bir iddiayı veya kavramı doğrulamak için kullan. "
        "Özetler yetersizse önemli sonuçları read_webpage ile aç."
    ),
    "parameters_json_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Arama sorgusu"},
            "max_results": {
                "type": "integer",
                "description": "Kaç sonuç dönsün (1-10, varsayılan 5)",
            },
        },
        "required": ["query"],
    },
}


# Art arda çok arama yapılınca motorlar geçici olarak boş dönebiliyor;
# bu durumda kısa bir beklemeyle sıradaki motoru deneriz.
BACKENDS = ["auto", "google", "bing", "brave"]


def web_search(query: str, max_results: int = 5) -> dict:
    max_results = max(1, min(int(max_results), 10))
    raw, last_error = [], None
    for i, backend in enumerate(BACKENDS):
        if i:
            time.sleep(1.5)
        try:
            raw = DDGS().text(query, max_results=max_results, backend=backend)
            if raw:
                break
        except Exception as e:
            last_error = e

    if not raw:
        if last_error and "No results" not in str(last_error):
            return {"query": query, "error": f"Arama başarısız: {type(last_error).__name__}: {last_error}"}
        return {"query": query, "results": [], "note": "Sonuç yok; daha kısa ve sade bir sorgu dene."}

    # Sosyal medya / e-ticaret sonuçları kaynak olarak kullanılmasın diye elenir
    results = [
        {"title": r.get("title"), "url": r.get("href"), "snippet": r.get("body")}
        for r in raw
        if not blocked_reason(r.get("href") or "")
    ]
    return {"query": query, "results": results}
