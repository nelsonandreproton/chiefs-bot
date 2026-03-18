#!/usr/bin/env python3
"""
Kansas City Chiefs News Bot
Verifica notícias de várias fontes e envia apenas as novas (deduplicação por URL).

Fontes:
  - Arrowhead Addict (RSS)
  - Arrowhead Pride (scraping)
  - NFL.com Chiefs (SerpAPI)

Configuração via variáveis de ambiente:
  CHIEFS_BOT_TOKEN  — token do bot Telegram
  CHIEFS_CHAT_ID    — chat ID de destino
  SERPAPI_KEY       — chave SerpAPI
"""

import json
import logging
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ── Config ─────────────────────────────────────────────────────────────────────

BOT_TOKEN = os.environ.get("CHIEFS_BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHIEFS_CHAT_ID", "")
SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "")

if not BOT_TOKEN or not CHAT_ID:
    raise RuntimeError("CHIEFS_BOT_TOKEN e CHIEFS_CHAT_ID são obrigatórios.")

SCRIPTS_DIR = Path(__file__).parent
STATE_FILE = SCRIPTS_DIR / "chiefs_seen.json"

CHECK_INTERVAL = 3600  # segundos entre verificações (1 hora)
MAX_SEEN = 500         # máximo de URLs guardados no histórico

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%SZ"
)
log = logging.getLogger(__name__)

# ── State ──────────────────────────────────────────────────────────────────────

def load_seen() -> set:
    if not STATE_FILE.exists():
        return set()
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    except (json.JSONDecodeError, OSError) as e:
        log.error("Erro ao carregar estado: %s", e)
        return set()


def save_seen(seen: set) -> None:
    # Mantém só os MAX_SEEN mais recentes (lista ordenada)
    seen_list = list(seen)[-MAX_SEEN:]
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(seen_list, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


# ── Telegram ───────────────────────────────────────────────────────────────────

def send(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    chunks = [text[i:i+4096] for i in range(0, len(text), 4096)]
    for chunk in chunks:
        payload = json.dumps({
            "chat_id": CHAT_ID,
            "text": chunk,
            "disable_web_page_preview": True,
        }).encode()
        req = urllib.request.Request(url, data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=15)
        except Exception as e:
            log.error("Erro ao enviar Telegram: %s", type(e).__name__)


# ── Sources ────────────────────────────────────────────────────────────────────

def fetch_rss(url: str, max_age_hours: int = 48) -> list[dict]:
    """Fetch RSS feed and return recent items."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
        root = ET.fromstring(data)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        items = []
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = item.findtext("pubDate") or ""
            # Limpa parâmetros UTM do link
            link = link.split("?")[0]
            if not title or not link:
                continue
            # Parse data
            try:
                from email.utils import parsedate_to_datetime
                pub_dt = parsedate_to_datetime(pub)
                if pub_dt < cutoff:
                    continue
            except Exception:
                pass  # Se não conseguir parsear a data, inclui na mesma
            items.append({"title": title, "link": link, "source": url, "pub": pub[:16]})
        return items
    except Exception as e:
        log.warning("Erro ao buscar RSS %s: %s", url, type(e).__name__)
        return []


def fetch_serpapi_chiefs(max_results: int = 5) -> list[dict]:
    """Busca notícias recentes dos Chiefs via SerpAPI Google News."""
    if not SERPAPI_KEY:
        return []
    try:
        params = {
            "engine": "google_news",
            "q": "Kansas City Chiefs",
            "gl": "us",
            "hl": "en",
            "tbs": "qdr:d",
            "api_key": SERPAPI_KEY,
        }
        url = "https://serpapi.com/search?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read())
        items = []
        for item in data.get("news_results", [])[:max_results]:
            title = (item.get("title") or "").strip()
            link = (item.get("link") or "").strip()
            source = item.get("source", {}).get("name", "NFL.com")
            date = item.get("date", "")
            if not title or not link:
                continue
            # Filtrar só artigos da NFL.com
            if "nfl.com" not in link:
                continue
            items.append({"title": title, "link": link, "source": source, "pub": date[:16]})
        return items
    except Exception as e:
        log.warning("Erro SerpAPI: %s", type(e).__name__)
        return []


def fetch_arrowhead_pride() -> list[dict]:
    """Scrape Arrowhead Pride via RSS alternativo ou Playwright."""
    # Tenta vários RSS conhecidos do SB Nation / Vox Media
    feeds = [
        "https://www.arrowheadpride.com/rss/index.xml",
        "https://www.arrowheadpride.com/rss/current.xml",
        "https://www.arrowheadpride.com/atom.xml",
    ]
    for feed in feeds:
        items = fetch_rss(feed)
        if items:
            for item in items:
                item["source"] = "Arrowhead Pride"
            return items
    return []


# ── Formatter ──────────────────────────────────────────────────────────────────

def format_article(item: dict) -> str:
    source = item.get("source", "")
    if "arrowheadaddict" in source:
        label = "🏹 Arrowhead Addict"
    elif "arrowheadpride" in source or "Arrowhead Pride" in source:
        label = "🏹 Arrowhead Pride"
    elif "nfl" in source.lower():
        label = "🏈 NFL.com"
    else:
        label = "📰 " + source[:30]

    pub = item.get("pub", "")
    pub_str = f" · {pub}" if pub else ""

    return f"{label}{pub_str}\n{item['title']}\n🔗 {item['link']}"


# ── Main check ─────────────────────────────────────────────────────────────────

def run_check() -> None:
    seen = load_seen()
    new_items = []

    # Arrowhead Addict (RSS)
    items = fetch_rss("https://arrowheadaddict.com/feed")
    for item in items:
        item["source"] = "arrowheadaddict.com"
        if item["link"] not in seen:
            new_items.append(item)
            seen.add(item["link"])

    # Arrowhead Pride
    items = fetch_arrowhead_pride()
    for item in items:
        if item["link"] not in seen:
            new_items.append(item)
            seen.add(item["link"])

    # NFL.com via SerpAPI
    items = fetch_serpapi_chiefs()
    for item in items:
        if item["link"] not in seen:
            new_items.append(item)
            seen.add(item["link"])

    if new_items:
        log.info("%d novos artigos encontrados.", len(new_items))
        header = f"🏈 Kansas City Chiefs — {len(new_items)} nova(s) notícia(s)\n"
        send(header + "\n\n".join(format_article(i) for i in new_items))
    else:
        log.info("Sem novidades.")

    save_seen(seen)


# ── Entry point ────────────────────────────────────────────────────────────────

def main():
    import signal
    shutdown = False

    def handle_signal(*_):
        nonlocal shutdown
        shutdown = True

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    log.info("Chiefs Bot iniciado. Verificação a cada %dh.", CHECK_INTERVAL // 3600)

    # Primeira verificação ao arrancar
    run_check()

    while not shutdown:
        for _ in range(CHECK_INTERVAL):
            if shutdown:
                break
            time.sleep(1)
        if not shutdown:
            run_check()

    log.info("Chiefs Bot encerrado.")


if __name__ == "__main__":
    main()
