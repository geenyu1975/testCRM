"""
News scraper for 環境部、碳費、空汙 topics.
Primary:  Perplexity AI sonar (built-in web search).
Fallback: Google News RSS (feedparser, no API key).

Set PERPLEXITY_API_KEY in environment or in a .env file next to this script.
"""
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import feedparser
from bs4 import BeautifulSoup

# ── Constants ─────────────────────────────────────────────────────────────────

DEFAULT_KEYWORDS = [
    "環境部",
    "碳費", "碳排放", "淨零", "溫室氣體", "氣候變遷",
    "空氣污染", "空汙", "PM2.5", "空氣品質",
    "環評",
    "資源循環", "廢棄物", "減塑",
    "水污染", "土壤污染",
    "化學物質", "毒化災",
    "環保執法", "永續發展",
]

CONFIG_PATH = Path(__file__).parent / "config.json"


def get_keywords() -> list[str]:
    """Load keywords from config.json; fall back to DEFAULT_KEYWORDS."""
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            kws = cfg.get("keywords")
            if kws and isinstance(kws, list):
                return [str(k).strip() for k in kws if str(k).strip()]
        except Exception:
            pass
    return list(DEFAULT_KEYWORDS)

PERPLEXITY_MODEL = "sonar"

# ── 動態查詢建構（根據 config.json 關鍵字，取代硬寫查詢） ──────────────────────

def build_perplexity_queries(keywords: list[str], batch_size: int = 4) -> list[str]:
    """
    將關鍵字分批（每批 batch_size 個），組成 Perplexity 搜尋查詢。
    例如 ["碳費","環評","非法棄置","資源回收"] → "台灣碳費、環評、非法棄置、資源回收最新新聞"
    """
    queries = []
    for i in range(0, len(keywords), batch_size):
        batch = keywords[i : i + batch_size]
        kw_str = "、".join(batch)
        queries.append(f"台灣{kw_str}最新新聞")
    return queries


def build_rss_sources(keywords: list[str], batch_size: int = 3) -> list[dict]:
    """
    將關鍵字分批（每批 batch_size 個），組成 Google News RSS 來源。
    例如 ["碳費","環評","非法棄置"] →
        name: "Google新聞-碳費/環評"
        url:  https://news.google.com/rss/search?q=碳費+環評+非法棄置&...
    """
    sources = []
    for i in range(0, len(keywords), batch_size):
        batch = keywords[i : i + batch_size]
        q = "+".join(batch)
        name = "Google新聞-" + "/".join(batch[:2])
        url = (
            f"https://news.google.com/rss/search"
            f"?q={q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
        )
        sources.append({"name": name, "url": url})
    return sources

# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class NewsArticle:
    title: str
    summary: str
    url: str
    source: str
    published: str
    keywords_found: list = field(default_factory=list)
    full_text: str = ""
    is_updated: bool = False       # True if same URL appeared before but content changed
    previous_summary: str = ""     # Previous summary before the update


def find_keywords(text: str) -> list:
    return [kw for kw in get_keywords() if kw in text]


def _parse_date(s: str) -> datetime | None:
    """Parse RSS (RFC 822) and ISO date strings."""
    from email.utils import parsedate_to_datetime
    s = s.strip()
    try:
        return parsedate_to_datetime(s)
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def filter_today(articles: list["NewsArticle"], hours: int = 48) -> list["NewsArticle"]:
    """Keep articles published within the last `hours` hours.
    Also reject articles with future dates (Perplexity occasionally returns wrong dates).
    Articles with unparseable dates are kept to avoid silent data loss."""
    from datetime import timezone, timedelta
    now = datetime.now(tz=timezone.utc)
    cutoff = now - timedelta(hours=hours)
    future_limit = now + timedelta(hours=2)  # allow 2-hour timezone tolerance
    kept, dropped_old, dropped_future = [], 0, 0
    for a in articles:
        dt = _parse_date(a.published)
        if dt is None:
            kept.append(a)
            continue
        # Make timezone-aware for comparison
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt > future_limit:
            print(f"[scraper] 捨棄未來日期新聞（{a.published}）：{a.title[:40]}")
            dropped_future += 1
        elif dt >= cutoff:
            kept.append(a)
        else:
            dropped_old += 1
    if dropped_old:
        print(f"[scraper] 過濾舊新聞：捨棄 {dropped_old} 則（逾 {hours} 小時），保留 {len(kept)} 則")
    if dropped_future:
        print(f"[scraper] 過濾未來日期：捨棄 {dropped_future} 則")
    return kept


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load_api_key() -> str | None:
    """Read PERPLEXITY_API_KEY from environment, then from .env next to this file."""
    key = os.environ.get("PERPLEXITY_API_KEY", "").strip()
    if key:
        return key

    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("PERPLEXITY_API_KEY"):
                _, _, val = line.partition("=")
                val = val.strip().strip('"').strip("'")
                if val:
                    return val
    return None


def _extract_json_list(text: str) -> list:
    """Pull a JSON array out of a response that may have markdown fencing."""
    # Strip ```json ... ``` fences
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`").strip()

    # Find outermost [ ... ]
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1:
        return []
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []


# ── Perplexity AI (sonar — built-in web search) ───────────────────────────────

_SYSTEM_PROMPT = "你是台灣環境新聞助理，專門蒐集最新的台灣環境政策、碳費、空汙相關報導。"

_USER_PROMPT = """\
請搜尋「{query}」的**最近 7 天**新聞。

回傳 **純 JSON 陣列**（不要 markdown、不要說明文字），每筆格式：
[
  {{
    "title":     "新聞標題",
    "summary":   "100 字以內摘要",
    "source":    "媒體名稱",
    "published": "YYYY-MM-DD",
    "url":       "文章網址"
  }}
]

最多 10 筆，僅包含與環境/碳費/空汙直接相關的報導。"""


def _perplexity_search(query: str, client) -> list[NewsArticle]:
    """One Perplexity call with sonar online search → list of NewsArticle."""
    try:
        response = client.chat.completions.create(
            model=PERPLEXITY_MODEL,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": _USER_PROMPT.format(query=query)},
            ],
            temperature=0,
        )
    except Exception as e:
        print(f"[scraper] Perplexity API error for '{query}': {e}")
        return []

    raw_text = response.choices[0].message.content or ""

    # ── Parse JSON from response ───────────────────────────────────────────
    items = _extract_json_list(raw_text)

    # ── Harvest citation URLs from response metadata as URL pool ──────────
    url_pool: list[str] = []
    try:
        citations = response.citations  # list of URL strings
        if citations:
            url_pool = list(citations)
    except AttributeError:
        pass

    articles: list[NewsArticle] = []
    today = datetime.now().strftime("%Y-%m-%d")
    citation_index = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        summary = str(item.get("summary", "")).strip()
        source = str(item.get("source", "Perplexity Search")).strip()
        published = str(item.get("published", today)).strip()
        url = str(item.get("url", "")).strip()

        if not title:
            continue

        # Fill missing URL from citation pool in order
        if not url and citation_index < len(url_pool):
            url = url_pool[citation_index]
            citation_index += 1

        combined = title + " " + summary
        kw_found = find_keywords(combined)

        articles.append(
            NewsArticle(
                title=title,
                summary=summary[:300],
                url=url,
                source=source,
                published=published,
                keywords_found=kw_found if kw_found else [query.split()[0]],
            )
        )

    return articles


def scrape_perplexity(api_key: str) -> list[NewsArticle]:
    """Run all queries via Perplexity sonar online search.
    Queries are built dynamically from the current keyword list."""
    try:
        from openai import OpenAI
    except ImportError:
        print("[scraper] openai not installed. Run: pip install openai")
        return []

    client = OpenAI(api_key=api_key, base_url="https://api.perplexity.ai")
    all_articles: list[NewsArticle] = []

    keywords = get_keywords()
    queries = build_perplexity_queries(keywords)
    print(f"[scraper] 關鍵字 {len(keywords)} 個 → 分為 {len(queries)} 個 Perplexity 查詢")

    for query in queries:
        print(f"[scraper] Perplexity search: {query}")
        results = _perplexity_search(query, client)
        print(f"           → {len(results)} articles")
        all_articles.extend(results)
        time.sleep(1)

    return all_articles


# ── RSS fallback ──────────────────────────────────────────────────────────────

def _scrape_rss_source(source: dict) -> list[NewsArticle]:
    articles = []
    try:
        feed = feedparser.parse(source["url"])
        for entry in feed.entries[:15]:
            title = entry.get("title", "")
            summary = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text()
            url = entry.get("link", "")
            published = entry.get("published", datetime.now().strftime("%Y-%m-%d %H:%M"))

            combined = title + " " + summary
            kw_found = find_keywords(combined)
            if not kw_found:
                continue

            articles.append(
                NewsArticle(
                    title=title,
                    summary=summary[:300],
                    url=url,
                    source=source["name"],
                    published=published,
                    keywords_found=kw_found,
                )
            )
            time.sleep(0.3)
    except Exception as e:
        print(f"[scraper] RSS error for {source['name']}: {e}")
    return articles


def scrape_rss_all() -> list[NewsArticle]:
    """Fetch from Google News RSS.
    Sources are built dynamically from the current keyword list."""
    keywords = get_keywords()
    sources = build_rss_sources(keywords)
    print(f"[scraper] 關鍵字 {len(keywords)} 個 → 分為 {len(sources)} 個 RSS 來源")

    all_articles = []
    for source in sources:
        print(f"[scraper] RSS fetch: {source['name']}")
        all_articles.extend(_scrape_rss_source(source))
    return all_articles


# ── Dedup & entry point ───────────────────────────────────────────────────────

def deduplicate(articles: list[NewsArticle]) -> list[NewsArticle]:
    """Remove duplicates by URL (exact) and by normalised title prefix (fuzzy)."""
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    unique = []
    for a in articles:
        # URL-based dedup (most reliable)
        url_key = a.url.strip().rstrip("/")
        if url_key and url_key in seen_urls:
            continue

        # Title-based dedup: strip whitespace/punctuation, take first 30 chars
        title_key = re.sub(r"[\s\W]", "", a.title)[:30].lower()
        if title_key and title_key in seen_titles:
            continue

        if url_key:
            seen_urls.add(url_key)
        if title_key:
            seen_titles.add(title_key)
        unique.append(a)
    return unique


def scrape_all() -> list[NewsArticle]:
    """
    Run Perplexity AI search and Google News RSS **in parallel**, then
    merge and deduplicate the combined results.

    If PERPLEXITY_API_KEY is not set, only RSS is used.
    """
    import concurrent.futures

    api_key = _load_api_key()
    futures_map: dict[str, concurrent.futures.Future] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        if api_key:
            print("[scraper] Launching Perplexity + RSS in parallel...")
            futures_map["perplexity"] = pool.submit(scrape_perplexity, api_key)
        else:
            print("[scraper] PERPLEXITY_API_KEY not set → RSS only")
        futures_map["rss"] = pool.submit(scrape_rss_all)

    perplexity_articles: list[NewsArticle] = []
    rss_articles: list[NewsArticle] = []

    if "perplexity" in futures_map:
        try:
            perplexity_articles = futures_map["perplexity"].result()
        except Exception as e:
            print(f"[scraper] Perplexity thread failed: {e}")

    try:
        rss_articles = futures_map["rss"].result()
    except Exception as e:
        print(f"[scraper] RSS thread failed: {e}")

    print(f"[scraper] Perplexity: {len(perplexity_articles)} 則　RSS: {len(rss_articles)} 則　→ 合併去重中...")

    # Perplexity results first so AI-searched data wins on title collision
    combined = perplexity_articles + rss_articles
    unique = deduplicate(combined)
    print(f"[scraper] 去重後剩 {len(unique)} 則")
    return unique
