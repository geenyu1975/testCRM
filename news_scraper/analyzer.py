"""
Sentiment analysis for environmental news articles.
Uses keyword-based lexicon tuned for Chinese environmental/policy reporting.
"""
from dataclasses import dataclass

POSITIVE_KEYWORDS = [
    # 政策成效
    "改善", "提升", "達標", "優良", "通過", "獲准", "核准", "推動成功",
    "有效", "成效", "進步", "降低", "減少污染", "減碳成功", "清潔",
    "綠能", "永續", "友善環境", "生態保護", "獲獎", "表揚", "肯定",
    "支持", "贊成", "通過審查", "落實", "執行到位", "超前部署",
    "空氣品質改善", "碳排降低", "達成目標", "環保成效", "減量目標",
    "好轉", "復育", "恢復", "潔淨", "零碳", "淨零", "再生能源",
]

NEGATIVE_KEYWORDS = [
    # 污染與惡化
    "污染", "超標", "違規", "罰款", "開罰", "空汙嚴重", "爆表",
    "危害健康", "有害", "致癌", "PM2.5超標", "空品不良", "紅色警戒",
    "紫爆", "霾害", "酸雨", "毒", "廢氣", "排放超標",
    # 政策爭議
    "反對", "抗議", "爭議", "批評", "質疑", "不滿", "延宕", "推遲",
    "停滯", "失敗", "無效", "拖延", "漏洞", "規避", "逃避課徵",
    "碳費不足", "形同虛設", "窒礙難行", "衝擊產業", "增加負擔",
    # 災害
    "災害", "事故", "外洩", "洩漏", "火災", "爆炸", "毒氣",
]

NEUTRAL_MODIFIERS = [
    "表示", "指出", "說明", "宣布", "公告", "預告", "規劃", "研議",
    "討論", "開會", "會議", "召開", "審議", "聽證", "諮詢",
]


@dataclass
class SentimentResult:
    label: str          # "正向", "負向", "中立"
    score: float        # 0.0 ~ 1.0 (confidence)
    pos_hits: list
    neg_hits: list


def analyze_sentiment(title: str, summary: str) -> SentimentResult:
    text = title + " " + summary

    pos_hits = [kw for kw in POSITIVE_KEYWORDS if kw in text]
    neg_hits = [kw for kw in NEGATIVE_KEYWORDS if kw in text]

    pos_score = len(pos_hits)
    neg_score = len(neg_hits)

    # Title keywords carry double weight
    pos_title = sum(2 for kw in POSITIVE_KEYWORDS if kw in title)
    neg_title = sum(2 for kw in NEGATIVE_KEYWORDS if kw in title)
    pos_score += pos_title
    neg_score += neg_title

    total = pos_score + neg_score
    if total == 0:
        return SentimentResult("中立", 0.5, pos_hits, neg_hits)

    if pos_score > neg_score:
        confidence = pos_score / total
        return SentimentResult("正向", round(confidence, 2), pos_hits, neg_hits)
    elif neg_score > pos_score:
        confidence = neg_score / total
        return SentimentResult("負向", round(confidence, 2), pos_hits, neg_hits)
    else:
        return SentimentResult("中立", 0.5, pos_hits, neg_hits)


def batch_analyze(articles: list) -> list[tuple]:
    """Returns list of (article, SentimentResult) tuples."""
    results = []
    for article in articles:
        sentiment = analyze_sentiment(article.title, article.summary)
        results.append((article, sentiment))
    return results
