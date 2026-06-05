# testCRM 專案狀態與架構

## 專案定位
智慧客服自動化評測系統（Hybrid QA Evaluator），以雙引擎混合架構評估環保局智慧客服系統的回答品質。

## 技術架構

### 雙引擎評測
| 引擎 | 模型 | 功能 | 輸出 |
|------|------|------|------|
| BERT | BAAI/bge-reranker-base (CrossEncoder) | 問答相關性 | 0.0–1.0 |
| LLM | GPT-4o-mini (OpenAI) | 主觀品質評判 | 1–5 分 + 理由 |

### 核心模組
- `config.py`：環境變數集中管理（OPENAI_API_KEY, LOCAL_BERT_MODEL_PATH, SMART_ROBOT_API_KEY/URL）
- `data_handler.py`：CSV 讀寫，支援 utf-8/big5，欄位名稱兼容「問題」與「題目」，自動跳過空白行
- `api_client.py`：SmartRobotClient，URL encode 問題，verify=False，tenacity retry 3次×2秒
- `bert_scorer.py`：BertEvaluator，CrossEncoder.predict → Sigmoid 正規化
- `llm_judge.py`：LLMJudge，JSON mode，temperature=0，evaluate_answer(question, actual_answer)
- `main.py`：ThreadPoolExecutor 8執行緒，即時寫入CSV，斷點續跑，stdout utf-8強制

### 輸入/輸出
- 輸入：`input.csv`（欄位「問題」或「題目」，支援多種編碼）
- 輸出：`evaluation_result.csv`（BOM utf-8-sig，欄位：問題/實際回答/BERT_Score/LLM_Score/LLM_Reason）

## 執行方式
```powershell
cd D:\claude\AI_Agent\testCRM
.\venv\Scripts\python main.py
# 斷點續跑：直接重新執行即可，自動偵測已完成題目
```

## 評測結果摘要

### 第一批（26,336 題，純問句）
- 平均 BERT：0.7090　平均 LLM：4.52/5　答對率：91.2%
- 無效回應：1,672 題（6.3%）　答非所問：274 題（1.0%）
- 執行速度：~83 題/分鐘（8執行緒）

### 第二批（1,100 題，問句+意見/情緒混合，2+8結構）
- 整體：平均 BERT：0.2336　平均 LLM：1.71/5　答對率：18.7%
- 有效題目（排除無效）：平均 BERT：0.6688　平均 LLM：4.08/5　答對率：81.4%
- 無效回應：847 題（77.0%，主因為非問句型輸入）
- 執行速度：~37 題/分鐘（受 Retry 影響）

### 關鍵發現
- 客服系統僅能回應問句型輸入，意見/抱怨/讚美類直接觸發無效回應
- Retry 3次×2秒在高無效率情境下造成顯著效率瓶頸
- 有效題目品質兩批皆穩定（約 81–91% 答對率）

## 已知問題與待辦
- [ ] api_client.py Retry 參數可優化為 2次×1秒（節省無效回應等待）
- [ ] 可加入問句前置過濾（含「嗎」「如何」「哪裡」等關鍵字判斷）
- [ ] generate_report.js / generate_report2.js 可整併為單一可配置版本

## GitHub
- Repo：https://github.com/geenyu1975/testCRM
- Branch：main
- 排除：.env, venv/, node_modules/, __pycache__/, *.csv, *.docx

## 相依套件
- Python：python-dotenv, requests, urllib3, tenacity, sentence-transformers, openai, numpy, torch
- Node.js：docx@9.x（Word 報告產製）
