"""get_youtube_transcript aracı: bir YouTube videosunun altyazısını zaman damgalarıyla çeker."""

import json
import re
import ssl
import urllib.parse
import urllib.request

import certifi

from youtube_transcript_api import (
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)

# Modele gönderilecek en fazla karakter (çok uzun videolarda bağlamı korumak için)
MAX_CHARS = 200_000

# --- Müzik videosu tespiti ---------------------------------------------------
# Altyazı satırı müzik işareti içeriyorsa (♪, [Music], [Müzik] ...) "müzik satırı" sayılır.
MUSIC_LINE = re.compile(r"♪|\[(music|müzik|musique|música|musik|musica)\]", re.IGNORECASE)
# Başlıkta bunlardan biri geçiyorsa müzik videosu olma ihtimali yüksektir.
MUSIC_TITLE = re.compile(
    r"music video|lyric|official audio|official video|video klip|şarkı sözleri|\(audio\)|\bmv\b|\bft\.|\bfeat\.",
    re.IGNORECASE,
)
MUSIC_RATIO_STRONG = 0.7  # Satırların %70'i müzikse başlığa bakmadan müzik say
MUSIC_RATIO_WITH_TITLE = 0.3  # Başlık da müzik diyorsa %30 yeter
MIN_SPEECH_WORDS = 40  # Bundan az konuşma varsa özetlenecek içerik yok demektir

DECLARATION = {
    "name": "get_youtube_transcript",
    "description": (
        "Bir YouTube videosunun altyazı metnini [dakika:saniye] zaman damgalarıyla getirir. "
        "Kullanıcı bir YouTube linki verdiğinde ilk olarak bunu çağır."
    ),
    "parameters_json_schema": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "YouTube video linki veya video ID'si"},
        },
        "required": ["url"],
    },
}


def extract_video_id(url: str) -> str | None:
    """youtube.com/watch?v=..., youtu.be/..., /shorts/, /embed/ biçimlerinden video ID'sini çıkarır."""
    patterns = [
        r"(?:v=|/shorts/|/embed/|/live/|youtu\.be/)([A-Za-z0-9_-]{11})",
        r"^([A-Za-z0-9_-]{11})$",
    ]
    for pattern in patterns:
        match = re.search(pattern, url.strip())
        if match:
            return match.group(1)
    return None


def _timestamp(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def get_video_title(video_id: str) -> str | None:
    """YouTube'un ücretsiz, anahtarsız oEmbed servisiyle video başlığını alır."""
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    api = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(watch_url, safe="")
    try:
        context = ssl.create_default_context(cafile=certifi.where())  # macOS'ta sertifika sorunu için
        with urllib.request.urlopen(api, timeout=10, context=context) as resp:
            return json.load(resp).get("title")
    except Exception:
        return None


def classify_music(snippets: list, title: str | None) -> dict:
    """Altyazının ne kadarının müzik olduğunu ölçer ve videonun müzik videosu olup olmadığına karar verir."""
    texts = [s.text for s in snippets]
    music_lines = sum(1 for t in texts if MUSIC_LINE.search(t))
    ratio = music_lines / len(texts) if texts else 1.0
    speech_words = sum(len(t.split()) for t in texts if not MUSIC_LINE.search(t))
    title_hint = bool(title and MUSIC_TITLE.search(title))

    is_music = (
        ratio >= MUSIC_RATIO_STRONG
        or (title_hint and ratio >= MUSIC_RATIO_WITH_TITLE)
        or speech_words < MIN_SPEECH_WORDS
    )
    return {"is_music": is_music, "music_ratio": round(ratio, 2), "speech_words": speech_words, "title_hint": title_hint}


def get_youtube_transcript(url: str) -> dict:
    video_id = extract_video_id(url)
    if not video_id:
        return {"error": "Geçerli bir YouTube video ID'si bulunamadı."}

    api = YouTubeTranscriptApi()
    try:
        transcripts = api.list(video_id)
        try:
            # Önce Türkçe/İngilizce, elle yazılmış ya da otomatik
            transcript = transcripts.find_transcript(["tr", "en"])
        except NoTranscriptFound:
            # Yoksa mevcut ilk altyazıyı al
            transcript = next(iter(transcripts))
        fetched = transcript.fetch()
    except TranscriptsDisabled:
        return {"error": "Bu videoda altyazı kapalı, metin alınamadı."}
    except VideoUnavailable:
        return {"error": "Video bulunamadı veya erişilemiyor."}
    except StopIteration:
        return {"error": "Bu video için hiç altyazı yok."}
    except Exception as e:  # YouTube engellemesi vb.
        return {"error": f"Altyazı alınamadı: {type(e).__name__}: {e}"}

    title = get_video_title(video_id)
    music = classify_music(fetched.snippets, title)
    if music["is_music"]:
        # Altyazıyı modele göndermiyoruz: hem kota hem token tasarrufu
        return {
            "video_id": video_id,
            "title": title,
            "content_type": "music",
            "music_ratio": music["music_ratio"],
            "speech_words": music["speech_words"],
            "message": (
                "Bu video ağırlıklı olarak müzik içeriyor; özetlenecek veya doğrulanacak "
                "bir konuşma bulunamadı. Arama yapma, kullanıcıya kısaca bunu bildir."
            ),
        }

    lines = [f"[{_timestamp(s.start)}] {s.text}" for s in fetched.snippets]
    text = "\n".join(lines)
    truncated = len(text) > MAX_CHARS

    return {
        "video_id": video_id,
        "title": title,
        "content_type": "speech",
        "language": transcript.language,
        "auto_generated": transcript.is_generated,
        "duration": _timestamp(fetched.snippets[-1].start) if fetched.snippets else "00:00",
        "truncated": truncated,
        "transcript": text[:MAX_CHARS],
    }
