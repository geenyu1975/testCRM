================================================================
  智慧客服自動化評測系統 (Hybrid QA Evaluator)
  Smart Robot QA Evaluation System
================================================================

【系統簡介】
  以「雙引擎混合評測架構」對智慧客服系統進行全自動品質驗證：
  - BERT 引擎：BAAI/bge-reranker-base CrossEncoder，評估問答相關性
  - LLM 引擎：OpenAI GPT-4o-mini，進行主觀品質評判（1-5 分）
  支援大規模批次評測、斷點續跑、8 執行緒並行加速。

----------------------------------------------------------------
【目錄結構】
----------------------------------------------------------------
  testCRM/
  ├── .env.example          # 環境變數範本（複製為 .env 後填入金鑰）
  ├── .env                  # 實際金鑰（勿上版控）
  ├── .gitignore            # 排除敏感檔案
  ├── requirements.txt      # Python 套件清單
  ├── package.json          # Node.js 套件（產製 Word 報告用）
  │
  ├── config.py             # 集中管理所有環境變數
  ├── data_handler.py       # CSV 讀寫（自動偵測編碼、跳過空白行）
  ├── api_client.py         # 智慧客服 API 呼叫（含 Retry 機制）
  ├── bert_scorer.py        # CrossEncoder 語意相關性評分
  ├── llm_judge.py          # GPT-4o-mini 主觀品質評判
  ├── main.py               # 主流程（並行評測 + 即時寫入 + 斷點續跑）
  │
  ├── analyze.py            # 評測結果統計分析腳本
  ├── generate_report.js    # 產製 Word 評測報告（第一批）
  ├── generate_report2.js   # 產製 Word 評測報告（第二批）
  │
  ├── input.csv             # 測試題目（欄位：「問題」或「題目」）
  └── evaluation_result.csv # 評測輸出（欄位：問題/實際回答/BERT_Score/LLM_Score/LLM_Reason）

----------------------------------------------------------------
【快速開始】
----------------------------------------------------------------

1. 建立虛擬環境並安裝套件
   python -m venv venv
   venv\Scripts\activate           (Windows)
   pip install -r requirements.txt

2. 設定環境變數
   copy .env.example .env
   # 編輯 .env，填入 OPENAI_API_KEY 等金鑰

3. 準備測試題目
   # input.csv 需含「問題」或「題目」欄位
   # 支援 UTF-8、UTF-8 BOM、Big5 編碼
   # 空白行自動跳過

4. 執行評測
   python main.py

5. 產製 Word 報告（需先 npm install）
   npm install
   node generate_report.js

----------------------------------------------------------------
【斷點續跑機制】
----------------------------------------------------------------
  程式每完成一題即時寫入 evaluation_result.csv。
  若中途中斷（休眠、關機），重新執行 main.py 會自動偵測
  已完成題目並從斷點繼續，不重複作業。

----------------------------------------------------------------
【評測輸出欄位說明】
----------------------------------------------------------------
  問題        : 輸入題目
  實際回答    : 客服系統回傳的回答內容
  BERT_Score  : 0.0-1.0，問答相關性（越高越相關）
  LLM_Score   : 1-5 分，回答品質（4 分以上為答對）
  LLM_Reason  : GPT-4o-mini 給分理由（100 字以內）

----------------------------------------------------------------
【環境變數說明】
----------------------------------------------------------------
  OPENAI_API_KEY        : OpenAI API 金鑰
  LOCAL_BERT_MODEL_PATH : CrossEncoder 模型路徑（預設 BAAI/bge-reranker-base）
  SMART_ROBOT_API_KEY   : 智慧客服系統 API 金鑰
  SMART_ROBOT_API_URL   : 智慧客服系統 API 端點

----------------------------------------------------------------
【主要套件版本需求】
----------------------------------------------------------------
  Python          >= 3.10
  sentence-transformers >= 3.0.0
  openai          >= 1.30.0
  tenacity        >= 8.2.0
  python-dotenv   >= 1.0.0
  Node.js         >= 18.0 （報告產製用）
  docx            >= 9.0.0（報告產製用）

================================================================
