"""
Generates per-run timestamped markdown reports with sentiment analysis.
"""
from datetime import datetime
from pathlib import Path

THERMOMETER_LEVELS = [
    (0.80, "🌡️🔥🔥🔥 極度負面", "輿論高度不滿，需緊急關注"),
    (0.60, "🌡️🔥🔥   偏向負面", "負面聲音明顯，建議追蹤"),
    (0.45, "🌡️➖    大致中立", "正負評價相當，輿情平穩"),
    (0.30, "🌡️💚💚   偏向正面", "整體輿情樂觀，政策獲認可"),
    (0.00, "🌡️💚💚💚 非常正面", "輿論高度肯定，持續深化"),
]


def _top_negative_summary(neg_articles: list[tuple], top_n: int = 3) -> str:
    """Render top-N most negative articles as a summary block."""
    if not neg_articles:
        return "（今日無負向報導）"

    # Sort by negative score descending
    sorted_neg = sorted(neg_articles, key=lambda x: x[1].score, reverse=True)
    top = sorted_neg[:top_n]

    lines = []
    for rank, (article, sentiment) in enumerate(top, 1):
        neg_words = "、".join(sentiment.neg_hits[:3]) if sentiment.neg_hits else "—"
        lines += [
            f"**{rank}. {article.title}**",
            f"   - 來源：{article.source}　｜　負向詞：{neg_words}",
            f"   - [閱讀全文]({article.url})",
            "",
        ]
    return "\n".join(lines)


def _thermometer_bar(pos: int, neu: int, neg: int) -> str:
    total = pos + neu + neg
    if total == 0:
        return "（今日無新聞資料）"

    pos_pct = pos / total
    neg_pct = neg / total

    neg_ratio = neg / total

    level_label = THERMOMETER_LEVELS[-1][1]
    level_desc = THERMOMETER_LEVELS[-1][2]
    for threshold, label, desc in THERMOMETER_LEVELS:
        if neg_ratio >= threshold:
            level_label = label
            level_desc = desc
            break

    bar_width = 30
    pos_blocks = round(pos_pct * bar_width)
    neg_blocks = round(neg_pct * bar_width)
    neu_blocks = bar_width - pos_blocks - neg_blocks

    bar = "🟢" * pos_blocks + "⬜" * neu_blocks + "🔴" * neg_blocks

    lines = [
        f"**{level_label}**",
        f"> {level_desc}",
        "",
        f"`{bar}`",
        "",
        f"| 情緒 | 則數 | 比例 |",
        f"|------|------|------|",
        f"| 🟢 正向 | {pos} 則 | {pos_pct:.0%} |",
        f"| ⬜ 中立 | {neu} 則 | {neu / total:.0%} |",
        f"| 🔴 負向 | {neg} 則 | {neg_pct:.0%} |",
        f"| **合計** | **{total} 則** | 100% |",
    ]
    return "\n".join(lines)


def _sentiment_icon(label: str) -> str:
    return {"正向": "🟢", "中立": "⬜", "負向": "🔴"}.get(label, "❓")


def generate_report(analyzed: list[tuple], report_path: Path) -> None:
    today = datetime.now().strftime("%Y-%m-%d")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    pos_articles = [(a, s) for a, s in analyzed if s.label == "正向"]
    neu_articles = [(a, s) for a, s in analyzed if s.label == "中立"]
    neg_articles = [(a, s) for a, s in analyzed if s.label == "負向"]

    thermometer = _thermometer_bar(len(pos_articles), len(neu_articles), len(neg_articles))
    top_neg_summary = _top_negative_summary(neg_articles)

    lines = [
        f"# 📰 環境政策輿情日報",
        f"",
        f"> 關鍵字：`環境部` `碳費` `空汙` `空氣污染` `碳排放`  ",
        f"> 報告日期：{today}　｜　產生時間：{now}",
        f"",
        f"---",
        f"",
        f"## 🌡️ 輿情溫度計",
        f"",
        thermometer,
        f"",
        f"### 🔍 重點摘要：今日負評前三名",
        f"",
        top_neg_summary,
        f"---",
        f"",
        f"## 📋 新聞列表",
        f"",
    ]

    def render_section(title: str, articles: list[tuple]) -> list:
        section = [f"### {title}（{len(articles)} 則）", ""]
        if not articles:
            section += ["（今日無相關報導）", ""]
            return section
        for article, sentiment in articles:
            icon = _sentiment_icon(sentiment.label)
            update_badge = " `📝 內容已更新`" if article.is_updated else ""
            section.append(f"#### {icon} {article.title}{update_badge}")
            section.append(f"")
            section.append(f"- **來源**：{article.source}")
            section.append(f"- **時間**：{article.published}")
            section.append(f"- **關鍵字**：{', '.join(article.keywords_found)}")
            if sentiment.pos_hits or sentiment.neg_hits:
                hits = []
                if sentiment.pos_hits:
                    hits.append(f"正向詞：{', '.join(sentiment.pos_hits[:3])}")
                if sentiment.neg_hits:
                    hits.append(f"負向詞：{', '.join(sentiment.neg_hits[:3])}")
                section.append(f"- **情緒線索**：{' ｜ '.join(hits)}")
            section.append(f"- **連結**：[閱讀全文]({article.url})")
            if article.summary:
                section.append(f"")
                section.append(f"> {article.summary[:150]}...")
            if article.is_updated and article.previous_summary:
                section.append(f">")
                section.append(f"> *前次摘要：{article.previous_summary[:120]}...*")
            section.append(f"")
        return section

    lines += render_section("🔴 負向報導", neg_articles)
    lines += render_section("🟢 正向報導", pos_articles)
    lines += render_section("⬜ 中立報導", neu_articles)

    lines += [
        "---",
        "",
        f"*本報告由自動化腳本產生，情緒分析採關鍵詞比對法，僅供參考。*",
    ]

    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[reporter] Report saved → {report_path}")
