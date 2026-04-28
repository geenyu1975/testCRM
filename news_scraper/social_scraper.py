"""
Playwright-based 社群爬梳模組：Facebook 公開粉絲頁 + Threads 搜尋。

安裝需求：
    pip install playwright
    playwright install chromium

設計原則：
- headless=True（正式環境）
- 隨機延遲 1-3 秒，避免平台偵測
- 輪換 User-Agent，模擬真實瀏覽器
- 每個搜尋詞最多 5-10 則高互動貼文
- 失敗時優雅降級，不中斷主流程
"""

import asyncio
import random
import re
import sys
import time
import urllib.parse
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from scraper import NewsArticle


# ── 常數 ──────────────────────────────────────────────────────────────────────

# 輪換 User-Agent 池（Chrome / Edge / Firefox，模擬真實使用者）
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.2420.81",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
]

# Facebook 備援固定頁面（當無法從新聞提取到任何實體時使用）
FACEBOOK_FALLBACK_PAGES = [
    {"slug": "moenv",     "label": "環境部"},
    {"slug": "taipeiepa", "label": "北市環保局"},
]

# 每個搜尋詞最多抓取貼文數
MAX_POSTS_PER_TERM = 8

# 反偵測腳本：覆蓋 navigator.webdriver 與指紋特徵
_STEALTH_JS = """\
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-TW', 'zh', 'en-US', 'en']});
window.chrome = {runtime: {}, loadTimes: () => {}, csi: () => {}, app: {}};
"""


# ── 輔助函式 ──────────────────────────────────────────────────────────────────

def _check_playwright() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


def _random_delay(lo: float = 1.0, hi: float = 3.0) -> None:
    """隨機延遲：模擬真人操作節奏，降低被平台判定為爬蟲的機率。"""
    time.sleep(random.uniform(lo, hi))


def _pick_ua() -> str:
    return random.choice(_USER_AGENTS)


def _run_async(coro):
    """
    在同步環境（含執行緒 worker）中安全執行 async coroutine。
    明確建立新 event loop，避免「no running event loop」錯誤。
    """
    if sys.platform == "win32":
        # Windows 上 Playwright 需要 ProactorEventLoop
        loop = asyncio.ProactorEventLoop()
    else:
        loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()
        asyncio.set_event_loop(None)


# ── Playwright Context 建立 ───────────────────────────────────────────────────

async def _new_browser_context(p, headless: bool):
    """建立帶反偵測設定的 browser + context。"""
    browser = await p.chromium.launch(
        headless=headless,
        args=[
            "--no-sandbox",
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--disable-dev-shm-usage",
            "--disable-extensions",
        ],
    )
    context = await browser.new_context(
        user_agent=_pick_ua(),
        locale="zh-TW",
        timezone_id="Asia/Taipei",
        viewport={
            "width":  random.choice([1280, 1366, 1440, 1920]),
            "height": random.choice([768, 800, 900, 1080]),
        },
        extra_http_headers={"Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7"},
    )
    return browser, context


# ── Facebook Scraper ──────────────────────────────────────────────────────────

_FB_POST_EXTRACT_JS = """
    () => {
        const texts = [];
        const selectors = [
            '[data-ad-preview="message"]',
            'div[dir="auto"][class*="x193iq5w"]',
            'div[class*="xdj266r"][dir="auto"]',
            '.userContent',
            'div[data-testid="post_message"]',
        ];
        for (const sel of selectors) {
            const els = document.querySelectorAll(sel);
            if (els.length > 0) {
                els.forEach(el => {
                    const text = el.innerText?.trim() || '';
                    if (text.length > 20) texts.push(text);
                });
                if (texts.length > 0) break;
            }
        }
        return texts.slice(0, 15);
    }
"""


async def _dismiss_fb_popups(page) -> None:
    """嘗試關閉 Facebook 彈出視窗（Cookie banner / 登入提示）。"""
    for dismiss_sel in [
        "[aria-label='關閉']",
        "[aria-label='Close']",
        "div[role='dialog'] button[type='submit']",
    ]:
        try:
            btn = page.locator(dismiss_sel).first
            if await btn.count() > 0:
                await btn.click()
                await asyncio.sleep(0.5)
        except Exception:
            pass


async def _scrape_fb_entity_async(
    page, entity: str, keywords: list[str]
) -> list[dict]:
    """
    依人物姓名或環保團體名稱，搜尋 Facebook 站內最新公開貼文。
    使用 Facebook 搜尋貼文頁（/search/posts/?q=...），不依賴固定粉絲頁 slug。
    """
    encoded = urllib.parse.quote(entity)
    url = f"https://www.facebook.com/search/posts/?q={encoded}"
    posts = []

    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await asyncio.sleep(random.uniform(2.0, 3.5))
        await _dismiss_fb_popups(page)

        for _ in range(3):
            await page.evaluate("window.scrollBy(0, window.innerHeight * 0.8)")
            await asyncio.sleep(random.uniform(0.8, 1.5))

        raw_texts: list[str] = await page.evaluate(_FB_POST_EXTRACT_JS)

        matched = 0
        filter_kws = keywords + [entity]
        for text in raw_texts:
            if not any(kw in text for kw in filter_kws):
                continue
            kw_found = [kw for kw in keywords if kw in text] or [entity]
            posts.append({
                "title":          text[:30].replace("\n", " ").strip(),
                "summary":        text[:200].replace("\n", " ").strip(),
                "source":         f"Facebook/{entity}",
                "published":      datetime.now().strftime("%Y-%m-%d"),
                "url":            url,
                "keywords_found": kw_found,
                "source_type":    "social",
            })
            matched += 1
            if matched >= MAX_POSTS_PER_TERM:
                break

        print(f"[social_scraper] FB 搜尋「{entity}」: 取得 {matched} 則")

    except Exception as e:
        print(f"[social_scraper] FB 搜尋「{entity}」失敗: {type(e).__name__}: {e}")

    return posts


async def _scrape_fb_fallback_async(
    page, slug: str, label: str, keywords: list[str]
) -> list[dict]:
    """備援：直接抓取固定粉絲頁（當 persons 為空時使用）。"""
    url = f"https://www.facebook.com/{slug}/"
    posts = []
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        await asyncio.sleep(random.uniform(2.0, 3.0))
        await _dismiss_fb_popups(page)
        for _ in range(2):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await asyncio.sleep(1.0)
        raw_texts: list[str] = await page.evaluate(_FB_POST_EXTRACT_JS)
        for text in raw_texts:
            if not any(kw in text for kw in keywords):
                continue
            kw_found = [kw for kw in keywords if kw in text]
            posts.append({
                "title":          text[:30].replace("\n", " ").strip(),
                "summary":        text[:200].replace("\n", " ").strip(),
                "source":         f"Facebook/{label}",
                "published":      datetime.now().strftime("%Y-%m-%d"),
                "url":            url,
                "keywords_found": kw_found,
                "source_type":    "social",
            })
            if len(posts) >= MAX_POSTS_PER_TERM:
                break
        print(f"[social_scraper] FB/{label}（備援）: 取得 {len(posts)} 則")
    except Exception as e:
        print(f"[social_scraper] FB/{label} 備援失敗: {type(e).__name__}: {e}")
    return posts


async def _scrape_facebook_async(
    keywords: list[str],
    persons: list[str],
    policy_focuses: list[str],
    headless: bool,
) -> list[dict]:
    """
    依提取的人物/環保團體名稱 + 政策焦點，動態搜尋 Facebook 站內貼文。
    搜尋詞 = persons + policy_focuses，最多 10 個，與 Threads 邏輯一致。
    若無任何實體，退回備援固定粉絲頁。
    """
    from playwright.async_api import async_playwright

    # 搜尋詞 = persons + policy_focuses，最多 10 個
    search_terms: list[str] = []
    for entity in persons:
        if entity not in search_terms:
            search_terms.append(entity)
    for focus in policy_focuses:
        if focus not in search_terms:
            search_terms.append(focus)
    search_terms = search_terms[:10]

    results = []
    async with async_playwright() as p:
        browser, context = await _new_browser_context(p, headless)
        page = await context.new_page()
        await page.add_init_script(_STEALTH_JS)

        if search_terms:
            for term in search_terms:
                term_posts = await _scrape_fb_entity_async(page, term, keywords)
                results.extend(term_posts)
                await asyncio.sleep(random.uniform(2.0, 4.0))
        else:
            print("[social_scraper] FB: 無實體資料，使用備援固定頁面")
            for fb_page in FACEBOOK_FALLBACK_PAGES:
                fallback_posts = await _scrape_fb_fallback_async(
                    page, fb_page["slug"], fb_page["label"], keywords
                )
                results.extend(fallback_posts)
                await asyncio.sleep(random.uniform(2.0, 4.0))

        await browser.close()
    return results


# ── Threads Scraper ───────────────────────────────────────────────────────────

async def _scrape_threads_async(
    keywords: list[str],
    persons: list[str],
    policy_focuses: list[str],
    headless: bool,
) -> list[dict]:
    from playwright.async_api import async_playwright

    # 搜尋詞 = 人物/環保團體名稱 + 政策焦點短語，最多 10 個
    # 若兩者皆空，退回預設關鍵字（環境部、碳費）確保不空手而歸
    search_terms: list[str] = []
    for entity in persons:
        if entity not in search_terms:
            search_terms.append(entity)
    for focus in policy_focuses:
        if focus not in search_terms:
            search_terms.append(focus)
    if not search_terms:
        search_terms = ["環境部", "碳費", "空污"]  # 最後備援
    search_terms = search_terms[:10]

    results = []
    seen_urls: set[str] = set()

    async with async_playwright() as p:
        browser, context = await _new_browser_context(p, headless)
        page = await context.new_page()
        await page.add_init_script(_STEALTH_JS)

        for term in search_terms[:10]:   # 最多 10 個搜尋詞
            encoded_term = urllib.parse.quote(term)
            url = f"https://www.threads.net/search/?q={encoded_term}&serp_type=default"
            print(f"[social_scraper] Threads 搜尋「{term}」...")

            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                await asyncio.sleep(random.uniform(2.5, 4.0))

                # 滾動以觸發懶載內容
                for _ in range(2):
                    await page.evaluate("window.scrollBy(0, window.innerHeight)")
                    await asyncio.sleep(random.uniform(1.0, 2.0))

                # 使用 JS 提取貼文：相容多版本 Threads DOM
                posts_data: list[dict] = await page.evaluate("""
                    () => {
                        const results = [];
                        const containers = document.querySelectorAll(
                            'article, [data-pressable-container="true"]'
                        );
                        containers.forEach(container => {
                            // 彙整所有文字節點
                            let fullText = '';
                            const textEls = container.querySelectorAll(
                                'span[dir="auto"], div[dir="auto"], h1, h2'
                            );
                            textEls.forEach(el => {
                                const t = el.innerText?.trim();
                                if (t && t.length > 3) fullText += t + ' ';
                            });
                            fullText = fullText.trim();
                            if (!fullText || fullText.length < 15) return;

                            // 貼文永久連結
                            const link = container.querySelector('a[href*="/post/"]');
                            const href = link ? link.href : '';

                            // 時間戳記
                            const timeEl = container.querySelector('time');
                            const pubTime = timeEl
                                ? (timeEl.getAttribute('datetime') || timeEl.innerText || '')
                                : '';

                            results.push({ text: fullText, href, pubTime });
                        });
                        return results.slice(0, 12);
                    }
                """)

                term_count = 0
                for post in posts_data:
                    text = post.get("text", "").strip()
                    if not text or len(text) < 15:
                        continue

                    # 關鍵字過濾：需包含任一追蹤關鍵字
                    all_kws = keywords + [term]
                    if not any(kw in text for kw in all_kws):
                        continue

                    href = post.get("href", "") or url
                    if href in seen_urls:
                        continue
                    seen_urls.add(href)

                    pub_raw = post.get("pubTime", "")
                    published = (
                        pub_raw[:10]
                        if pub_raw and len(pub_raw) >= 10
                        else datetime.now().strftime("%Y-%m-%d")
                    )
                    kw_found = [kw for kw in keywords if kw in text] or [term]

                    results.append({
                        "title":          text[:30].replace("\n", " ").strip(),
                        "summary":        text[:200].replace("\n", " ").strip(),
                        "source":         "Threads",
                        "published":      published,
                        "url":            href,
                        "keywords_found": kw_found,
                        "source_type":    "social",
                    })
                    term_count += 1
                    if term_count >= MAX_POSTS_PER_TERM:
                        break

                print(f"           → 取得 {term_count} 則")

            except Exception as e:
                print(f"[social_scraper] Threads「{term}」失敗: {type(e).__name__}: {e}")

            await asyncio.sleep(random.uniform(1.5, 2.5))

        await browser.close()
    return results


# ── 公開同步介面 ──────────────────────────────────────────────────────────────

def scrape_social(
    keywords: list[str],
    persons: list[str] | None = None,
    policy_focuses: list[str] | None = None,
    headless: bool = True,
) -> list["NewsArticle"]:
    """
    爬取 Facebook 公開粉絲頁 + Threads 搜尋結果，回傳 list[NewsArticle]。

    Parameters
    ----------
    keywords       : config.json 關鍵字（用於貼文過濾）
    persons        : entity_extractor 提取的人物（可選，用於精準追蹤）
    policy_focuses : entity_extractor 提取的政策焦點（可選）
    headless       : 是否使用無頭模式（建議 True）

    Returns
    -------
    list[NewsArticle]，source_type='social'，可直接進入分析管線。
    """
    if not _check_playwright():
        print("[social_scraper] playwright 未安裝，略過社群爬梳")
        print("                 安裝指令：pip install playwright && playwright install chromium")
        return []

    from scraper import NewsArticle

    persons        = persons or []
    policy_focuses = policy_focuses or []

    if persons or policy_focuses:
        print(f"[social_scraper] 實體追蹤 — 人物：{persons}；政策焦點：{policy_focuses}")
    else:
        print("[social_scraper] 無實體資料，使用預設關鍵字追蹤")

    fb_raw:      list[dict] = []
    threads_raw: list[dict] = []

    # ── Facebook ──────────────────────────────────────────────────────────────
    try:
        print("[social_scraper] Facebook 爬梳中...")
        fb_raw = _run_async(_scrape_facebook_async(keywords, persons, policy_focuses, headless))
    except Exception as e:
        print(f"[social_scraper] Facebook 整體失敗: {e}")

    # ── Threads ───────────────────────────────────────────────────────────────
    try:
        print("[social_scraper] Threads 爬梳中...")
        threads_raw = _run_async(
            _scrape_threads_async(keywords, persons, policy_focuses, headless)
        )
    except Exception as e:
        print(f"[social_scraper] Threads 整體失敗: {e}")

    # ── 包裝為 NewsArticle ────────────────────────────────────────────────────
    articles: list[NewsArticle] = []
    for raw in fb_raw + threads_raw:
        articles.append(NewsArticle(
            title=raw["title"],
            summary=raw["summary"],
            url=raw["url"],
            source=raw["source"],
            published=raw["published"],
            keywords_found=raw.get("keywords_found", []),
            source_type="social",
        ))

    print(
        f"[social_scraper] 完成：FB {len(fb_raw)} 則 + "
        f"Threads {len(threads_raw)} 則 = 共 {len(articles)} 則社群貼文"
    )
    return articles
