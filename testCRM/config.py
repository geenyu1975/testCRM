import os
from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")

LOCAL_BERT_MODEL_PATH: str = os.getenv(
    "LOCAL_BERT_MODEL_PATH", "BAAI/bge-reranker-base"
)

SMART_ROBOT_API_KEY: str = os.getenv("SMART_ROBOT_API_KEY", "8957f4c4b413c6c0b476")

SMART_ROBOT_API_URL: str = os.getenv(
    "SMART_ROBOT_API_URL", "https://10.0.99.7/wise/1/qa/ask"
)
