"""
MOENV-style Intelligence Report Generator
仿環境部輿情報告格式，使用 Perplexity AI 生成敘事內容。

報告結構（每個議題）：
  議題標題（N 則）
  → 新聞條列
  → 新聞輿情重點（AI 生成）
  → 各方表示內容（AI 生成）
  → 處理建議（AI 生成）
"""

import time
from datetime import datetime

ISSUER = "環境資訊科技司"

# ── 議題群組定義（關鍵字 → 議題） ────────────────────────────────────────────
# 文章依命中的第一個符合群組歸類，避免重複出現

TOPIC_GROUPS = [
    ("碳費與淨零排碳", [
        "碳費", "碳排放", "淨零", "淨零人才", "能源轉型", "氣候變遷", "氣候變遷署",
    ]),
    ("空氣品質管理", [
        "空污", "空氣品質", "PM2.5", "大氣監測司",
    ]),
    ("廢棄物與資源循環", [
        "資源回收", "廢棄物清理", "區域垃圾", "非法棄置", "資源循環署",
    ]),
    ("環境影響評估", [
        "環評",
    ]),
    ("生態保護與水質", [
        "生態保護", "水質保護司",
    ]),
    ("化學物質安全", [
        "化學物質", "化學物質管理署",
    ]),
    ("環境部綜合政策", [
        "環境部", "環境管理署", "環境保護司", "環境資訊科司",
        "國家環境研究院", "環境監測", "環境設施",
    ]),
]


# ── 文章聚類 ──────────────────────────────────────────────────────────────────

def _cluster_articles(analyzed: list) -> list[dict]:
    """
    將分析結果依議題群組分類。
    每篇文章只歸入第一個符合的群組，未命中者歸入「其他環境議題」。
    回傳非空群組列表（含文章數）。
    """
    # 建立關鍵字 → 群組索引的查找表
    kw_to_group: dict[str, int] = {}
    for gi, (_, kws) in enumerate(TOPIC_GROUPS):
        for kw in kws:
            kw_to_group[kw] = gi

    groups: list[dict] = [
        {"name": gname, "articles": []} for gname, _ in TOPIC_GROUPS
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

_SYSTEM_PROMPT = (
    f"你是環境部{ISSUER}的資深輿情分析師，負責每日輿情報告撰寫。"
    "請僅根據使用者提供的新聞清單進行分析與撰寫，不需要搜尋額外資訊。"
    "所有內容使用繁體中文，語氣正式、客觀。"
)

_USER_TEMPLATE = """\
報告日期：{date}
議題主題：{topic}
本議題共 {count} 則相關報導：

{news_list}

請依序輸出以下三個區塊，區塊之間以單行「===」分隔，不要輸出區塊標題文字本身：

第一區塊【新聞輿情重點】
以150-200字的政府公文語氣，綜合描述這些報導的事件背景、各方動態與輿論趨勢。

第二區塊【各方表示內容】
整理3-5位利害關係人立場，每條格式固定為：
**[具體角色名稱]表示：**「以第一人稱呈現的引言內容。」

第三區塊【{issuer}處理建議】
提出2-3條具體建議，每條以數字序號開頭，格式為「N. 建議對象（如：請某司/某單位）：具體行動說明。」"""


def _call_perplexity(topic_name: str, articles: list, date_str: str, client) -> dict:
    """呼叫 Perplexity 為單一議題生成三段敘事，回傳 dict。"""

    news_list_lines = []
    for i, (article, sentiment) in enumerate(articles, 1):
        icon = {"正向": "🟢", "中立": "⬜", "負向": "🔴"}.get(sentiment.label, "")
        line = f"{i}. {icon}【{article.source}】{article.title}"
        if article.summary:
            line += f"\n   摘要：{article.summary[:180]}"
        news_list_lines.append(line)

    prompt = _USER_TEMPLATE.format(
        date=date_str,
        topic=topic_name,
        count=len(articles),
        news_list="\n\n".join(news_list_lines),
        issuer=ISSUER,
    )

    try:
        response = client.chat.completions.create(
            model="sonar",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            temperature=0.4,
        )
        raw = (response.choices[0].message.content or "").strip()

        parts = raw.split("===")
        return {
            "summary":         parts[0].strip() if len(parts) > 0 else "",
            "quotes":          parts[1].strip() if len(parts) > 1 else "",
            "recommendations": parts[2].strip() if len(parts) > 2 else "",
        }

    except Exception as e:
        print(f"[reporter_moenv] Perplexity error for '{topic_name}': {e}")
        return {
            "summary":         f"（共 {len(articles)} 則報導，敘事生成失敗：{e}）",
            "quotes":          "",
            "recommendations": "",
        }


# ── Markdown 渲染 ─────────────────────────────────────────────────────────────

def _render_topic_md(idx: int, topic: dict, narrative: dict) -> str:
    """將單一議題渲染成 Markdown 字串。"""
    name     = topic["name"]
    articles = topic["articles"]
    count    = len(articles)

    lines = [
        f"## 議題{idx}：{name}，輿情 {count} 則",
        "",
    ]

    # 新聞條列
    for article, sentiment in articles:
        icon = {"正向": "🟢", "中立": "⬜", "負向": "🔴"}.get(sentiment.label, "")
        src  = f"（{article.source}）" if article.source else ""
        link = f"[{article.title}]({article.url})" if article.url else article.title
        lines.append(f"{icon} **{link}**{src}  ")

    lines += ["", "---", ""]

    # 新聞輿情重點
    if narrative["summary"]:
        lines += [
            "### 新聞輿情重點",
            "",
            narrative["summary"],
            "",
        ]

    # 各方表示內容
    if narrative["quotes"]:
        lines += [
            "### 各方表示內容",
            "",
            narrative["quotes"],
            "",
        ]

    # 處理建議（引用方塊底色）
    if narrative["recommendations"]:
        lines.append(f"> **【{ISSUER}處理建議】**  ")
        for rec in narrative["recommendations"].split("\n"):
            rec = rec.strip()
            if rec:
                lines.append(f"> {rec}  ")
        lines.append("")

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

    Parameters
    ----------
    analyzed    : batch_analyze() 的回傳值 list[(article, SentimentResult)]
    date_label  : 顯示在標題的日期字串，如 "2026-04-21" 或 "2026-04-17 ～ 2026-04-21"
    api_key     : Perplexity API Key（None 則嘗試從 .env 載入）
    progress_cb : 選填 callable(msg: str)，供 SSE 回呼進度
    """
    from scraper import _load_api_key

    if api_key is None:
        api_key = _load_api_key()

    # 初始化 Perplexity client
    client = None
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url="https://api.perplexity.ai")
        except ImportError:
            pass

    def _log(msg: str):
        print(f"[reporter_moenv] {msg}")
        if progress_cb:
            progress_cb(msg)

    clusters = _cluster_articles(analyzed)
    _log(f"文章分群完成，共 {len(clusters)} 個議題")

    # ── 報告標頭 ──────────────────────────────────────────────────────────────
    today_str = datetime.now().strftime("%Y-%m-%d")
    lines = [
        f"# {date_label} 環境部輿情報告",
        "",
        f"> **{ISSUER}**　｜　製作日期：{today_str}",
        "",
        "---",
        "",
    ]

    # ── 各議題 ────────────────────────────────────────────────────────────────
    for idx, topic in enumerate(clusters, 1):
        _log(f"生成議題 {idx}/{len(clusters)}：{topic['name']}（{len(topic['articles'])} 則）...")

        if client:
            narrative = _call_perplexity(
                topic["name"], topic["articles"], date_label, client
            )
            time.sleep(1)   # API rate limit
        else:
            narrative = {
                "summary":         "（未設定 PERPLEXITY_API_KEY，無法自動生成輿情摘要，請人工撰寫。）",
                "quotes":          "",
                "recommendations": "",
            }

        lines.append(_render_topic_md(idx, topic, narrative))
        lines.append("")

    _log("報告生成完成")
    return "\n".join(lines)
