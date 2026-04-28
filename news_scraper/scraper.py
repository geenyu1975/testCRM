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
from datetime import datetime, timedelta
from pathlib import Path

import feedparser
import requests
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

def build_perplexity_queries(keywords: list[str], batch_size: int = 6) -> list[str]:
    """
    將關鍵字分批（每批 batch_size 個），組成 Perplexity 搜尋查詢。
    例如 ["碳費","環評","非法棄置","資源回收"] → "台灣碳費、環評、非法棄置、資源回收最新新聞"

    batch_size 從 4 調整為 6：78 個關鍵字產生約 13 次查詢（原 20 次），
    減少約 35% API 呼叫，在關鍵字覆蓋率幾乎不變的前提下大幅降低 token 用量。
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
    source_type: str = "news"      # "news" | "social"（社群貼文標記）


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


def _load_env_key(var_name: str) -> str | None:
    """
    Generic loader: read *var_name* from os.environ first, then .env file.
    Returns None (never raises) — callers decide whether to Fail Fast or skip.
    """
    key = os.environ.get(var_name, "").strip()
    if key:
        return key

    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(var_name):
                _, _, val = line.partition("=")
                val = val.strip().strip('"').strip("'")
                if val:
                    return val
    return None


def _require_env_key(var_name: str) -> str:
    """
    Fail Fast: raise RuntimeError immediately if *var_name* is not set.
    Use this for features that MUST have a key to function.
    """
    val = _load_env_key(var_name)
    if not val:
        raise RuntimeError(
            f"[scraper] 缺少必要環境變數 {var_name}。"
            f"請在 .env 檔案中設定 {var_name}=<your_key>，不可為空。"
        )
    return val


# HTML 解析最大輸入長度（512 KB）：防止超大 payload 造成 DoS
_HTML_MAX_BYTES = 512 * 1024  # 512 KB

def _safe_parse_html(raw: str) -> "BeautifulSoup":
    """
    安全 HTML 解析統一入口：
    1. 強制長度截斷（512 KB），防止超大 payload DoS。
    2. 固定使用 Python 內建 html.parser（非 lxml），完全迴避 XXE 風險。
       ⚠️  請勿改為 "lxml" 或 "lxml-xml"，lxml 支援 XML 外部實體（XXE）。
    3. 僅供內部使用，所有外部 HTML 必須經此函式解析。
    """
    if len(raw) > _HTML_MAX_BYTES:
        raw = raw[:_HTML_MAX_BYTES]
        print(f"[scraper] ⚠️  HTML 輸入超過 {_HTML_MAX_BYTES // 1024} KB，已截斷以防 DoS")
    # 固定使用 html.parser — 不可替換為 lxml 或 lxml-xml
    return BeautifulSoup(raw, "html.parser")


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
            summary = _safe_parse_html(entry.get("summary", "")).get_text()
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


# ── PTT ──────────────────────────────────────────────────────────────────────
# 使用 curl-cffi 模擬 Chrome TLS 指紋，繞過 PTT 的 TLS 辨識防護

PTT_BASE    = "https://www.ptt.cc"
PTT_COOKIE  = {"Cookie": "over18=1"}
PTT_BOARDS  = [
    {"board": "Gossiping",    "filter_kw": True},   # 八卦板（最活躍），需關鍵字過濾
    {"board": "HatePolitics", "filter_kw": True},   # 政黑板（環境政策政治討論），需關鍵字過濾
    {"board": "Stock",        "filter_kw": True},   # 股市板（碳費/ESG/台積電討論），需關鍵字過濾
]


def _curl_get(url: str, headers: dict | None = None, timeout: int = 10):
    """使用 curl-cffi 模擬 Chrome 107 TLS 指紋發出 GET 請求（對 PTT 最穩定）。"""
    try:
        from curl_cffi import requests as _cr
        return _cr.get(url, headers=headers or {}, impersonate="chrome107", timeout=timeout)
    except ImportError:
        raise RuntimeError("curl-cffi 未安裝，請執行：pip install curl-cffi")


def _parse_ptt_date(date_str: str) -> str:
    """Convert PTT date strings (' 4/23', '4/23') to YYYY-MM-DD."""
    from datetime import date as _date
    date_str = date_str.strip()
    year = datetime.now().year
    try:
        dt = datetime.strptime(f"{date_str} {year}", "%m/%d %Y")
        if dt.date() > _date.today():   # 跨年保護
            dt = dt.replace(year=year - 1)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return datetime.now().strftime("%Y-%m-%d")


def _scrape_ptt_board(board: str, keywords: list[str],
                      filter_kw: bool, pages: int = 2) -> list[NewsArticle]:
    articles = []
    url = f"{PTT_BASE}/bbs/{board}/"
    for _ in range(pages):
        try:
            resp = _curl_get(url, headers=PTT_COOKIE)
            resp.raise_for_status()
        except Exception as e:
            print(f"[scraper] PTT {board} error: {e}")
            break

        soup  = _safe_parse_html(resp.content.decode("utf-8", errors="replace"))
        raw   = [e for e in soup.select(".r-ent") if e.select_one(".title a")]
        print(f"           fetched {len(raw)} entries", end="")
        for entry in raw:
            title_tag = entry.select_one(".title a")
            title = title_tag.get_text(strip=True)
            if filter_kw and not any(kw in title for kw in keywords):
                continue

            href      = title_tag.get("href", "")
            art_url   = PTT_BASE + href
            date_tag  = entry.select_one(".date")
            push_tag  = entry.select_one(".nrec span")
            published = _parse_ptt_date(date_tag.get_text() if date_tag else "")
            push_cnt  = push_tag.get_text(strip=True) if push_tag else ""
            summary   = f"[推 {push_cnt}] {title}" if push_cnt else title
            kw_found  = find_keywords(title)

            articles.append(NewsArticle(
                title=title,
                summary=summary,
                url=art_url,
                source=f"PTT/{board}",
                published=published,
                keywords_found=kw_found if kw_found else [board],
            ))

        print(f", 關鍵字命中 {len(articles)} 則")
        # 找「上頁」連結
        paging = soup.select(".btn-group-paging .btn.wide")
        prev_href = paging[1].get("href", "") if len(paging) >= 2 else ""
        if not prev_href or "disabled" in (paging[1].get("class") or []):
            break
        url = PTT_BASE + prev_href
        time.sleep(0.5)

    return articles


def scrape_ptt(keywords: list[str]) -> list[NewsArticle]:
    """爬取 PTT Gossiping 與 Energy 板（均需關鍵字過濾）。"""
    all_articles: list[NewsArticle] = []
    for cfg in PTT_BOARDS:
        board = cfg["board"]
        print(f"[scraper] PTT fetch: {board}")
        results = _scrape_ptt_board(board, keywords, cfg["filter_kw"])
        print(f"           → {len(results)} posts")
        all_articles.extend(results)
        time.sleep(1)
    return all_articles


# ── Dcard ─────────────────────────────────────────────────────────────────────
# Dcard 使用 Cloudflare 保護（JS 挑戰），curl-cffi 無法繞過。
# 目前暫時回傳空清單；未來可改用 Playwright 實作。

def scrape_dcard(keywords: list[str]) -> list[NewsArticle]:
    """Dcard 受 Cloudflare JS 挑戰保護，目前暫不支援。"""
    print("[scraper] Dcard: 受 Cloudflare 保護，暫時略過（需 Playwright 才能存取）")
    return []


# ── YouTube Data API v3 ───────────────────────────────────────────────────────

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_MAX_RESULTS = 10  # per keyword batch (quota: 100 units/search)

def scrape_youtube(keywords: list[str]) -> list[NewsArticle]:
    """
    使用 YouTube Data API v3 搜尋環境相關影片。
    金鑰必須設定在 .env 的 YOUTUBE_API_KEY，否則 Fail Fast 並回傳空清單。
    每日免費配額：10,000 units；每次 search 消耗 100 units。
    """
    api_key = _load_env_key("YOUTUBE_API_KEY")
    if not api_key:
        print("[scraper] YouTube: YOUTUBE_API_KEY 未設定，略過 YouTube 爬梳")
        return []

    # 只取前幾個關鍵字避免消耗過多配額（每次 search = 100 units）
    search_terms = ["台灣環境部 環保", "台灣碳費 淨零", "台灣空汙 PM2.5"]
    # 加入前 3 個自訂關鍵字
    for kw in keywords[:3]:
        search_terms.append(f"台灣 {kw}")

    now_taipei = datetime.now().astimezone()
    published_after = (now_taipei - timedelta(days=7)).strftime("%Y-%m-%dT00:00:00Z")

    articles: list[NewsArticle] = []
    seen_ids: set[str] = set()

    for term in search_terms:
        try:
            params = {
                "part":          "snippet",
                "q":             term,
                "type":          "video",
                "regionCode":    "TW",
                "relevanceLanguage": "zh",
                "publishedAfter": published_after,
                "maxResults":    YOUTUBE_MAX_RESULTS,
                "key":           api_key,
            }
            resp = requests.get(YOUTUBE_SEARCH_URL, params=params, timeout=15)
            if resp.status_code == 403:
                # Fail Fast on auth error — key invalid or quota exhausted
                raise RuntimeError(
                    f"[scraper] YouTube API 回傳 403：API 金鑰無效或已超出每日配額。"
                    f"請確認 YOUTUBE_API_KEY 正確，或明日再試。"
                )
            resp.raise_for_status()
            data = resp.json()

            for item in data.get("items", []):
                vid_id = item.get("id", {}).get("videoId", "")
                if not vid_id or vid_id in seen_ids:
                    continue
                seen_ids.add(vid_id)

                snippet = item.get("snippet", {})
                title   = snippet.get("title", "").strip()
                summary = snippet.get("description", "")[:200].strip()
                pub_at  = snippet.get("publishedAt", "")[:10]  # YYYY-MM-DD
                url     = f"https://www.youtube.com/watch?v={vid_id}"
                source  = f"YouTube / {snippet.get('channelTitle', '')}"

                if not title:
                    continue

                articles.append(NewsArticle(
                    title=title,
                    summary=summary or title,
                    url=url,
                    source=source,
                    published=pub_at,
                    keywords_found=find_keywords(title + " " + summary),
                ))

            time.sleep(0.5)  # 避免超出速率限制

        except RuntimeError:
            raise  # Fail Fast — 重新拋出讓 scrape_all 捕獲
        except Exception as e:
            print(f"[scraper] YouTube 搜尋「{term}」失敗: {e}")

    print(f"[scraper] YouTube: 取得 {len(articles)} 則影片")
    return articles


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
    Run Perplexity AI, Google News RSS, PTT, Dcard, and YouTube **in parallel**,
    then merge and deduplicate the combined results.

    If PERPLEXITY_API_KEY is not set, only RSS + PTT + Dcard + YouTube are used.
    If YOUTUBE_API_KEY is not set, YouTube is silently skipped.
    """
    import concurrent.futures

    api_key  = _load_api_key()
    keywords = get_keywords()
    futures_map: dict[str, concurrent.futures.Future] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        if api_key:
            print("[scraper] Launching Perplexity + RSS + PTT + Dcard + YouTube in parallel...")
            futures_map["perplexity"] = pool.submit(scrape_perplexity, api_key)
        else:
            print("[scraper] PERPLEXITY_API_KEY not set → RSS + PTT + Dcard + YouTube only")
        futures_map["rss"]     = pool.submit(scrape_rss_all)
        futures_map["ptt"]     = pool.submit(scrape_ptt,     keywords)
        futures_map["dcard"]   = pool.submit(scrape_dcard,   keywords)
        futures_map["youtube"] = pool.submit(scrape_youtube, keywords)

    perplexity_articles: list[NewsArticle] = []
    rss_articles:        list[NewsArticle] = []
    ptt_articles:        list[NewsArticle] = []
    dcard_articles:      list[NewsArticle] = []
    youtube_articles:    list[NewsArticle] = []

    if "perplexity" in futures_map:
        try:
            perplexity_articles = futures_map["perplexity"].result()
        except Exception as e:
            print(f"[scraper] Perplexity thread failed: {e}")
    try:
        rss_articles = futures_map["rss"].result()
    except Exception as e:
        print(f"[scraper] RSS thread failed: {e}")
    try:
        ptt_articles = futures_map["ptt"].result()
    except Exception as e:
        print(f"[scraper] PTT thread failed: {e}")
    try:
        dcard_articles = futures_map["dcard"].result()
    except Exception as e:
        print(f"[scraper] Dcard thread failed: {e}")
    try:
        youtube_articles = futures_map["youtube"].result()
    except RuntimeError as e:
        # Fail Fast: YouTube key invalid or quota exceeded — surface clearly
        print(f"[scraper] ⚠️  YouTube Fail Fast: {e}")
    except Exception as e:
        print(f"[scraper] YouTube thread failed: {e}")

    print(
        f"[scraper] Perplexity: {len(perplexity_articles)} 則　"
        f"RSS: {len(rss_articles)} 則　"
        f"PTT: {len(ptt_articles)} 則　"
        f"Dcard: {len(dcard_articles)} 則　"
        f"YouTube: {len(youtube_articles)} 則　→ 合併去重中..."
    )

    # Perplexity first so AI-searched data wins on title collision
    combined = perplexity_articles + rss_articles + ptt_articles + dcard_articles + youtube_articles
    unique = deduplicate(combined)
    print(f"[scraper] 去重後剩 {len(unique)} 則")
    return unique
