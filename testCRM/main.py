import csv
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

# 強制 stdout 使用 utf-8，避免 Windows cp950 編碼崩潰
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from api_client import SmartRobotClient
from bert_scorer import BertEvaluator
from llm_judge import LLMJudge
from data_handler import load_test_cases

_BASE        = os.path.dirname(os.path.abspath(__file__))
INPUT_PATH   = os.path.join(_BASE, "input.csv")
OUTPUT_PATH  = os.path.join(_BASE, "evaluation_result.csv")

_FIELDNAMES      = ["問題", "實際回答", "BERT_Score", "LLM_Score", "LLM_Reason"]
_INVALID_SIGNALS = ("系統無效回應", "連線失敗")
MAX_WORKERS      = 8   # 並行執行緒數，可依網路狀況調整


# ── 工具函式 ──────────────────────────────────────────────────

def is_invalid_response(answer: str) -> bool:
    if not answer or not answer.strip():
        return True
    return any(signal in answer for signal in _INVALID_SIGNALS)


def load_completed_questions(output_path: str) -> set:
    """
    讀取已寫入 CSV 的題目集合，供斷點續跑比對使用。
    若 CSV 損毀或不存在，安全回傳空集合。
    """
    done = set()
    if not os.path.exists(output_path):
        return done
    try:
        with open(output_path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                q = row.get("問題", "").strip()
                if q:
                    done.add(q)
        print(f"[斷點續跑] 偵測到已完成 {len(done)} 題，自動略過。", flush=True)
    except Exception as e:
        print(f"[警告] 讀取舊結果失敗，將從頭開始：{e}", flush=True)
    return done


def ensure_output_header(output_path: str) -> bool:
    """
    確認輸出 CSV 是否已有標題列。
    回傳 True 表示需要寫入標題（新檔或空檔）。
    """
    if not os.path.exists(output_path):
        return True
    with open(output_path, encoding="utf-8-sig") as f:
        return f.read(10).strip() == ""


# ── 單題處理 ──────────────────────────────────────────────────

def process_one(question: str, robot: SmartRobotClient,
                bert_evaluator: BertEvaluator, llm_judge: LLMJudge) -> dict:
    """處理單一題目，回傳結果 dict。所有例外皆在此吸收。"""
    try:
        actual_answer = robot.ask_question(question)

        if is_invalid_response(actual_answer):
            return {
                "問題": question,
                "實際回答": actual_answer or "（無回應）",
                "BERT_Score": 0.0,
                "LLM_Score": 1,
                "LLM_Reason": "無效回應：客服 API 未回傳有效內容，略過評測。",
            }

        bert_score = bert_evaluator.calculate_relevance(question, actual_answer)
        llm_result = llm_judge.evaluate_answer(question, actual_answer)

        return {
            "問題": question,
            "實際回答": actual_answer,
            "BERT_Score": bert_score,
            "LLM_Score": llm_result["score"],
            "LLM_Reason": llm_result["reason"],
        }

    except Exception as e:
        # 任何未預期例外：記錄後回傳失敗結果，不中斷整體流程
        return {
            "問題": question,
            "實際回答": f"[例外] {e}",
            "BERT_Score": 0.0,
            "LLM_Score": 1,
            "LLM_Reason": f"程式例外：{str(e)[:80]}",
        }


# ── 主流程 ────────────────────────────────────────────────────

def main():
    print("載入模型與服務中...", flush=True)
    robot          = SmartRobotClient()
    bert_evaluator = BertEvaluator()
    llm_judge      = LLMJudge()

    # 載入題目（空白行已在 data_handler 過濾）
    questions = load_test_cases(INPUT_PATH)
    total     = len(questions)
    print(f"input.csv 有效題數：{total} 題", flush=True)

    # 斷點續跑：排除已完成題目
    completed = load_completed_questions(OUTPUT_PATH)
    remaining = [q for q in questions if q not in completed]
    done_count = threading.local()

    already_done = len(completed)
    print(f"待處理：{len(remaining)} 題 ／ 並行執行緒：{MAX_WORKERS}\n", flush=True)

    if not remaining:
        print("所有題目已完成，無需重跑。", flush=True)
        _print_summary(OUTPUT_PATH)
        return

    # 執行緒共用計數器與寫入鎖
    counter    = {"n": already_done}
    write_lock = threading.Lock()
    need_header = ensure_output_header(OUTPUT_PATH)

    def write_row(row: dict) -> None:
        with write_lock:
            nonlocal need_header
            with open(OUTPUT_PATH, "a", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=_FIELDNAMES, extrasaction="ignore")
                if need_header:
                    writer.writeheader()
                    need_header = False
                writer.writerow(row)
            counter["n"] += 1
            n   = counter["n"]
            pct = n / total * 100
            q_preview = row["問題"][:20]
            print(
                f"[{n}/{total} {pct:.1f}%] "
                f"BERT={row['BERT_Score']:.4f}  LLM={row['LLM_Score']}/5  "
                f"{q_preview}...",
                flush=True,
            )

    # 並行執行
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(process_one, q, robot, bert_evaluator, llm_judge): q
            for q in remaining
        }
        for future in as_completed(futures):
            row = future.result()   # process_one 已吸收所有例外，不會 raise
            write_row(row)

    print(f"\n評測結果已匯出：{OUTPUT_PATH}", flush=True)
    _print_summary(OUTPUT_PATH)


def _print_summary(output_path: str) -> None:
    """讀取完整 CSV 印出統計報告。"""
    results = []
    with open(output_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            results.append(row)

    n = len(results)
    if n == 0:
        print("（無資料可統計）")
        return

    avg_bert  = sum(float(r["BERT_Score"]) for r in results) / n
    avg_llm   = sum(int(r["LLM_Score"])    for r in results) / n
    pass_rate = sum(1 for r in results if int(r["LLM_Score"]) >= 4) / n * 100

    print("=" * 45)
    print("           整體評測報告")
    print("=" * 45)
    print(f"  總題數          : {n} 題")
    print(f"  平均 BERT 分數  : {avg_bert:.4f}")
    print(f"  平均 LLM 分數   : {avg_llm:.2f} / 5")
    print(f"  答對率 (>=4分)  : {pass_rate:.1f}%")
    print("=" * 45)


if __name__ == "__main__":
    main()
