"""
Entry point: scrape → filter today → cross-run dedup → analyze → report.
Each run saves articles to runs/YYYY-MM-DD_HHMMSS.json and
the report to reports/YYYY-MM-DD_HHMMSS_report.md.
"""
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

from scraper import scrape_all, filter_today, NewsArticle
from reporter import generate_report

# 優先使用混合式分析引擎（方案三：BERT + 規則），
# 檔案不存在時退回純規則式（方案一）。
try:
    from analyzer_hybrid import batch_analyze
except ImportError:
    from analyzer import batch_analyze

# 實體提取（Claude Haiku）：失敗時靜默降級
try:
    from entity_extractor import extract_entities
    _ENTITY_EXTRACTOR_OK = True
except ImportError:
    _ENTITY_EXTRACTOR_OK = False

# 社群爬梳（Playwright）：未安裝時靜默略過
try:
    from social_scraper import scrape_social
    _SOCIAL_SCRAPER_OK = True
except ImportError:
    _SOCIAL_SCRAPER_OK = False

RUNS_DIR = Path(__file__).parent / "runs"
REPORTS_DIR = Path(__file__).parent / "reports"


def load_previous_48h() -> tuple[dict[str, dict], dict[str, dict]]:
    """Return articles from all runs within the past 48 hours.
    Returns (url_map, title_map) for fast duplicate lookup."""
    cutoff = datetime.now() - timedelta(hours=48)
    url_map: dict[str, dict] = {}
    title_map: dict[str, dict] = {}
    if not RUNS_DIR.exists():
        return url_map, title_map
    for f in sorted(RUNS_DIR.glob("*.json")):
        if "_meta" in f.name:
            continue
        try:
            file_dt = datetime.strptime(f.stem, "%Y-%m-%d_%H%M%S")
        except ValueError:
            continue
        if file_dt < cutoff:
            continue
        for art in json.loads(f.read_text(encoding="utf-8")):
            url = art.get("url", "").strip().rstrip("/")
            if url:
                url_map[url] = art
            title_key = re.sub(r"[\s\W]", "", art.get("title", ""))[:30].lower()
            if title_key:
                title_map[title_key] = art
    return url_map, title_map


def save_meta(timestamp: str, new_count: int, updated_count: int,
              pos: int, neu: int, neg: int) -> None:
    RUNS_DIR.mkdir(exist_ok=True)
    dt = datetime.strptime(timestamp, "%Y-%m-%d_%H%M%S")
    meta = {
        "timestamp": timestamp,
        "datetime": dt.strftime("%Y-%m-%d %H:%M:%S"),
        "date": dt.strftime("%Y-%m-%d"),
        "new_count": new_count,
        "updated_count": updated_count,
        "pos": pos,
        "neu": neu,
        "neg": neg,
        "total": pos + neu + neg,
    }
    path = RUNS_DIR / f"{timestamp}_meta.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def save_run(articles: list[NewsArticle], timestamp: str) -> Path:
    RUNS_DIR.mkdir(exist_ok=True)
    path = RUNS_DIR / f"{timestamp}.json"
    data = [
        {
            "title":         a.title,
            "summary":       a.summary,
            "url":           a.url,
            "source":        a.source,
            "published":     a.published,
            "keywords_found": a.keywords_found,
            "source_type":   getattr(a, "source_type", "news"),
        }
        for a in articles
    ]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def cross_run_dedup(
    articles: list[NewsArticle],
    url_map: dict[str, dict],
    title_map: dict[str, dict],
) -> list[NewsArticle]:
    """
    Remove articles already seen in the past 48 hours.
    - Same URL + same content → skip
    - Same URL + different summary → mark is_updated=True and keep
    - Same/similar title (different URL) → skip
    """
    result = []
    for a in articles:
        url_key = a.url.strip().rstrip("/")
        title_key = re.sub(r"[\s\W]", "", a.title)[:30].lower()

        if url_key and url_key in url_map:
            prev_summary = url_map[url_key].get("summary", "")
            if prev_summary and a.summary and prev_summary[:80] != a.summary[:80]:
                a.is_updated = True
                a.previous_summary = prev_summary
                result.append(a)
            # else: same URL same content → skip
        elif title_key and title_key in title_map:
            pass  # same/similar title seen before → skip
        else:
            result.append(a)
    return result


def main():
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    timestamp = now.strftime("%Y-%m-%d_%H%M%S")

    print("=" * 50)
    print("  環境政策輿情日報系統")
    print("=" * 50)

    # ── 1. Scrape 新聞 ────────────────────────────────────────────────────────
    print("\n[1/6] 爬取新聞中...")
    articles = scrape_all()

    if not articles:
        print("[!] 未取得任何新聞，請確認網路連線或調整關鍵字。")
        sys.exit(1)

    # ── 2. Filter to today only ───────────────────────────────────────────────
    print(f"\n[2/6] 過濾今日（{today}）新聞...")
    articles = filter_today(articles)

    if not articles:
        print("[!] 今日無新聞，可能尚無最新報導。")
        sys.exit(0)

    # ── 3. 實體提取（Claude Haiku） ───────────────────────────────────────────
    print(f"\n[3/6] 實體提取（關鍵人物 & 政策焦點）...")
    entities = None
    if _ENTITY_EXTRACTOR_OK:
        entities = extract_entities(articles)
        if entities.is_empty():
            print("      未提取到實體，社群爬梳將使用預設關鍵字")
    else:
        print("      entity_extractor 不可用（套件未安裝），略過")

    # ── 4. 社群爬梳（Playwright） ─────────────────────────────────────────────
    print(f"\n[4/6] 社群爬梳（Facebook + Threads）...")
    social_articles: list[NewsArticle] = []
    if _SOCIAL_SCRAPER_OK:
        from scraper import get_keywords
        social_articles = scrape_social(
            keywords=get_keywords(),
            persons=entities.persons if entities else [],
            policy_focuses=entities.policy_focuses if entities else [],
        )
        print(f"      取得 {len(social_articles)} 則社群貼文")
    else:
        print("      social_scraper 不可用（playwright 未安裝），略過")
        print("      安裝指令：pip install playwright && playwright install chromium")

    # ── 5. 合併、Save & cross-run dedup ──────────────────────────────────────
    print(f"\n[5/6] 跨次比對去重（48 小時範圍）...")
    all_articles = articles + social_articles
    url_map, title_map = load_previous_48h()
    print(f"      過去 48 小時已收錄：{len(url_map)} 則（URL）、{len(title_map)} 則（標題）")

    new_articles = cross_run_dedup(all_articles, url_map, title_map)
    updated = sum(1 for a in new_articles if a.is_updated)
    brand_new = len(new_articles) - updated
    social_new = sum(1 for a in new_articles if getattr(a, "source_type", "news") == "social")
    print(
        f"      本次新增：{brand_new} 則（含社群 {social_new} 則）　"
        f"更新：{updated} 則　重複略過：{len(all_articles) - len(new_articles)} 則"
    )

    run_path = save_run(all_articles, timestamp)
    print(f"      原始資料已存 → {run_path.name}")

    if not new_articles:
        print("[!] 本次無新增或更新新聞。")
        sys.exit(0)

    # ── 6. Analyze & report ───────────────────────────────────────────────────
    print(f"\n[6/6] 分析 {len(new_articles)} 則（新聞＋社群）並產生報告...")
    analyzed = batch_analyze(new_articles)

    pos = sum(1 for _, s in analyzed if s.label == "正向")
    neu = sum(1 for _, s in analyzed if s.label == "中立")
    neg = sum(1 for _, s in analyzed if s.label == "負向")
    print(f"      正向: {pos}  中立: {neu}  負向: {neg}")

    REPORTS_DIR.mkdir(exist_ok=True)
    report_path = REPORTS_DIR / f"{timestamp}_report.md"
    generate_report(analyzed, report_path)
    save_meta(timestamp, brand_new, updated, pos, neu, neg)

    print(f"\n完成！報告已存 → reports/{report_path.name}")


if __name__ == "__main__":
    main()
