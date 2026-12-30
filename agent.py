"""Agent döngüsü.

Akış:  kullanıcı mesajı -> model -> (araç çağrısı istiyor mu?)
          evet -> aracı çalıştır -> sonucu modele geri gönder -> tekrar model
          hayır -> modelin son cevabı = rapor

Döngüyü SDK'nın otomatik modu yerine elle yazıyoruz; böylece her adımı görebilir,
kaydedebilir ve arayüzde gösterebiliriz.
"""

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from prompts import SYSTEM_PROMPT
from tools import search, webpage, youtube

load_dotenv()

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_STEPS = 15  # Sonsuz döngüye karşı en fazla model çağrısı
MAX_TOOL_CALLS = 12  # Araç bütçesi: dolunca model eldeki bilgiyle raporu yazmak zorunda
MAX_RETRIES = 4  # Kota (429) veya yoğunluk (503) hatasında yeniden deneme sayısı
USAGE_FILE = Path(__file__).parent / "usage.json"


# --- Kullanım sayacı -------------------------------------------------------
# Google'ın günlük kotası Pasifik saatiyle gece yarısı sıfırlanır; sayacı da o güne göre tutarız.
# Bu, uygulamanın kendi sayımıdır (Google'ın resmi verisi değil); kesin değer için AI Studio'ya bakın.

def _quota_day() -> str:
    return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()


def _load_usage() -> dict:
    try:
        return json.loads(USAGE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def record_request(model: str) -> None:
    usage = _load_usage()
    day = usage.setdefault(_quota_day(), {})
    day[model] = day.get(model, 0) + 1
    USAGE_FILE.write_text(json.dumps(usage, indent=2))


def requests_today(model: str) -> int:
    return _load_usage().get(_quota_day(), {}).get(model, 0)

# Araç adı -> Python fonksiyonu
TOOL_FUNCTIONS: dict[str, Callable[..., dict]] = {
    "get_youtube_transcript": youtube.get_youtube_transcript,
    "read_webpage": webpage.read_webpage,
    "web_search": search.web_search,
}

def build_tools(summary_only: bool = False) -> list[types.Tool]:
    """Modele verilecek araçlar. 'Sadece özet' modunda arama aracı hiç verilmez."""
    declarations = [youtube.DECLARATION, webpage.DECLARATION]
    if not summary_only:
        declarations.append(search.DECLARATION)
    return [types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in declarations])]


SUMMARY_ONLY_NOTE = (
    "\n\n[SADECE ÖZET MODU] Kullanıcı doğrulama istemiyor: web araması yapma, "
    "'İddia Kontrolü' bölümünü yazma. Yalnızca Özet, Ana Fikirler ve Notlar bölümlerini yaz."
)


@dataclass
class Step:
    """Bir araç çağrısının kaydı (arayüzde ve değerlendirmede kullanılır)."""

    tool: str
    args: dict
    ok: bool
    summary: str


@dataclass
class AgentResult:
    report: str
    steps: list[Step] = field(default_factory=list)
    api_requests: int = 0  # Bu çalıştırmada yapılan başarılı model isteği sayısı


def _summarize_result(result: dict) -> str:
    if "error" in result:
        return result["error"]
    if result.get("content_type") == "music":
        return f"Müzik videosu algılandı ({result.get('title') or 'başlık yok'}); doğrulama atlanıyor"
    if "results" in result:
        return f"{len(result['results'])} sonuç bulundu"
    if "transcript" in result:
        return f"Altyazı alındı ({result['language']}, süre {result['duration']})"
    if "text" in result:
        return f"Sayfa okundu: {result.get('title') or result['url']}"
    return "Tamam"


def run_tool(name: str, args: dict) -> dict:
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return {"error": f"Bilinmeyen araç: {name}"}
    try:
        return func(**args)
    except Exception as e:  # Araç çökse bile agent devam edebilsin
        return {"error": f"{type(e).__name__}: {e}"}


def generate_with_retry(client: genai.Client, **kwargs) -> types.GenerateContentResponse:
    """Ücretsiz katmanda dakikalık kota dolarsa (429) ya da model yoğunsa (503) bekleyip tekrar dener."""
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(**kwargs)
            record_request(kwargs["model"])
            return response
        except errors.APIError as e:
            if e.code not in (429, 503) or attempt == MAX_RETRIES:
                raise
            if "per day" in str(e.message):
                # Günlük kota dolduysa beklemek anlamsız (saatler sonra sıfırlanır)
                raise RuntimeError(
                    f"'{kwargs.get('model')}' modelinin ücretsiz günlük istek kotası doldu. "
                    "Yan menüden başka bir model seçin (kotalar model başına ayrıdır) veya yarın tekrar deneyin."
                ) from e
            # Dakikalık kotada Google ne kadar bekleneceğini söylüyor ("retry in 9.5s")
            match = re.search(r"retry in ([\d.]+)s", str(e.message))
            wait = float(match.group(1)) + 1 if match else 20 * (attempt + 1)
            print(f"  … API {e.code}: {wait:.0f} sn bekleniyor", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("unreachable")


def run_agent(
    user_message: str,
    on_step: Callable[[Step], None] | None = None,
    model: str = MODEL,
    summary_only: bool = False,
) -> AgentResult:
    """Kullanıcı mesajını alır, agent döngüsünü çalıştırır ve raporu döndürür.

    on_step: her araç çağrısından sonra çağrılır (ör. arayüzde canlı ilerleme göstermek için).
    summary_only: True ise arama aracı verilmez; ajan yalnızca içeriği okuyup özetler.
    """
    client = genai.Client()  # GEMINI_API_KEY ortam değişkenini okur
    tools = build_tools(summary_only)
    allowed = {d.name for d in tools[0].function_declarations}
    if summary_only:
        user_message += SUMMARY_ONLY_NOTE
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=tools,
        # Araçları SDK değil biz çalıştırıyoruz
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
    ]
    steps: list[Step] = []
    n_requests = 0

    for _ in range(MAX_STEPS):
        if len(steps) >= MAX_TOOL_CALLS:
            # Bütçe doldu: araç çağırmayı kapat, model raporu yazsın
            config.tool_config = types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="NONE")
            )
        response = generate_with_retry(client, model=model, contents=contents, config=config)
        n_requests += 1

        if not response.candidates or response.candidates[0].content is None:
            return AgentResult("Model boş cevap döndürdü. Lütfen tekrar deneyin.", steps, n_requests)

        # Modelin cevabını olduğu gibi geçmişe ekle (düşünce imzaları korunur)
        contents.append(response.candidates[0].content)

        calls = response.function_calls
        if not calls:
            return AgentResult(response.text or "", steps, n_requests)

        # Model aynı anda birden fazla araç isteyebilir; hepsinin sonucu tek mesajda döner
        result_parts = []
        for call in calls:
            args = dict(call.args or {})
            if call.name not in allowed:
                # Kod tarafında da engel: verilmemiş bir aracı model istese bile çalıştırmayız
                result = {"error": f"'{call.name}' bu modda kullanılamaz."}
            elif len(steps) >= MAX_TOOL_CALLS:
                result = {"error": "Araç bütçesi doldu. Yeni araç çağırma; eldeki bilgiyle raporu yaz."}
            else:
                result = run_tool(call.name, args)
            step = Step(call.name, args, "error" not in result, _summarize_result(result))
            steps.append(step)
            if on_step:
                on_step(step)
            result_parts.append(
                types.Part.from_function_response(name=call.name, response=result, id=call.id)
            )
        contents.append(types.Content(role="user", parts=result_parts))

    return AgentResult(
        f"En fazla adım sayısına ({MAX_STEPS}) ulaşıldı, rapor tamamlanamadı.", steps, n_requests
    )


if __name__ == "__main__":
    # Komut satırından kullanım:  python agent.py "https://youtu.be/... bu videoyu özetle"
    if len(sys.argv) < 2:
        print('Kullanım: python agent.py "<link ve isteğin>"')
        sys.exit(1)

    def print_step(step: Step) -> None:
        mark = "✓" if step.ok else "✗"
        print(f"  {mark} {step.tool}({step.args}) -> {step.summary}")

    message = " ".join(sys.argv[1:])
    link = re.search(r"https?://\S+|\S+\.\S+/\S*", message)
    from url_guard import validate_source

    problem = validate_source(link.group(0)) if link else "Mesajda bir link bulunamadı."
    if problem:
        print(f"🚫 {problem}")
        sys.exit(1)

    print(f"Model: {MODEL}\nAdımlar:")
    result = run_agent(message, on_step=print_step)
    print("\n" + result.report)
    print(f"\n[{result.api_requests} API isteği | bugün {MODEL}: {requests_today(MODEL)}]")
