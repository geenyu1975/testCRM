"""
Entry point: scrape → filter today → cross-run dedup → analyze → report.
Each run saves articles to runs/YYYY-MM-DD_HHMMSS.json and
the report to reports/YYYY-MM-DD_HHMMSS_report.md.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

from scraper import scrape_all, filter_today, NewsArticle
from reporter import generate_report

# 優先使用混合式分析引擎（方案三：BERT + 規則），
# 檔案不存在時退回純規則式（方案一）。
try:
    from analyzer_hybrid import batch_analyze
except ImportError:
    from analyzer import batch_analyze

RUNS_DIR = Path(__file__).parent / "runs"
REPORTS_DIR = Path(__file__).parent / "reports"


def load_today_previous(today: str) -> dict[str, dict]:
    """Return all articles from today's earlier runs, keyed by normalised URL."""
    seen: dict[str, dict] = {}
    if not RUNS_DIR.exists():
        return seen
    for f in sorted(RUNS_DIR.glob(f"{today}_*.json")):
        if "_meta" in f.name:
            continue
        for art in json.loads(f.read_text(encoding="utf-8")):
            url = art.get("url", "").strip().rstrip("/")
            if url:
                seen[url] = art
    return seen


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
            "title": a.title,
            "summary": a.summary,
            "url": a.url,
            "source": a.source,
            "published": a.published,
            "keywords_found": a.keywords_found,
        }
        for a in articles
    ]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def cross_run_dedup(
    articles: list[NewsArticle], previous: dict[str, dict]
) -> list[NewsArticle]:
    """
    Remove articles identical to a previous run's article.
    If same URL but summary differs → mark is_updated=True and keep.
    """
    result = []
    for a in articles:
        url_key = a.url.strip().rstrip("/")
        if url_key and url_key in previous:
            prev_summary = previous[url_key].get("summary", "")
            # Compare first 80 chars to detect meaningful content change
            if prev_summary and a.summary and prev_summary[:80] != a.summary[:80]:
                a.is_updated = True
                a.previous_summary = prev_summary
                result.append(a)
            # else: same article seen before → skip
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

    # ── 1. Scrape ─────────────────────────────────────────────────────────────
    print("\n[1/4] 爬取新聞中...")
    articles = scrape_all()

    if not articles:
        print("[!] 未取得任何新聞，請確認網路連線或調整關鍵字。")
        sys.exit(1)

    # ── 2. Filter to today only ───────────────────────────────────────────────
    print(f"\n[2/4] 過濾今日（{today}）新聞...")
    articles = filter_today(articles)

    if not articles:
        print("[!] 今日無新聞，可能尚無最新報導。")
        sys.exit(0)

    # ── 3. Save this run & cross-run dedup ────────────────────────────────────
    print(f"\n[3/4] 跨次比對去重...")
    previous = load_today_previous(today)
    print(f"      今日先前已收錄：{len(previous)} 則（來自歷史爬梳）")

    new_articles = cross_run_dedup(articles, previous)
    updated = sum(1 for a in new_articles if a.is_updated)
    brand_new = len(new_articles) - updated
    print(f"      本次新增：{brand_new} 則　更新：{updated} 則　重複略過：{len(articles) - len(new_articles)} 則")

    run_path = save_run(articles, timestamp)
    print(f"      原始資料已存 → {run_path.name}")

    if not new_articles:
        print("[!] 本次無新增或更新新聞。")
        sys.exit(0)

    # ── 4. Analyze & report ───────────────────────────────────────────────────
    print(f"\n[4/4] 分析 {len(new_articles)} 則新聞並產生報告...")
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
