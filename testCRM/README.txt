================================================================
  智慧客服自動化評測系統 (Hybrid QA Evaluator)
  Smart Robot QA Evaluation System
================================================================

【系統簡介】
  以「雙引擎混合評測架構」對智慧客服系統進行全自動品質驗證：
  - BERT 引擎：BAAI/bge-reranker-base CrossEncoder，評估問答相關性（0~1分）
  - LLM 引擎：OpenAI GPT-4o-mini，進行主觀品質評判（1~5分）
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
  ├── generate_report.js    # 產製 Word 評測報告（第一批用）
  ├── generate_report2.js   # 產製 Word 評測報告（第二批用）
  │
  ├── input.csv             # 測試題目（欄位：「問題」或「題目」）
  └── evaluation_result.csv # 評測輸出（自動產生，勿手動編輯）

================================================================
【操作說明】
================================================================

▌ STEP 1：環境建置（首次使用）

  1-1. 確認 Python 版本（需 3.10 以上）
       python --version

  1-2. 建立虛擬環境
       python -m venv venv

  1-3. 啟動虛擬環境（Windows）
       venv\Scripts\activate
       （啟動後命令列前方會出現 (venv) 字樣）

  1-4. 安裝 Python 套件
       pip install -r requirements.txt
       （首次安裝需下載 PyTorch + 模型，約 5~10 分鐘）

  1-5. 安裝 Node.js 套件（Word 報告用，非必要）
       npm install

  ※ 首次執行 main.py 時，程式會自動從 HuggingFace 下載
     BAAI/bge-reranker-base 模型（約 1.1 GB），請確保網路順暢。
     下載後模型會快取於本機，後續啟動不需重新下載。

----------------------------------------------------------------

▌ STEP 2：設定環境變數

  2-1. 複製範本檔案
       copy .env.example .env

  2-2. 用文字編輯器開啟 .env，填入以下內容：

       OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
       LOCAL_BERT_MODEL_PATH=BAAI/bge-reranker-base
       SMART_ROBOT_API_KEY=（智慧客服系統 API 金鑰）
       SMART_ROBOT_API_URL=（智慧客服系統 API 端點）

  ※ .env 已列入 .gitignore，不會被推上 GitHub，請妥善保管。

----------------------------------------------------------------

▌ STEP 3：準備測試題目（input.csv）

  3-1. 建立 input.csv，格式範例：

       題目
       請問如何申請環境影響評估？
       廢棄物非法棄置要如何檢舉？
       空氣品質指標 AQI 超過多少應停止戶外活動？

  3-2. 注意事項：
       ・第一行為標題列，欄位名稱支援「問題」或「題目」兩種
       ・支援 UTF-8、UTF-8 BOM（Excel 存檔格式）、Big5 編碼
       ・空白行會自動跳過，不影響執行
       ・每筆題目建議為完整的問句，效果最佳
       ・意見、抱怨、讚美類文字非問句，客服系統無法回答，
         會被記錄為「無效回應（BERT=0, LLM=1）」

  3-3. 題目類型建議：
       ✓ 適合：「請問如何...？」「...需要哪些文件？」「...該向哪裡申請？」
       ✗ 不適合：「這個服務很好用」「為什麼都沒人處理」（意見/情緒類）

----------------------------------------------------------------

▌ STEP 4：執行評測

  4-1. 確認虛擬環境已啟動（命令列前方有 (venv)）
       若未啟動：venv\Scripts\activate

  4-2. 執行主程式
       python main.py

  4-3. 執行過程說明：
       ・程式啟動後會先載入 BERT 模型（約 30~60 秒）
       ・模型載入完成後，8 條執行緒同時開始處理題目
       ・終端機會即時顯示每題進度，格式如下：
         [15/100 15.0%] BERT=0.7309  LLM=5/5  請問如何申請...
       ・每完成一題即時寫入 evaluation_result.csv，不等全部完成才存檔

  4-4. 執行速度參考：
       ・題目均為問句：約 80~90 題/分鐘（8執行緒）
       ・含大量非問句：約 30~40 題/分鐘（Retry 機制觸發頻繁）

  4-5. 執行完畢後，終端機會顯示整體報告：
       =============================================
                  整體評測報告
       =============================================
         總題數          : 100 題
         平均 BERT 分數  : 0.7090
         平均 LLM 分數   : 4.52 / 5
         答對率 (>=4分)  : 91.2%
       =============================================

----------------------------------------------------------------

▌ STEP 5：中斷後續跑（斷點恢復）

  若程式因機器休眠、網路中斷或手動停止而中途結束，
  直接重新執行即可，程式會自動從中斷點繼續：

       python main.py

  啟動時會顯示：
       [斷點續跑] 偵測到已完成 XXX 題，自動略過。
       待處理：YYY 題 ／ 並行執行緒：8

  ※ 請勿手動修改 evaluation_result.csv，否則可能影響斷點偵測。

----------------------------------------------------------------

▌ STEP 6：查看評測結果

  6-1. 直接用 Excel 開啟 evaluation_result.csv
       （檔案含 BOM，Excel 開啟不會亂碼）

  6-2. 欄位說明：
       問題        ：輸入的測試題目
       實際回答    ：客服系統回傳的回答內容
       BERT_Score  ：0.0~1.0，問答相關性（0.7 以上為高度相關）
       LLM_Score   ：1~5 分，回答品質（4 分以上視為答對）
       LLM_Reason  ：GPT-4o-mini 評分理由（100 字以內）

  6-3. 執行統計分析腳本（選用）
       python analyze.py
       （輸出各分數分布、無效回應統計等詳細數字）

----------------------------------------------------------------

▌ STEP 7：產製 Word 評測報告（選用）

  7-1. 確認已安裝 Node.js 套件
       npm install

  7-2. 依需求執行對應腳本：
       node generate_report.js   # 純問句批次報告格式
       node generate_report2.js  # 混合題型報告格式（含效率分析）

  7-3. 報告輸出為 checkresult.docx，可直接用 Word 開啟。

================================================================
【常見問題排除】
================================================================

  Q：執行時出現 ModuleNotFoundError
  A：請確認虛擬環境已啟動（venv\Scripts\activate），
     再執行 pip install -r requirements.txt

  Q：執行時出現 openai.OpenAIError: Missing credentials
  A：請確認 .env 檔案存在且 OPENAI_API_KEY 已正確填入。

  Q：BERT 模型下載很慢或失敗
  A：若公司防火牆封鎖 HuggingFace，可手動下載模型後，
     將 .env 中的 LOCAL_BERT_MODEL_PATH 改為本機路徑：
     LOCAL_BERT_MODEL_PATH=C:\models\bge-reranker-base

  Q：客服 API SSL 憑證錯誤
  A：程式已設定 verify=False 關閉 SSL 驗證，若仍有問題
     請確認 SMART_ROBOT_API_URL 是否正確。

  Q：執行速度很慢（每分鐘不到 10 題）
  A：可能原因：
     (1) input.csv 含大量非問句，頻繁觸發 Retry（正常現象）
     (2) 客服 API 伺服器回應慢，可調整 api_client.py 的 timeout
     (3) OpenAI API 達到 Rate Limit，tenacity 會自動重試

  Q：evaluation_result.csv 用 Excel 開啟後中文是亂碼
  A：請確認使用「開啟舊檔」而非直接雙擊，
     或選擇「資料 > 從文字/CSV 匯入」並設定編碼為 UTF-8。

  Q：想重新跑全部題目（不要續跑）
  A：刪除 evaluation_result.csv 後重新執行 main.py 即可。

================================================================
【系統需求】
================================================================

  Python          >= 3.10
  sentence-transformers >= 3.0.0
  openai          >= 1.30.0
  tenacity        >= 8.2.0
  python-dotenv   >= 1.0.0
  Node.js         >= 18.0（Word 報告用）
  docx            >= 9.0.0（Word 報告用）
  磁碟空間        >= 3 GB（含模型快取）
  記憶體          >= 4 GB（建議 8 GB 以上）

================================================================
  GitHub：https://github.com/geenyu1975/testCRM
================================================================
