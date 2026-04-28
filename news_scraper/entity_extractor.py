"""
實體提取模組：使用 Claude Haiku 從今日新聞摘要中提取關鍵人物與政策焦點。
輸出結果供 social_scraper.py 進行精準社群追蹤。

需要在 .env 中設定 ANTHROPIC_API_KEY。
"""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path


# ── 資料模型 ──────────────────────────────────────────────────────────────────

@dataclass
class EntityResult:
    """實體提取結果。"""
    persons: list[str] = field(default_factory=list)        # 人物實體（如彭啓明、立委姓名）
    policy_focuses: list[str] = field(default_factory=list) # 政策焦點（如碳費爭議、空污管制）

    def is_empty(self) -> bool:
        return not self.persons and not self.policy_focuses


# ── Prompt 設計 ───────────────────────────────────────────────────────────────

_EXTRACT_SYSTEM = (
    "你是台灣環境政策輿情分析師。"
    "請從新聞標題與摘要中提取關鍵資訊，只回傳 JSON，不要任何說明文字。"
)

_EXTRACT_TEMPLATE = """\
以下是今日環境新聞清單（共 {n} 則）：

{news_list}

請提取：
1. 人物或環境保護團體（persons）：出現在新聞中的具體人名，或是環境保護相關組織團體名稱。
   - 人名：只取真實姓名（2-4 字），不要職稱，如「彭啓明」「賴清德」
   - 環保團體：取完整名稱，如「綠色和平」「地球公民基金會」「台灣環境資訊協會」「環境法律人協會」
   - 最多 8 個，人名與團體名稱合計，優先取出現最頻繁者
2. 政策焦點（policy_focuses）：從上述新聞中提取最多 6 個最具爭議性或最受關注的政策議題短語（4-8 字）。

只回傳以下格式的純 JSON：
{{
  "persons": ["彭啓明", "綠色和平", "賴清德"],
  "policy_focuses": ["碳費費率爭議", "空污總量管制"]
}}"""


# ── API 金鑰載入 ──────────────────────────────────────────────────────────────

def _load_anthropic_key() -> str | None:
    """從 os.environ 或 .env 讀取 ANTHROPIC_API_KEY。"""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY"):
                _, _, val = line.partition("=")
                val = val.strip().strip('"').strip("'")
                if val:
                    return val
    return None


# ── 主函式 ────────────────────────────────────────────────────────────────────

def extract_entities(
    articles: list,
    api_key: str | None = None,
) -> EntityResult:
    """
    使用 Claude Haiku 從今日新聞中提取關鍵人物與政策焦點。

    Parameters
    ----------
    articles : list[NewsArticle] 或 list[(NewsArticle, SentimentResult)]
    api_key  : ANTHROPIC_API_KEY（None 則從 .env 讀取）

    Returns
    -------
    EntityResult（失敗時回傳空結果，不中斷主流程）
    """
    if api_key is None:
        api_key = _load_anthropic_key()

    if not api_key:
        print("[entity_extractor] ANTHROPIC_API_KEY 未設定，略過實體提取")
        print("                  請在 .env 中加入：ANTHROPIC_API_KEY=sk-ant-...")
        return EntityResult()

    try:
        import anthropic
    except ImportError:
        print("[entity_extractor] anthropic 套件未安裝，略過實體提取")
        print("                  安裝指令：pip install anthropic")
        return EntityResult()

    # 支援直接傳入 articles 或 (article, sentiment) tuples
    raw_articles = []
    for item in articles:
        if isinstance(item, tuple):
            raw_articles.append(item[0])
        else:
            raw_articles.append(item)

    if not raw_articles:
        return EntityResult()

    # 建立新聞清單字串（最多 30 則，避免超出 token 上限）
    news_lines = []
    for i, a in enumerate(raw_articles[:30], 1):
        line = f"{i}. {a.title}"
        if a.summary:
            line += f" — {a.summary[:60]}"
        news_lines.append(line)

    prompt = _EXTRACT_TEMPLATE.format(
        n=len(news_lines),
        news_list="\n".join(news_lines),
    )

    try:
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model="claude-haiku-4-5",
            max_tokens=512,
            system=_EXTRACT_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = message.content[0].text.strip()

        # 移除可能的 markdown 圍欄
        raw = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("`").strip()
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("回應中找不到 JSON 物件")

        data = json.loads(raw[start: end + 1])
        persons = [str(p).strip() for p in data.get("persons", []) if str(p).strip()][:8]
        focuses = [str(f).strip() for f in data.get("policy_focuses", []) if str(f).strip()][:6]

        print(f"[entity_extractor] ✓ 人物：{persons}")
        print(f"[entity_extractor] ✓ 政策焦點：{focuses}")
        return EntityResult(persons=persons, policy_focuses=focuses)

    except Exception as e:
        print(f"[entity_extractor] 實體提取失敗（不影響主流程）：{type(e).__name__}: {e}")
        return EntityResult()
