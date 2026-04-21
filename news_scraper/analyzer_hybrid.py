"""
方案三：BERT + 規則式混合情緒分析引擎
===========================================

架構：
  標題 + 摘要
      ↓ 行政短語遮蔽
      ├─→ BERT（Erlangshen-Roberta-110M）→ bert_score ∈ [-1, +1]
      └─→ 規則引擎（方案一）           → rule_score ∈ [-1, +1]
                 ↓ 加權合併：BERT × 0.6 + 規則 × 0.4
                 ↓ 閾值判斷
                 最終情緒標籤

BERT 不可用時（未安裝 transformers / 網路問題）自動退回純規則式（方案一），
行為與 analyzer.py 完全一致，無任何功能損失。
"""

# ── 常數（完全沿用 analyzer.py，不重複定義） ──────────────────────────────────
from analyzer import (
    NEUTRAL_ADMIN_PHRASES,
    POSITIVE_PHRASES, NEGATIVE_PHRASES,
    POSITIVE_KEYWORDS, NEGATIVE_KEYWORDS,
    SentimentResult,
    _mask_admin_phrases, _score_phrases, _score_keywords,
)

# ── 超參數 ────────────────────────────────────────────────────────────────────

BERT_MODEL    = "IDEA-CCNL/Erlangshen-Roberta-110M-Sentiment"
BERT_WEIGHT   = 0.6    # BERT 處理語境
RULE_WEIGHT   = 0.4    # 規則引擎處理領域修正
POS_THRESHOLD =  0.20  # combined >  此值 → 正向（提高至 0.20 避免弱正向誤判）
NEG_THRESHOLD = -0.20  # combined <  此值 → 負向

# ── 混合引擎補充詞彙（不改動 analyzer.py，僅在混合模式使用） ─────────────────
# 這些詞在真實執法/處罰報導中高度可靠，但太口語或太窄不適合一般規則式
EXTRA_NEGATIVE_PHRASES = [
    "違者最高罰", "最高罰", "裁處罰鍰", "開立罰單",
    "專案督察", "強制停工", "停止操作",
]
EXTRA_NEGATIVE_KEYWORDS = [
    "違者", "裁罰", "停業",
]

# ── BERT 懶載（Process 內 singleton） ─────────────────────────────────────────

_bert_pipe: object | None = None    # transformers pipeline
_bert_available: bool | None = None # None=尚未嘗試, True=可用, False=不可用


def _load_bert():
    """首次呼叫時嘗試載入 BERT，之後直接回傳快取結果。"""
    global _bert_pipe, _bert_available
    if _bert_available is not None:
        return _bert_pipe
    try:
        from transformers import pipeline as hf_pipeline
        print(f"[analyzer_hybrid] 載入 BERT 模型：{BERT_MODEL}")
        print("[analyzer_hybrid] 首次使用將自動下載模型（約 400 MB），請稍候...")
        _bert_pipe = hf_pipeline(
            "sentiment-analysis",
            model=BERT_MODEL,
            truncation=True,
            max_length=512,
        )
        _bert_available = True
        print("[analyzer_hybrid] ✓ BERT 模型載入完成，啟用混合式分析（方案三）")
    except Exception as e:
        print(f"[analyzer_hybrid] BERT 載入失敗，退回純規則式（方案一）：{e}")
        _bert_available = False
    return _bert_pipe


def is_bert_available() -> bool:
    """回傳 BERT 是否已成功載入（觸發懶載）。"""
    _load_bert()
    return bool(_bert_available)


def get_analyzer_mode() -> str:
    """
    回傳目前分析器模式，不觸發 BERT 載入。
    "hybrid" | "rule" | "pending"（尚未初始化）
    """
    if _bert_available is None:
        return "pending"
    return "hybrid" if _bert_available else "rule"


# ── BERT 推論 ─────────────────────────────────────────────────────────────────

def _bert_score(text: str) -> float | None:
    """
    呼叫 BERT，回傳連續分數：
      +1.0 = 極正向，-1.0 = 極負向，None = 推論失敗。
    """
    pipe = _load_bert()
    if pipe is None:
        return None
    try:
        result = pipe(text[:800])[0]          # 截至前 800 字元，避免超過 token 上限
        label  = result["label"].lower()
        score  = float(result["score"])

        # 支援多種 label 命名慣例
        if label in ("positive", "正面", "pos", "label_1", "1"):
            return score
        elif label in ("negative", "負面", "neg", "label_0", "0"):
            return -score
        else:
            print(f"[analyzer_hybrid] 未知 BERT label：{label!r}，略過本筆")
            return None
    except Exception as e:
        print(f"[analyzer_hybrid] BERT inference 失敗：{e}")
        return None


# ── 規則引擎（正規化版） ───────────────────────────────────────────────────────

def _rule_score_normalized(
    title: str, summary: str
) -> tuple[float, list, list]:
    """
    執行規則式情緒分析，回傳正規化到 [-1, +1] 的分數及命中詞。
    邏輯與 analyzer.py 完全一致，僅在最後加正規化步驟。
    """
    full_text = title + " " + summary

    # 正向：短語 + 單詞（沿用方案一詞庫）
    pos_ph_score, pos_ph_hits = _score_phrases(full_text, POSITIVE_PHRASES)
    pos_kw_score, pos_kw_hits = _score_keywords(full_text, POSITIVE_KEYWORDS)

    # 負向：短語 + 單詞（方案一詞庫 + 混合補充詞彙）
    neg_ph_score, neg_ph_hits = _score_phrases(
        full_text, NEGATIVE_PHRASES + EXTRA_NEGATIVE_PHRASES)
    neg_kw_score, neg_kw_hits = _score_keywords(
        full_text, NEGATIVE_KEYWORDS + EXTRA_NEGATIVE_KEYWORDS)

    # 標題加重（全文已含標題，額外再加 ×2 = 共 ×3）
    pos_t_ph, _ = _score_phrases(title, POSITIVE_PHRASES)
    pos_t_kw, _ = _score_keywords(title, POSITIVE_KEYWORDS)
    neg_t_ph, _ = _score_phrases(title, NEGATIVE_PHRASES + EXTRA_NEGATIVE_PHRASES)
    neg_t_kw, _ = _score_keywords(title, NEGATIVE_KEYWORDS + EXTRA_NEGATIVE_KEYWORDS)

    total_pos = pos_ph_score + pos_kw_score + (pos_t_ph + pos_t_kw) * 2
    total_neg = neg_ph_score + neg_kw_score + (neg_t_ph + neg_t_kw) * 2
    total     = total_pos + total_neg

    all_pos = pos_ph_hits + [h for h in pos_kw_hits if h not in pos_ph_hits]
    all_neg = neg_ph_hits + [h for h in neg_kw_hits if h not in neg_ph_hits]

    if total == 0:
        return 0.0, all_pos, all_neg

    # 正規化：(pos - neg) / (pos + neg)  ∈ [-1, +1]
    return (total_pos - total_neg) / total, all_pos, all_neg


# ── 混合分析主函式 ────────────────────────────────────────────────────────────

def analyze_sentiment(title: str, summary: str) -> SentimentResult:
    """
    混合情緒分析（方案三）。

    流程：
    1. 行政短語遮蔽（兩個引擎共用）
    2. BERT 推論 → bert_score
    3. 若 BERT 不可用 → 直接退回方案一（analyzer.py）
    4. 規則引擎推論 → rule_score（正規化）
    5. 加權合併：combined = BERT×0.6 + Rule×0.4
    6. 閾值判斷 → 最終情緒標籤
    """
    # ── 1. 行政短語遮蔽 ──────────────────────────────────────────────────────
    m_title   = _mask_admin_phrases(title)
    m_summary = _mask_admin_phrases(summary)

    # ── 2. BERT 推論 ─────────────────────────────────────────────────────────
    bert_raw = _bert_score(m_title + " " + m_summary)

    # ── 3. BERT 不可用：退回純規則式 ─────────────────────────────────────────
    if bert_raw is None:
        from analyzer import analyze_sentiment as _rule_only
        return _rule_only(title, summary)

    # ── 4. 規則引擎推論（正規化） ─────────────────────────────────────────────
    rule_score, pos_hits, neg_hits = _rule_score_normalized(m_title, m_summary)

    # ── 5. 加權合併 ───────────────────────────────────────────────────────────
    combined = BERT_WEIGHT * bert_raw + RULE_WEIGHT * rule_score

    # ── 6. 動態閾值：規則引擎無領域命中時要求 BERT 更高信心度 ────────────────
    #   原因：BERT 對行政公告中的「發布」「修正」等詞有正向偏誤，
    #         需要規則引擎的領域知識做校正。
    #         若規則引擎完全靜默（|rule_score| ≤ 0.1），
    #         代表文章可能是中立行政通知，須要求 BERT 更高門檻。
    has_rule_signal = abs(rule_score) > 0.1
    pos_thr =  POS_THRESHOLD if has_rule_signal else 0.55
    neg_thr =  NEG_THRESHOLD if has_rule_signal else -0.55

    if combined > pos_thr:
        label      = "正向"
        confidence = round(min(combined, 1.0), 2)
    elif combined < neg_thr:
        label      = "負向"
        confidence = round(min(-combined, 1.0), 2)
    else:
        # 越靠近 0 越確定是中立
        label      = "中立"
        confidence = round(max(0.5, 1.0 - abs(combined) / max(pos_thr, 0.01) * 0.5), 2)

    return SentimentResult(label, confidence, pos_hits, neg_hits)


# ── 批次分析（與 analyzer.py 相同介面） ──────────────────────────────────────

def batch_analyze(articles: list) -> list[tuple]:
    """回傳 list[(article, SentimentResult)]，介面與 analyzer.py 完全相同。"""
    return [
        (article, analyze_sentiment(article.title, article.summary))
        for article in articles
    ]
