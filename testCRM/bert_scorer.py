import math
from sentence_transformers import CrossEncoder

import config


class BertEvaluator:
    def __init__(self):
        self.model = CrossEncoder(config.LOCAL_BERT_MODEL_PATH)

    def calculate_relevance(self, question: str, actual_answer: str) -> float:
        raw_score = self.model.predict([(question, actual_answer)])
        normalized = 1.0 / (1.0 + math.exp(-float(raw_score[0])))
        return round(max(0.0, min(1.0, normalized)), 4)
