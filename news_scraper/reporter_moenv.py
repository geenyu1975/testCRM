"""
MOENV-style Intelligence Report Generator
仿環境部輿情報告格式，使用 Perplexity AI 生成敘事內容。

報告結構（每個議題）：
  議題標題（N 則）
  → 新聞條列
  → 新聞輿情重點（AI 生成）
  → 各方表示內容（AI 生成）

議題分群：每次產生報告時，先以 Perplexity 把「當前關鍵字」動態分群，
再依分群結果聚類文章，確保關鍵字有增修時報告自動反映。
"""

import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, TypeVar

# 分群快取檔路徑（與 reporter_moenv.py 同目錄）
_CACHE_PATH = Path(__file__).parent / ".topic_group_cache.json"

_T = TypeVar("_T")


def _with_retry(fn: Callable[[], _T], max_retries: int = 2, base_delay: float = 3.0) -> _T:
    """
    執行 fn()，遇到例外時最多重試 max_retries 次。
    每次重試延遲 base_delay × retry_count 秒（指數退避）。
    全部失敗後拋出最後一個例外。
    """
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as e:
            last_exc = e
            if attempt < max_retries:
                wait = base_delay * (attempt + 1)
                print(f"[reporter_moenv] 連線失敗（{type(e).__name__}: {e}），"
                      f"{wait:.0f} 秒後重試（{attempt + 1}/{max_retries}）...")
                time.sleep(wait)
    raise last_exc

ISSUER = "環境資訊科技司"


# ── 動態議題分群 ──────────────────────────────────────────────────────────────

_GROUPING_SYSTEM = (
    "你是政府環境政策分析師。"
    "請將給定的環境新聞關鍵字分組為適合輿情報告的議題群組，只回傳 JSON，不要任何說明文字。"
)

_GROUPING_TEMPLATE = """\
以下是環境新聞爬梳關鍵字（共 {n} 個）：
{kw_list}

請將這些關鍵字分組為 4-7 個邏輯議題群組，適合用於政府環境輿情報告。
規則：
1. 每個關鍵字只能出現在一個群組
2. 所有關鍵字都必須被分配到某個群組
3. 議題群組名稱使用 4-12 個繁體中文字，清楚反映群組內容
4. 語意相近的關鍵字歸入同一群組

只回傳以下格式的純 JSON 陣列：
[
  {{"name": "議題群組名稱", "keywords": ["關鍵字A", "關鍵字B"]}},
  ...
]"""


def _keywords_hash(keywords: list[str]) -> str:
    """對關鍵字清單計算 SHA-1 摘要，用於快取有效性判斷。"""
    joined = "|".join(sorted(keywords))
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:16]


def _load_group_cache(kw_hash: str) -> list[tuple[str, list[str]]] | None:
    """讀取分群快取；若 hash 不符或檔案損毀則回傳 None。"""
    if not _CACHE_PATH.exists():
        return None
    try:
        cache = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
        if cache.get("hash") != kw_hash:
            return None
        return [(g["name"], g["keywords"]) for g in cache["groups"]]
    except Exception:
        return None


def _save_group_cache(kw_hash: str, groups: list[tuple[str, list[str]]]) -> None:
    """將分群結果寫入快取。"""
    try:
        data = {
            "hash": kw_hash,
            "groups": [{"name": n, "keywords": kws} for n, kws in groups],
        }
        _CACHE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[reporter_moenv] 快取寫入失敗（不影響功能）：{e}")


def _build_dynamic_topic_groups(
    keywords: list[str], client
) -> list[tuple[str, list[str]]] | None:
    """
    呼叫 Perplexity 將當前關鍵字動態分群。
    成功時回傳 list[(group_name, [keywords])]；失敗時回傳 None。
    """
    prompt = _GROUPING_TEMPLATE.format(
        n=len(keywords),
        kw_list="\n".join(f"- {kw}" for kw in keywords),
    )
    try:
        def _call():
            return client.chat.completions.create(
                model="sonar",
                messages=[
                    {"role": "system", "content": _GROUPING_SYSTEM},
                    {"role": "user",   "content": prompt},
                ],
                temperature=0.2,
            )

        response = _with_retry(_call)
        raw = (response.choices[0].message.content or "").strip()

        # 移除可能的 markdown 圍欄
        raw = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("`").strip()
        start, end = raw.find("["), raw.rfind("]")
        if start == -1 or end == -1:
            raise ValueError("回應中找不到 JSON 陣列")

        groups_data = json.loads(raw[start : end + 1])
        result = [
            (g["name"], [kw for kw in g["keywords"] if kw in keywords])
            for g in groups_data
            if g.get("name") and g.get("keywords")
        ]

        # 確保沒有關鍵字遺漏（補入「其他」群組）
        assigned = {kw for _, kws in result for kw in kws}
        missing  = [kw for kw in keywords if kw not in assigned]
        if missing:
            result.append(("其他環境議題", missing))

        return result

    except Exception as e:
        print(f"[reporter_moenv] 動態分群失敗，將使用備用分群：{type(e).__name__}: {e}")
        return None


def _fallback_topic_groups(keywords: list[str]) -> list[tuple[str, list[str]]]:
    """
    無法呼叫 AI 時的備用分群：依預設語意字典歸類，
    無法歸類的關鍵字統一放入「其他環境議題」。
    """
    SEED: dict[str, str] = {
        # 碳費/淨零
        "碳費": "碳費與淨零排碳", "碳排放": "碳費與淨零排碳",
        "淨零": "碳費與淨零排碳", "淨零人才": "碳費與淨零排碳",
        "能源轉型": "碳費與淨零排碳", "氣候變遷": "碳費與淨零排碳",
        "氣候變遷署": "碳費與淨零排碳",
        # 空氣品質
        "空污": "空氣品質管理", "空氣品質": "空氣品質管理",
        "PM2.5": "空氣品質管理", "大氣監測司": "空氣品質管理",
        # 廢棄物
        "資源回收": "廢棄物與資源循環", "廢棄物清理": "廢棄物與資源循環",
        "區域垃圾": "廢棄物與資源循環", "非法棄置": "廢棄物與資源循環",
        "資源循環署": "廢棄物與資源循環",
        # 環評
        "環評": "環境影響評估",
        # 生態/水質
        "生態保護": "生態保護與水質", "水質保護司": "生態保護與水質",
        # 化學物質
        "化學物質": "化學物質安全", "化學物質管理署": "化學物質安全",
        # 環境部綜合
        "環境部": "環境部綜合政策", "環境管理署": "環境部綜合政策",
        "環境保護司": "環境部綜合政策", "環境資訊科司": "環境部綜合政策",
        "國家環境研究院": "環境部綜合政策", "環境監測": "環境部綜合政策",
        "環境設施": "環境部綜合政策",
    }

    bucket: dict[str, list[str]] = {}
    others: list[str] = []

    for kw in keywords:
        group = SEED.get(kw)
        if group:
            bucket.setdefault(group, []).append(kw)
        else:
            others.append(kw)

    result = list(bucket.items())
    if others:
        result.append(("其他環境議題", others))
    return result


# ── 文章聚類 ──────────────────────────────────────────────────────────────────

def _cluster_articles(
    analyzed: list,
    topic_groups: list[tuple[str, list[str]]],
) -> list[dict]:
    """
    將分析結果依議題群組分類。
    每篇文章只歸入第一個符合的群組，未命中者歸入「其他環境議題」。
    回傳非空群組列表。
    """
    kw_to_group: dict[str, int] = {}
    for gi, (_, kws) in enumerate(topic_groups):
        for kw in kws:
            kw_to_group[kw] = gi

    groups: list[dict] = [
        {"name": gname, "articles": []} for gname, _ in topic_groups
    ]
    others: dict = {"name": "其他環境議題", "articles": []}
    assigned: set[int] = set()

    for item in analyzed:
        article, sentiment = item
        aid = id(article)
        if aid in assigned:
            continue

        matched = False
        for kw in article.keywords_found:
            if kw in kw_to_group:
                groups[kw_to_group[kw]]["articles"].append(item)
                assigned.add(aid)
                matched = True
                break

        if not matched:
            others["articles"].append(item)
            assigned.add(aid)

    result = [g for g in groups if g["articles"]]
    if others["articles"]:
        result.append(others)
    return result


# ── Perplexity 敘事生成 ───────────────────────────────────────────────────────

_NARRATIVE_SYSTEM = (
    f"你是環境部{ISSUER}的輿情分析師。"
    "依使用者提供的新聞撰寫報告，不搜尋額外資訊，繁體中文，語氣正式。"
)

_NARRATIVE_TEMPLATE = """\
報告日期：{date}
議題主題：{topic}
本議題共 {count} 則相關報導：

{news_list}

請依序輸出以下兩個區塊，區塊之間以單行「===」分隔，不要輸出區塊標題文字本身：

第一區塊【新聞輿情重點】
以150-200字的政府公文語氣，綜合描述這些報導的事件背景、各方動態與輿論趨勢。

第二區塊【各方表示內容】
整理3-5位利害關係人立場，每條格式固定為：
**[具體角色名稱]表示：**「以第一人稱呈現的引言內容。」"""


def _call_perplexity_narrative(
    topic_name: str, articles: list, date_str: str, client
) -> dict:
    """
    呼叫 Perplexity 為單一議題生成兩段敘事，回傳 dict。
    僅使用 source_type='news' 的文章，社群貼文不納入 AI 敘事分析。
    """
    # 只取新聞類文章輸入 AI，避免社群口語貼文干擾正式報告
    news_only = [
        (a, s) for a, s in articles
        if getattr(a, "source_type", "news") == "news"
    ]
    if not news_only:
        news_only = articles  # fallback：若全為社群來源則全部使用

    news_list_lines = []
    for i, (article, sentiment) in enumerate(news_only, 1):
        icon = {"正向": "🟢", "中立": "⬜", "負向": "🔴"}.get(sentiment.label, "")
        line = f"{i}. {icon}【{article.source}】{article.title}"
        if article.summary:
            line += f"\n   摘要：{article.summary[:100]}"
        news_list_lines.append(line)

    prompt = _NARRATIVE_TEMPLATE.format(
        date=date_str,
        topic=topic_name,
        count=len(news_only),
        news_list="\n\n".join(news_list_lines),
    )

    try:
        def _call():
            return client.chat.completions.create(
                model="sonar",
                messages=[
                    {"role": "system", "content": _NARRATIVE_SYSTEM},
                    {"role": "user",   "content": prompt},
                ],
                temperature=0.4,
            )

        response = _with_retry(_call)
        raw   = (response.choices[0].message.content or "").strip()
        parts = raw.split("===")
        return {
            "summary": parts[0].strip() if len(parts) > 0 else "",
            "quotes":  parts[1].strip() if len(parts) > 1 else "",
        }

    except Exception as e:
        print(f"[reporter_moenv] Perplexity 敘事失敗 '{topic_name}': {type(e).__name__}: {e}")
        return {
            "summary": f"（共 {len(articles)} 則報導，敘事生成失敗：{type(e).__name__}: {e}）",
            "quotes":  "",
        }


# ── Markdown 渲染 ─────────────────────────────────────────────────────────────

def _render_article_line(article, sentiment) -> str:
    """渲染單篇文章為 Markdown 清單行。"""
    icon = {"正向": "🟢", "中立": "⬜", "負向": "🔴"}.get(sentiment.label, "")
    src  = f"（{article.source}）" if article.source else ""
    link = f"[{article.title}]({article.url})" if article.url else article.title
    return f"{icon} **{link}**{src}  "


def _render_topic_md(idx: int, topic: dict, narrative: dict) -> str:
    """
    將單一議題渲染成 Markdown 字串。
    source_type='news' 的文章列在「📰 新聞報導」，
    source_type='social' 的貼文列在「💬 社群反應」並列顯示。
    """
    name     = topic["name"]
    articles = topic["articles"]

    # 依來源分組
    news_items   = [(a, s) for a, s in articles if getattr(a, "source_type", "news") == "news"]
    social_items = [(a, s) for a, s in articles if getattr(a, "source_type", "news") == "social"]

    news_count   = len(news_items)
    social_count = len(social_items)
    total        = len(articles)

    # ── 標題 ──────────────────────────────────────────────────────────────────
    if social_count > 0:
        lines = [
            f"## 議題{idx}：{name}，共 {total} 則"
            f"（新聞 {news_count} 則 ＋ 社群 {social_count} 則）",
            "",
        ]
    else:
        lines = [f"## 議題{idx}：{name}，輿情 {total} 則", ""]

    # ── 新聞報導 ──────────────────────────────────────────────────────────────
    if news_items:
        if social_count > 0:
            lines += [f"### 📰 新聞報導（{news_count} 則）", ""]
        for article, sentiment in news_items:
            lines.append(_render_article_line(article, sentiment))
        lines.append("")

    # ── 社群反應 ──────────────────────────────────────────────────────────────
    if social_items:
        lines += [f"### 💬 社群反應（{social_count} 則）", ""]
        for article, sentiment in social_items:
            icon = {"正向": "🟢", "中立": "⬜", "負向": "🔴"}.get(sentiment.label, "")
            src  = f"【{article.source}】"
            link = f"[{article.title}]({article.url})" if article.url else article.title
            lines.append(f"{icon} {src}{link}  ")
            if article.summary and article.summary != article.title:
                # 顯示貼文摘要（社群貼文通常是完整內容）
                lines.append(f"   > {article.summary[:120]}  ")
        lines.append("")

    lines += ["---", ""]

    # ── AI 敘事（僅依據新聞） ─────────────────────────────────────────────────
    if narrative["summary"]:
        lines += ["### 新聞輿情重點", "", narrative["summary"], ""]

    if narrative["quotes"]:
        lines += ["### 各方表示內容", "", narrative["quotes"], ""]

    return "\n".join(lines)


# ── 主入口 ────────────────────────────────────────────────────────────────────

def generate_moenv_report(
    analyzed: list,
    date_label: str,
    api_key: str | None = None,
    progress_cb=None,
) -> str:
    """
    生成仿環境部格式的輿情報告（Markdown 字串）。

    流程：
    1. 讀取 config.json 當前關鍵字
    2. 以 Perplexity 動態分群（失敗則用備用字典）
    3. 依分群結果聚類文章
    4. 逐議題呼叫 Perplexity 生成敘事

    Parameters
    ----------
    analyzed    : batch_analyze() 的回傳值 list[(article, SentimentResult)]
    date_label  : 顯示在標題的日期字串
    api_key     : Perplexity API Key（None 則嘗試從 .env 載入）
    progress_cb : 選填 callable(msg: str)，供 SSE 回呼進度
    """
    from scraper import _load_api_key, get_keywords

    if api_key is None:
        api_key = _load_api_key()

    client = None
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(
                api_key=api_key,
                base_url="https://api.perplexity.ai",
                timeout=60.0,   # 明確設定 60 秒 timeout，避免無限等待
            )
        except ImportError:
            pass

    def _log(msg: str):
        print(f"[reporter_moenv] {msg}")
        if progress_cb:
            progress_cb(msg)

    # ── Step 1：取得當前關鍵字 ────────────────────────────────────────────────
    keywords = get_keywords()
    _log(f"讀取關鍵字：{len(keywords)} 個")

    # ── Step 2：動態分群（優先讀快取，關鍵字未變則不呼叫 AI）────────────────
    kw_hash     = _keywords_hash(keywords)
    topic_groups = _load_group_cache(kw_hash)

    if topic_groups:
        _log(f"使用快取分群（關鍵字未異動）：{len(topic_groups)} 個議題群組")
    elif client:
        _log("以 AI 動態分析關鍵字議題群組...")
        topic_groups = _build_dynamic_topic_groups(keywords, client)
        if topic_groups:
            _save_group_cache(kw_hash, topic_groups)
            _log(f"AI 分群完成並快取：{len(topic_groups)} 個議題群組 "
                 f"（{', '.join(n for n, _ in topic_groups)}）")
            time.sleep(0.5)

    if topic_groups is None:
        topic_groups = _fallback_topic_groups(keywords)
        _log(f"使用備用分群：{len(topic_groups)} 個議題群組")

    # ── Step 3：文章聚類 ──────────────────────────────────────────────────────
    clusters = _cluster_articles(analyzed, topic_groups)
    _log(f"文章分群完成，有報導的議題：{len(clusters)} 個")

    # ── Step 4：報告標頭 ──────────────────────────────────────────────────────
    today_str = datetime.now().strftime("%Y-%m-%d")
    lines = [
        f"# {date_label} 環境部輿情報告",
        "",
        f"> **{ISSUER}**　｜　製作日期：{today_str}",
        "",
        "---",
        "",
    ]

    # ── Step 5：各議題敘事生成 ────────────────────────────────────────────────
    for idx, topic in enumerate(clusters, 1):
        _log(f"生成議題 {idx}/{len(clusters)}：{topic['name']}（{len(topic['articles'])} 則）...")

        if client:
            narrative = _call_perplexity_narrative(
                topic["name"], topic["articles"], date_label, client
            )
            time.sleep(1)
        else:
            narrative = {
                "summary": "（未設定 PERPLEXITY_API_KEY，無法自動生成輿情摘要。）",
                "quotes":  "",
            }

        lines.append(_render_topic_md(idx, topic, narrative))
        lines.append("")

    _log("報告生成完成")
    return "\n".join(lines)
