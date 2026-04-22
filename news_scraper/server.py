"""
FastAPI backend for 環境政策輿情分析系統.
Usage: python server.py   (then open http://localhost:8000)
"""
import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).parent
RUNS_DIR = BASE_DIR / "runs"
REPORTS_DIR = BASE_DIR / "reports"
STATIC_DIR = BASE_DIR / "static"
CONFIG_PATH = BASE_DIR / "config.json"


class KeywordsBody(BaseModel):
    keywords: list[str]

sys.path.insert(0, str(BASE_DIR))

app = FastAPI(title="環境政策輿情分析系統")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_scrape_lock = asyncio.Lock()


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


# ── Status ────────────────────────────────────────────────────────────────────

@app.get("/api/status")
async def status():
    last_run = None
    if RUNS_DIR.exists():
        meta_files = sorted(RUNS_DIR.glob("*_meta.json"), reverse=True)
        if meta_files:
            try:
                meta = json.loads(meta_files[0].read_text(encoding="utf-8"))
                last_run = meta.get("datetime")
            except Exception:
                pass
    # 回傳分析器模式（不觸發 BERT 載入）
    try:
        from analyzer_hybrid import get_analyzer_mode
        analyzer_mode = get_analyzer_mode()
    except ImportError:
        analyzer_mode = "rule"
    tz_taipei = timezone(timedelta(hours=8))
    server_date = datetime.now(tz_taipei).strftime("%Y-%m-%d")
    return {"last_run": last_run, "busy": _scrape_lock.locked(), "analyzer_mode": analyzer_mode, "server_date": server_date}


# ── Scrape (SSE) ──────────────────────────────────────────────────────────────

@app.get("/api/scrape")
async def scrape_sse():
    async def event_stream():
        if _scrape_lock.locked():
            yield "data: [!] 已有爬梳任務執行中，請稍後再試。\n\n"
            yield "data: __DONE__\n\n"
            return

        async with _scrape_lock:
            env = {
                **os.environ,
                "PYTHONIOENCODING": "utf-8",
                "PYTHONUTF8": "1",
            }
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(BASE_DIR / "main.py"),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(BASE_DIR),
                env=env,
            )
            async for line in proc.stdout:
                text = line.decode("utf-8", errors="replace").rstrip()
                if text:
                    yield f"data: {text}\n\n"
            await proc.wait()
            if proc.returncode == 0:
                yield "data: __DONE__\n\n"
            else:
                yield f"data: [!] 執行結束（exit {proc.returncode}）\n\n"
                yield "data: __DONE__\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Keywords ─────────────────────────────────────────────────────────────────

@app.get("/api/keywords")
async def get_keywords_api():
    from scraper import get_keywords
    return {"keywords": get_keywords()}


@app.put("/api/keywords")
async def set_keywords_api(body: KeywordsBody):
    keywords = [k.strip() for k in body.keywords if k.strip()]
    if not keywords:
        raise HTTPException(400, "關鍵字不得為空")
    cfg = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    cfg["keywords"] = keywords
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"keywords": keywords}


# ── Reports list ──────────────────────────────────────────────────────────────

@app.get("/api/reports")
async def list_reports():
    if not RUNS_DIR.exists():
        return []
    result = []
    for f in sorted(RUNS_DIR.glob("*_meta.json"), reverse=True):
        try:
            result.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return result


@app.get("/api/reports/{timestamp}")
async def get_report(timestamp: str):
    if not re.match(r"^\d{4}-\d{2}-\d{2}_\d{6}$", timestamp):
        raise HTTPException(400, "格式錯誤")
    path = REPORTS_DIR / f"{timestamp}_report.md"
    if not path.exists():
        raise HTTPException(404, "報告不存在")
    return {"content": path.read_text(encoding="utf-8")}


# ── Period overview ───────────────────────────────────────────────────────────

@app.get("/api/overview")
async def get_overview(
    start: str = Query(..., description="起始日期 YYYY-MM-DD"),
    end:   str = Query(..., description="結束日期 YYYY-MM-DD"),
):
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", start) or \
       not re.match(r"^\d{4}-\d{2}-\d{2}$", end):
        raise HTTPException(400, "日期格式錯誤（YYYY-MM-DD）")

    try:
        start_date = datetime.strptime(start, "%Y-%m-%d").date()
        end_date   = datetime.strptime(end,   "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, "無效日期")

    if start_date > end_date:
        raise HTTPException(400, "起始日期不能晚於結束日期")

    if not RUNS_DIR.exists():
        return {"status": "no_data"}

    # Collect all article run files within date range
    run_files = []
    cur = start_date
    while cur <= end_date:
        date_str = cur.strftime("%Y-%m-%d")
        run_files += [
            f for f in sorted(RUNS_DIR.glob(f"{date_str}_*.json"))
            if "_meta" not in f.name
        ]
        cur += timedelta(days=1)

    if not run_files:
        return {"status": "no_data"}

    # Merge: later runs overwrite earlier ones on same URL
    seen_urls: dict[str, dict] = {}
    seen_titles: set[str] = set()
    for f in run_files:
        for art in json.loads(f.read_text(encoding="utf-8")):
            url = art.get("url", "").strip().rstrip("/")
            title_key = re.sub(r"[\s\W]", "", art.get("title", ""))[:30].lower()
            if url:
                seen_urls[url] = art
            elif title_key and title_key not in seen_titles:
                seen_urls[f"__t_{title_key}"] = art
            if title_key:
                seen_titles.add(title_key)

    articles = list(seen_urls.values())
    if not articles:
        return {"status": "no_data"}

    period_label = start if start == end else f"{start} ～ {end}"

    from scraper import NewsArticle
    try:
        from analyzer_hybrid import batch_analyze
    except ImportError:
        from analyzer import batch_analyze
    from reporter import _thermometer_bar, _top_negative_summary, _sentiment_icon

    news_objs = [
        NewsArticle(
            title=a.get("title", ""),
            summary=a.get("summary", ""),
            url=a.get("url", ""),
            source=a.get("source", ""),
            published=a.get("published", ""),
            keywords_found=a.get("keywords_found", []),
        )
        for a in articles
    ]

    analyzed = batch_analyze(news_objs)
    pos_arts = [(a, s) for a, s in analyzed if s.label == "正向"]
    neu_arts = [(a, s) for a, s in analyzed if s.label == "中立"]
    neg_arts = [(a, s) for a, s in analyzed if s.label == "負向"]

    thermometer = _thermometer_bar(len(pos_arts), len(neu_arts), len(neg_arts))
    top_neg = _top_negative_summary(neg_arts)

    def render_section(title, arts):
        lines = [f"### {title}（{len(arts)} 則）", ""]
        if not arts:
            return lines + ["（本日無相關報導）", ""]
        for article, sentiment in arts:
            icon = _sentiment_icon(sentiment.label)
            lines += [f"#### {icon} {article.title}", ""]
            lines += [f"- **來源**：{article.source}"]
            lines += [f"- **時間**：{article.published}"]
            lines += [f"- **關鍵字**：{', '.join(article.keywords_found)}"]
            if sentiment.pos_hits or sentiment.neg_hits:
                hits = []
                if sentiment.pos_hits:
                    hits.append(f"正向詞：{', '.join(sentiment.pos_hits[:3])}")
                if sentiment.neg_hits:
                    hits.append(f"負向詞：{', '.join(sentiment.neg_hits[:3])}")
                lines += [f"- **情緒線索**：{' ｜ '.join(hits)}"]
            lines += [f"- **連結**：[閱讀全文]({article.url})"]
            if article.summary:
                lines += ["", f"> {article.summary[:150]}..."]
            lines += [""]
        return lines

    content_lines = [
        f"# 📰 定期輿情總覽：{period_label}",
        "",
        f"> 合併 **{len(run_files)}** 次爬梳，共 **{len(articles)}** 則新聞",
        "",
        "---",
        "",
        "## 🌡️ 輿情溫度計",
        "",
        thermometer,
        "",
        "### 🔍 重點摘要：負評前三名",
        "",
        top_neg,
        "---",
        "",
        "## 📋 新聞列表",
        "",
        *render_section("🔴 負向報導", neg_arts),
        *render_section("🟢 正向報導", pos_arts),
        *render_section("⬜ 中立報導", neu_arts),
    ]

    return {"status": "ok", "content": "\n".join(content_lines), "total": len(articles)}


# ── Articles list (for report selection) ─────────────────────────────────────

@app.get("/api/articles")
async def get_articles(
    start: str = Query(..., description="起始日期 YYYY-MM-DD"),
    end:   str = Query(..., description="結束日期 YYYY-MM-DD"),
):
    """回傳日期範圍內的去重文章清單，供前端勾選後再產生報告。"""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", start) or \
       not re.match(r"^\d{4}-\d{2}-\d{2}$", end):
        raise HTTPException(400, "日期格式錯誤")
    try:
        start_date = datetime.strptime(start, "%Y-%m-%d").date()
        end_date   = datetime.strptime(end,   "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, "無效日期")
    if not RUNS_DIR.exists():
        return []
    news_objs, _ = _load_articles_for_range(start_date, end_date)
    return [
        {
            "idx":            i,
            "title":          a.title,
            "source":         a.source,
            "published":      a.published,
            "url":            a.url,
            "keywords_found": a.keywords_found,
        }
        for i, a in enumerate(news_objs)
    ]


# ── MOENV-style report (SSE) ─────────────────────────────────────────────────

def _load_articles_for_range(start_date, end_date) -> tuple[list, str]:
    """共用：讀取日期範圍內文章並回傳 (news_objs, period_label)。"""
    from scraper import NewsArticle

    run_files = []
    cur = start_date
    while cur <= end_date:
        date_str = cur.strftime("%Y-%m-%d")
        run_files += [
            f for f in sorted(RUNS_DIR.glob(f"{date_str}_*.json"))
            if "_meta" not in f.name
        ]
        cur += timedelta(days=1)

    if not run_files:
        return [], ""

    seen_urls: dict[str, dict] = {}
    seen_titles: set[str] = set()
    for f in run_files:
        for art in json.loads(f.read_text(encoding="utf-8")):
            url       = art.get("url", "").strip().rstrip("/")
            title_key = re.sub(r"[\s\W]", "", art.get("title", ""))[:30].lower()
            if url:
                seen_urls[url] = art
            elif title_key and title_key not in seen_titles:
                seen_urls[f"__t_{title_key}"] = art
            if title_key:
                seen_titles.add(title_key)

    articles = list(seen_urls.values())
    news_objs = [
        NewsArticle(
            title          = a.get("title", ""),
            summary        = a.get("summary", ""),
            url            = a.get("url", ""),
            source         = a.get("source", ""),
            published      = a.get("published", ""),
            keywords_found = a.get("keywords_found", []),
        )
        for a in articles
    ]

    period_label = (
        start_date.strftime("%Y-%m-%d")
        if start_date == end_date
        else f"{start_date.strftime('%Y-%m-%d')} ～ {end_date.strftime('%Y-%m-%d')}"
    )
    return news_objs, period_label


@app.get("/api/moenv-report")
async def moenv_report_sse(
    start:        str = Query(..., description="起始日期 YYYY-MM-DD"),
    end:          str = Query(..., description="結束日期 YYYY-MM-DD"),
    excluded_idx: str = Query("",  description="逗號分隔的排除文章索引，如 0,2,5"),
):
    """SSE：生成仿環境部格式輿情報告，邊生成邊串流進度，最後推送完整 Markdown。"""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", start) or \
       not re.match(r"^\d{4}-\d{2}-\d{2}$", end):
        raise HTTPException(400, "日期格式錯誤")

    try:
        start_date = datetime.strptime(start, "%Y-%m-%d").date()
        end_date   = datetime.strptime(end,   "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, "無效日期")

    if start_date > end_date:
        raise HTTPException(400, "起始日期不能晚於結束日期")

    if not RUNS_DIR.exists():
        raise HTTPException(404, "尚無爬梳資料")

    excluded_set: set[int] = set()
    for part in excluded_idx.split(","):
        part = part.strip()
        if part.isdigit():
            excluded_set.add(int(part))

    async def event_stream():
        import asyncio
        try:
            from analyzer_hybrid import batch_analyze
        except ImportError:
            from analyzer import batch_analyze
        from reporter_moenv import generate_moenv_report

        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_event_loop()

        def progress_cb(msg: str):
            loop.call_soon_threadsafe(queue.put_nowait, ("log", msg))

        def run_generation():
            news_objs, period_label = _load_articles_for_range(start_date, end_date)
            if excluded_set:
                news_objs = [a for i, a in enumerate(news_objs) if i not in excluded_set]
            if not news_objs:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", "查無資料"))
                return
            loop.call_soon_threadsafe(
                queue.put_nowait,
                ("log", f"載入 {len(news_objs)} 則新聞，開始分析...")
            )
            analyzed = batch_analyze(news_objs)
            md = generate_moenv_report(
                analyzed, period_label, progress_cb=progress_cb
            )
            # 儲存報告
            REPORTS_DIR.mkdir(exist_ok=True)
            fname = f"{start}_to_{end}_moenv_report.md"
            (REPORTS_DIR / fname).write_text(md, encoding="utf-8")
            loop.call_soon_threadsafe(queue.put_nowait, ("done", md))

        future = loop.run_in_executor(None, run_generation)

        while True:
            try:
                kind, payload = await asyncio.wait_for(queue.get(), timeout=120)
            except asyncio.TimeoutError:
                yield "data: [!] 生成逾時\n\n"
                yield "data: __ERROR__\n\n"
                return

            if kind == "log":
                yield f"data: {payload}\n\n"
            elif kind == "error":
                yield f"data: [!] {payload}\n\n"
                yield "data: __ERROR__\n\n"
                return
            elif kind == "done":
                # 把整份 Markdown 編碼後一次送出
                import base64, json as _json
                encoded = base64.b64encode(payload.encode("utf-8")).decode()
                yield f"data: __REPORT__:{encoded}\n\n"
                return

        await future  # ensure thread is cleaned up

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
