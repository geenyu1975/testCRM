import csv
from typing import Dict, List


def load_test_cases(file_path: str) -> List[str]:
    """
    讀取 input.csv，自動偵測 utf-8 / big5 編碼。
    自動跳過空白行、空白問題，回傳「問題」欄位的字串清單。
    """
    for encoding in ("utf-8-sig", "utf-8", "big5"):
        try:
            with open(file_path, newline="", encoding=encoding) as f:
                reader = csv.DictReader(f)
                rows = list(reader)

            if not rows:
                return []

            # 支援「問題」或「題目」欄位名稱
            col = None
            for candidate in ("問題", "題目"):
                if candidate in rows[0]:
                    col = candidate
                    break
            if col is None:
                raise ValueError(
                    f"CSV 缺少必要欄位（需含「問題」或「題目」），實際欄位：{list(rows[0].keys())}"
                )

            questions = []
            skipped_blank = 0
            for i, r in enumerate(rows, start=2):   # start=2：第1行為標題
                q = r.get(col, "").strip()
                if not q:
                    skipped_blank += 1
                    continue
                questions.append(q)

            if skipped_blank:
                print(f"[data_handler] 跳過 {skipped_blank} 筆空白行", flush=True)

            return questions

        except (UnicodeDecodeError, LookupError):
            continue

    raise RuntimeError(f"無法以 utf-8 或 big5 讀取檔案：{file_path}")


def save_evaluation_results(results: List[Dict], output_path: str) -> None:
    """
    將評測結果寫出為 CSV（含 BOM），欄位固定為：
    問題、實際回答、BERT_Score、LLM_Score、LLM_Reason
    """
    if not results:
        return

    fieldnames = ["問題", "實際回答", "BERT_Score", "LLM_Score", "LLM_Reason"]
    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)
