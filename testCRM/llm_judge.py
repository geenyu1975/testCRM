import json
from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_fixed

import config

_SYSTEM_PROMPT = """你是一位嚴格且客觀的客服品質檢驗員。
你的任務是評估「實際回答」是否能精確、完整且無幻覺地解答使用者的「問題」。

評分標準（1-5分）：
5 - 精準解決：回答直接針對問題，資訊正確完整，無多餘或錯誤內容
4 - 大致解決：主要問題有被回答，但細節略有不足或稍嫌冗餘
3 - 部分解決：觸及問題核心但有明顯遺漏，或答案模糊需使用者自行推敲
2 - 勉強相關：回答與問題有關聯，但未能有效解答，可能含有誤導性內容
1 - 答非所問：回答與問題無關、系統錯誤訊息、或明顯的幻覺內容

注意事項：
- 若實際回答包含「系統無效回應」、「無法回答」等錯誤訊息，直接給 1 分
- 嚴格檢視是否有捏造事實或無中生有的幻覺內容，發現則最高給 2 分
- 必須以 JSON 格式回應，禁止包含任何額外說明文字或 markdown 語法

輸出格式（嚴格遵守）：
{"score": <1-5的整數>, "reason": "<100字以內的中文說明>"}"""

_FALLBACK_RESULT = {"score": 1, "reason": "LLM 評分服務異常，無法完成評測。"}


class LLMJudge:
    def __init__(self, model: str = "gpt-4o-mini"):
        self.client = OpenAI(api_key=config.OPENAI_API_KEY)
        self.model = model

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
    def evaluate_answer(self, question: str, actual_answer: str) -> dict:
        user_message = (
            f"【使用者問題】\n{question}\n\n"
            f"【實際回答】\n{actual_answer}"
        )
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_message},
                ],
            )
            result = json.loads(response.choices[0].message.content)
            score = int(result.get("score", 1))
            reason = str(result.get("reason", ""))
            if not (1 <= score <= 5):
                raise ValueError(f"score 超出範圍：{score}")
            return {"score": score, "reason": reason}
        except Exception:
            return _FALLBACK_RESULT
