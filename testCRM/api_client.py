import urllib.parse
import urllib3
import requests
from tenacity import retry, stop_after_attempt, wait_fixed

import config

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_FALLBACK = "系統無效回應或連線失敗"


class SmartRobotClient:
    def __init__(self):
        self.api_url = config.SMART_ROBOT_API_URL
        self.api_key = config.SMART_ROBOT_API_KEY

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
    def ask_question(self, question: str) -> str:
        encoded_q = urllib.parse.quote(question, safe="")
        params = {
            "id": "test1",
            "q": encoded_q,
            "apikey": self.api_key,
            "ch": "web",
        }
        try:
            response = requests.get(
                self.api_url, params=params, verify=False, timeout=15
            )
            response.raise_for_status()
            return self._parse_response(response.json())
        except Exception:
            return _FALLBACK

    def _parse_response(self, data: dict) -> str:
        try:
            if "output" in data and data["output"]:
                return data["output"]

            rm = data.get("rm", {})
            messages = rm.get("messages", [])
            if messages:
                msg = messages[0]
                return msg.get("html") or msg.get("text") or _FALLBACK

            return _FALLBACK
        except Exception:
            return _FALLBACK
