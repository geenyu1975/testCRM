"""
Sentiment analysis — Enhanced Rule-Based Engine (方案一)

改善項目：
1. 否定詞偵測：「未/不/無/非/沒有…」出現於情緒詞前 → 該詞不計入原極性
2. 強度詞加權：「嚴重/大幅…」→ 乘數放大；「輕微/稍微…」→ 乘數縮小
3. 多詞短語庫：比單一關鍵字更精確的語境詞組（短語分數 = 2 倍）
4. 標題加重：命中標題情緒詞 → 3 倍（原為 2 倍）
5. 判斷閾值：正/負分差需超過 20% 才給非中立標籤，減少誤判
"""
from dataclasses import dataclass
import re

# ── 否定詞（出現在情緒詞前 6 字內 → 取消該詞的情緒貢獻） ───────────────────

NEGATION_WORDS = [
    "未", "不", "無", "非", "沒有", "並無", "毫無",
    "避免", "防止", "杜絕", "拒絕", "否認", "排除",
]

# ── 強度詞（正負向均適用，放大情緒分數） ──────────────────────────────────────

INTENSIFIERS: dict[str, float] = {
    "嚴重": 2.0, "重大": 1.8, "極度": 2.0, "高度": 1.5,
    "大幅": 1.5, "大量": 1.4, "顯著": 1.4, "明顯": 1.3,
    "持續": 1.2, "屢次": 1.5, "反覆": 1.4, "長期": 1.3,
    "全面": 1.3, "徹底": 1.4, "大規模": 1.5,
}

DIMINISHERS: dict[str, float] = {
    "輕微": 0.5, "稍微": 0.5, "略有": 0.6, "小幅": 0.6,
    "些微": 0.5, "暫時": 0.7, "短暫": 0.7,
    "評估": 0.4, "待評估": 0.3,   # 評估語境弱化（暫不移至負向關鍵字）
}

# ── 正向短語（多詞、語境明確，權重 = 2） ──────────────────────────────────────

POSITIVE_PHRASES = [
    # 污染改善（避免「污染」單字觸發誤判）
    "污染物減量", "污染物降低", "污染物排放量降低", "污染物排放量減少",
    "污染降低", "污染改善", "排放減少", "排放降低", "排放量降低",
    "排放量大幅降低", "排放量顯著降低", "排放量減少",
    "超標率下降", "超標改善", "空品改善", "空氣品質改善", "空氣品質提升",
    "碳排減少", "碳排降低", "碳排放降低", "減碳成效", "減碳目標達成",
    "減量目標達成", "達成減量", "如期完成減量",
    "減量趨勢", "均呈減量", "持續減量", "呈現減量",
    # 政策正向
    "環評通過", "通過環評", "核准許可", "取得許可", "審查通過",
    "合法排放", "符合標準", "達到標準", "超前部署", "提前達標",
    "碳費制度上路", "碳費正式開徵", "自主減量計畫通過",
    # 執法正向
    "追繳成功", "違規改正", "業者改善", "依限完成", "完成改善",
]

# ── 負向短語（多詞、語境明確，權重 = 2） ──────────────────────────────────────

NEGATIVE_PHRASES = [
    # 污染惡化
    "空品轉差", "空品惡化", "空氣品質惡化", "空氣品質轉差",
    "嚴重污染", "污染超標", "污染加劇", "空氣污染加劇",
    "排放超標", "違規排放", "非法排放", "PM2.5超標", "空品不良",
    "紅色警戒", "紫爆", "霾害嚴重",
    # 政策失效
    "規避碳費", "逃避課徵", "碳費不足", "碳費過低", "形同虛設",
    "窒礙難行", "衝擊產業", "增加業者負擔", "引發爭議",
    "環評爭議", "環評遭質疑", "通過爭議", "審查爭議",
    # 事故災害
    "嚴重洩漏", "化學物外洩", "毒氣外洩", "重大事故", "重大災害",
    "環境污染事故", "工安意外",
    # 健康危害
    "危害健康", "有害健康", "致癌風險", "健康疑慮",
    # 具體污染事件（補充：單字「污染」已從 NEGATIVE_KEYWORDS 移除）
    "河川污染", "地下水污染", "土壤污染事件", "工廠污染",
    "遭污染", "受污染", "污染居民", "污染農地",
    "違法排污", "偷排污水", "排放毒物",
]

# ── 正向單詞（配合否定偵測，分數 = 1） ───────────────────────────────────────

POSITIVE_KEYWORDS = [
    # 成效
    "改善", "提升", "達標", "優良", "通過", "獲准", "核准",
    "有效", "進步", "降低", "清潔", "好轉",
    "復育", "恢復", "潔淨", "肯定", "表揚", "獲獎",
    "支持",
    # 能源/永續
    "綠能", "永續", "再生能源", "零碳", "淨零", "低碳",
    "友善環境", "生態保護", "生物多樣性",
    # 減量
    "減量", "減碳", "減排", "節能",
    # 注意：「推動」「落實」「執行」已移除——政府行政公告慣用語，
    #        不帶情緒，靠後接的名詞/短語決定正負向
]

# ── 負向單詞（配合否定偵測，分數 = 1） ───────────────────────────────────────

NEGATIVE_KEYWORDS = [
    # 污染（移除單字「污染」：環境新聞中幾乎都出現在行政法規名稱裡，
    #   真正負面的污染事件已由 NEGATIVE_PHRASES 的複合短語覆蓋）
    "超標", "違規", "罰款", "開罰",
    "有害", "致癌", "霾", "廢氣超標",
    # 政策爭議
    "反對", "抗議", "爭議", "批評", "質疑", "不滿",
    "延宕", "推遲", "停滯", "失敗", "無效", "拖延",
    "漏洞", "規避", "逃避",
    # 政策暫緩/觀望
    "暫不", "暫緩", "擱置", "延後",
    # 災害
    "災害", "事故", "外洩", "洩漏", "火災", "爆炸",
]


# ── 行政中立短語（含負向詞但語意屬行政用語，分析前先遮蔽） ─────────────────────

NEUTRAL_ADMIN_PHRASES = [
    "空氣污染防制費", "空污防制費", "空氣污染防制法", "空氣污染防制",
    "水污染防治法", "廢棄物清理法", "污染防制", "污染管制",
    "碳費徵收", "碳費費率", "碳費繳納", "碳費收費",
    "污染物排放標準", "排放標準", "排放許可", "污染物濃度標準",
    "固定污染源", "移動污染源", "面污染源",  # 技術行政名詞
    "空氣污染物", "水污染物", "污染物濃度", "污染物排放量",  # 量測技術詞
]


def _mask_admin_phrases(text: str) -> str:
    """將行政中立短語替換為空格，避免其中的負向詞影響評分。"""
    for phrase in NEUTRAL_ADMIN_PHRASES:
        text = text.replace(phrase, " " * len(phrase))
    return text


# ── 核心函式 ──────────────────────────────────────────────────────────────────

def _has_negation(text: str, pos: int, window: int = 6) -> bool:
    """檢查 keyword 起始位置前 window 字元內是否有否定詞。"""
    before = text[max(0, pos - window):pos]
    return any(neg in before for neg in NEGATION_WORDS)


def _get_multiplier(text: str, pos: int, kw_len: int, window: int = 5) -> float:
    """取關鍵字前後 window 字元內的強度乘數（取最大強化或最小弱化）。"""
    context = text[max(0, pos - window):pos + kw_len + window]
    multiplier = 1.0
    for word, factor in INTENSIFIERS.items():
        if word in context:
            multiplier = max(multiplier, factor)
    for word, factor in DIMINISHERS.items():
        if word in context:
            multiplier = min(multiplier, factor)
    return multiplier


def _score_phrases(text: str, phrases: list[str]) -> tuple[float, list[str]]:
    """短語比對（不做否定偵測，短語本身已含語境）。"""
    hits, score = [], 0.0
    for phrase in phrases:
        if phrase in text:
            # 檢查強度詞放大
            idx = text.find(phrase)
            mult = _get_multiplier(text, idx, len(phrase))
            score += 2.0 * mult   # 短語基礎分 = 2
            hits.append(phrase)
    return score, hits


def _score_keywords(text: str, keywords: list[str]) -> tuple[float, list[str]]:
    """單詞比對，含否定偵測與強度加權。被否定的詞不計入。"""
    hits, score = [], 0.0
    for kw in keywords:
        pos = text.find(kw)
        while pos != -1:
            if not _has_negation(text, pos):
                mult = _get_multiplier(text, pos, len(kw))
                score += 1.0 * mult
                if kw not in hits:
                    hits.append(kw)
            pos = text.find(kw, pos + len(kw))
    return score, hits


@dataclass
class SentimentResult:
    label: str          # "正向" | "負向" | "中立"
    score: float        # 0.0 ~ 1.0 信心值
    pos_hits: list      # 命中的正向詞/短語
    neg_hits: list      # 命中的負向詞/短語


def analyze_sentiment(title: str, summary: str) -> SentimentResult:
    # 先遮蔽行政中立短語，再進行情緒評分
    title    = _mask_admin_phrases(title)
    summary  = _mask_admin_phrases(summary)
    full_text = title + " " + summary

    # ── 1. 短語比對（全文） ─────────────────────────────────────────────────
    pos_phrase_score, pos_phrase_hits = _score_phrases(full_text, POSITIVE_PHRASES)
    neg_phrase_score, neg_phrase_hits = _score_phrases(full_text, NEGATIVE_PHRASES)

    # ── 2. 單詞比對（全文） ─────────────────────────────────────────────────
    pos_kw_score, pos_kw_hits = _score_keywords(full_text, POSITIVE_KEYWORDS)
    neg_kw_score, neg_kw_hits = _score_keywords(full_text, NEGATIVE_KEYWORDS)

    # ── 3. 標題加重（× 3，乘數同步套用） ──────────────────────────────────
    pos_title_phrase_score, _ = _score_phrases(title, POSITIVE_PHRASES)
    neg_title_phrase_score, _ = _score_phrases(title, NEGATIVE_PHRASES)
    pos_title_kw_score, _     = _score_keywords(title, POSITIVE_KEYWORDS)
    neg_title_kw_score, _     = _score_keywords(title, NEGATIVE_KEYWORDS)

    pos_title_bonus = (pos_title_phrase_score + pos_title_kw_score) * 2  # 額外 2 倍 = 共 3 倍
    neg_title_bonus = (neg_title_phrase_score + neg_title_kw_score) * 2

    # ── 4. 加總 ────────────────────────────────────────────────────────────
    total_pos = pos_phrase_score + pos_kw_score + pos_title_bonus
    total_neg = neg_phrase_score + neg_kw_score + neg_title_bonus
    total = total_pos + total_neg

    all_pos_hits = pos_phrase_hits + [h for h in pos_kw_hits if h not in pos_phrase_hits]
    all_neg_hits = neg_phrase_hits + [h for h in neg_kw_hits if h not in neg_phrase_hits]

    if total == 0:
        return SentimentResult("中立", 0.5, [], [])

    # ── 5. 判斷（差距需 > 20% 才給非中立） ────────────────────────────────
    pos_ratio = total_pos / total
    neg_ratio = total_neg / total

    if pos_ratio >= 0.6:
        return SentimentResult("正向", round(pos_ratio, 2), all_pos_hits, all_neg_hits)
    elif neg_ratio >= 0.6:
        return SentimentResult("負向", round(neg_ratio, 2), all_pos_hits, all_neg_hits)
    else:
        # 差距不足，中立
        confidence = max(pos_ratio, neg_ratio)
        return SentimentResult("中立", round(confidence, 2), all_pos_hits, all_neg_hits)


def batch_analyze(articles: list) -> list[tuple]:
    """Returns list of (article, SentimentResult) tuples."""
    return [(article, analyze_sentiment(article.title, article.summary))
            for article in articles]
