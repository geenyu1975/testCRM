# 環境政策輿情分析系統 — 專案記憶

## 專案目的
自動爬梳台灣環境政策新聞（環境部、碳費、空汙等），進行情緒分析，產出每日輿情報告，並透過瀏覽器介面操作。

## 執行方式
```bash
cd D:\claude\AI_Agent\news_scraper
python server.py          # 啟動後端，開啟 http://localhost:8000
python main.py            # 單次爬梳（不啟動 server 時用）
```

## 檔案結構
```
news_scraper/
├── server.py             # FastAPI 後端（主入口，port 8000）
├── main.py               # 爬梳流程主程式（scrape→filter→dedup→analyze→report）
├── scraper.py            # 新聞爬取（Perplexity AI + Google News RSS）
├── analyzer.py           # 情緒分析引擎（方案一：強化規則式）
├── analyzer_hybrid.py    # 情緒分析引擎（方案三：BERT+規則混合，2026-04-22 新增）
├── reporter.py           # Markdown 報告產生器（每日爬梳用）
├── reporter_moenv.py     # 仿環境部格式輿情報告產生器（2026-04-21 新增）
├── config.json           # 使用者設定的關鍵字（由前端介面寫入，目前 60 個）
├── .env                  # PERPLEXITY_API_KEY（不納入 git）
├── 操作說明.docx          # 前台介面操作說明文件（2026-04-22 新增）
├── static/
│   └── index.html        # Alpine.js + Tailwind 前端介面
├── runs/                 # 每次爬梳原始資料（不納入 git）
│   ├── YYYY-MM-DD_HHMMSS.json        # 文章列表
│   └── YYYY-MM-DD_HHMMSS_meta.json   # 統計摘要
└── reports/              # Markdown 報告（不納入 git）
    ├── YYYY-MM-DD_HHMMSS_report.md
    └── YYYY-MM-DD_to_YYYY-MM-DD_moenv_report.md
```

## GitHub
- Repo：https://github.com/geenyu1975/env-news-scraper（Private）
- 帳號：geenyu1975 / email：geenyu1975@gmail.com
- PAT 存於本機環境，推送指令：`git push origin main`

---

## 爬梳架構（scraper.py）

### 關鍵字與查詢完全連動（2026-04-21 修正）
- 關鍵字存於 `config.json`，由 `get_keywords()` 讀取
- **`build_perplexity_queries(keywords, batch_size=4)`**：每 4 個關鍵字組一個 Perplexity 查詢
  - 格式：`"台灣{KW1}、{KW2}、{KW3}、{KW4}最新新聞"`
- **`build_rss_sources(keywords, batch_size=3)`**：每 3 個關鍵字組一個 Google News RSS URL
- 修正前：PERPLEXITY_QUERIES 和 RSS_SOURCES 皆為硬寫常數，與 config.json 完全脫鉤

### 流程
1. Perplexity AI（sonar model）+ Google News RSS **並行**執行
2. 合併 → 去重（URL 精確比對 + 標題前 30 字模糊比對）
3. 過濾 48 小時內新聞（`filter_today(hours=48)`），同時排除未來日期文章（2026-04-23 修正）
4. 跨次比對：同 URL 但摘要不同 → 標記 `is_updated=True` 保留；完全相同或標題相似 → 略過

### `filter_today` 雙向過濾（2026-04-23 修正）
- **下界**：cutoff = now − 48h，捨棄超過 48 小時的舊聞
- **上界**：future_limit = now + 2h，捨棄未來日期文章（Perplexity 偶爾回傳錯誤日期）
- 捨棄時印出 log，例如：`[scraper] 捨棄未來日期新聞（2026-04-30）：標題...`

### 資料儲存
- 每次爬梳儲存 `runs/YYYY-MM-DD_HHMMSS.json`（所有文章）
- 同時儲存 `runs/YYYY-MM-DD_HHMMSS_meta.json`（pos/neu/neg 統計）
- `load_previous_48h()` 讀取過去 48 小時所有 run 檔（已取代原本僅讀當天的 `load_today_previous`）

---

## 情緒分析引擎（analyzer.py）— 方案一

### 設計原則
1. **行政中立短語遮蔽**（`NEUTRAL_ADMIN_PHRASES`）：先將「空氣污染防制費」「固定污染源」「水污染防治措施」等行政法規名稱替換為空格，避免其中的「污染」「廢棄物」等字觸發誤判
2. **多詞短語庫**（`POSITIVE_PHRASES` / `NEGATIVE_PHRASES`，權重=2）：比單一關鍵字更精確，優先比對
3. **否定詞偵測**（`NEGATION_WORDS`）：情緒詞前 6 字內出現「未/不/無/非/沒有…」→ 該詞不計入
4. **強度詞加權**（`INTENSIFIERS` / `DIMINISHERS`）：「嚴重」×2.0、「評估」×0.4、「暫不」視為負向詞
5. **標題加重**：標題命中的情緒分數額外 ×2（共 ×3），且套用強度乘數
6. **判斷閾值**：正/負佔比需超過 60% 才給非中立標籤

### 已移除的過廣關鍵字（2026-04-21 修正）
| 移除的詞 | 原因 |
|----------|------|
| `污染`（負向單詞） | 幾乎所有行政公告都含此字，已由複合短語覆蓋 |
| `毒`、`廢氣`（負向單詞） | 行政用語中頻繁出現，改用「毒氣外洩」「廢氣超標」短語 |
| `推動`、`落實`、`執行`（正向單詞） | 政府公文通用動詞，不帶情緒 |
| `成效`（正向單詞） | 「評估成效」語境下為中立，太模糊 |

### 測試集（14 題，準確率 100%）
- 負向：排放超標抗議、碳費費率衝擊業界、毒氣外洩
- 正向：空品改善歷史新低、自主減量計畫核准、離岸風電完工、稽查七成符合
- 中立：法規修正說明、碳費申報說明、掩埋場協調、固定污染源辦法、碳費暫不調漲評估成效、水污染防治措施修正、空氣品質指標調整

### 維護建議
- 看到誤判就記下來，累積 10 則後批次修正詞庫
- 每次修改後跑測試集確認無回歸
- 新政策/法規名稱出現時，優先加入 `NEUTRAL_ADMIN_PHRASES`
- 大約每 2～3 個月回顧一次詞庫

---

## 後端 API（server.py）

| 路由 | 用途 |
|------|------|
| `GET /` | 前端介面 |
| `GET /api/status` | 最後執行時間 + 是否忙碌 + `server_date`（台北時區，2026-04-23） |
| `GET /api/scrape` | SSE 串流，執行 main.py 並即時回傳 log |
| `GET /api/keywords` | 讀取目前關鍵字 |
| `PUT /api/keywords` | 儲存關鍵字到 config.json |
| `GET /api/reports` | 列出所有歷史爬梳 meta |
| `GET /api/reports/{timestamp}` | 讀取指定報告 Markdown |
| `GET /api/overview?start=&end=` | 跨日期範圍輿情總覽 |
| `GET /api/articles?start=&end=` | 回傳日期範圍文章清單（含 idx），供輿情報告勾選（2026-04-23 新增）|
| `GET /api/moenv-report?start=&end=&excluded_idx=` | SSE 串流，生成仿環境部格式輿情報告；`excluded_idx` 為逗號分隔的排除文章索引（2026-04-23 擴充）|

### SSE 通訊協定（moenv-report）
- 進度訊息：`data: 文字說明\n\n`
- 錯誤：`data: __ERROR__\n\n`
- 完成：`data: __REPORT__:{base64編碼的Markdown}\n\n`
- 前端以 `atob()` 解碼 base64，用 marked.js 渲染

### 共用輔助函式
- **`_load_articles_for_range(start_date, end_date)`**：讀取指定日期範圍內所有 runs/ JSON，去重後回傳 `(news_objs, period_label)`；被 `/api/overview` 與 `/api/moenv-report` 共用

---

## 仿環境部格式輿情報告（reporter_moenv.py）— 2026-04-21 新增

### 報告結構（每個議題）
```
## 議題N：{議題名稱}，輿情 N 則
🟢/⬜/🔴 [新聞標題](URL)（來源）   ← 逐條列出
---
### 新聞輿情重點         ← Perplexity 生成，150-200字
### 各方表示內容         ← Perplexity 生成，3-5位利害關係人引言
```

### 流程（generate_moenv_report）
1. `get_keywords()` 讀取 config.json 當前關鍵字
2. `_build_dynamic_topic_groups(keywords, client)` → 呼叫 Perplexity 動態分群（4-7 組）
3. 失敗時改用 `_fallback_topic_groups(keywords)`（語意字典備用）
4. `_cluster_articles(analyzed, topic_groups)` → 依關鍵字命中分群，未命中歸入「其他環境議題」
5. 逐議題呼叫 `_call_perplexity_narrative()` 生成兩段敘事，以 `===` 分隔

### 動態議題分群（2026-04-21 實作）
- **目的**：關鍵字有增修時，報告議題自動反映，不再依賴硬寫分群
- **AI 分群**：`_build_dynamic_topic_groups()` 送出關鍵字清單給 Perplexity，要求回傳 JSON 陣列；確保所有關鍵字都被分配
- **備用分群**：`_fallback_topic_groups()` 以 SEED 字典做語意映射，未知關鍵字 → 「其他環境議題」
- **不含「處理建議」區塊**（依使用者需求刪除）

### 報告標頭
```
# {date_label} 環境部輿情報告
> **環境資訊科技司**　｜　製作日期：YYYY-MM-DD
```

---

## 前端介面（static/index.html）
- Alpine.js + Tailwind CSS + marked.js
- 四大區塊：
  1. **執行爬梳**：按鈕觸發 SSE，即時顯示 log，完成後自動重整報告列表
  2. **關鍵字設定**：標籤顯示 + 編輯模式（新增/刪除標籤）+ 儲存/取消
  3. **定期輿情總覽**：日期範圍選擇（**預設為系統當日**），可產出跨期 Markdown 報告，或點「📄 產生輿情報告」生成仿環境部格式報告
  4. **歷史爬梳紀錄**：列出所有 meta，點擊查看 Modal 報告

### 仿環境部報告前端（2026-04-21 新增，2026-04-23 擴充新聞選擇流程）
- 「📄 產生輿情報告」amber 按鈕 → 詢問 Modal（是否要選擇新聞）
  - **否，直接產生**：`moenvDirectGenerate()` → `_startMoenvSSE()`
  - **是，讓我選擇**：`moenvOpenSelector()` → 呼叫 `/api/articles` → 新聞選擇 Modal
- **新聞選擇 Modal**：列出所有文章（預設全勾選），工具列有全選/全不選，底部顯示排除則數
  - `toggleArticle(idx)` 切換單篇；`excluded` 物件 `{idx: true}` 記錄排除項目
  - 「確認，產生報告（N 則）」→ `moenvConfirmSelection()` → `_startMoenvSSE()`
  - `_startMoenvSSE()` 將 `excluded` 的 keys 組成 `excluded_idx=0,2,5` 附加到 URL
- 進度 log 方塊：即時顯示生成步驟（分群、議題生成等）
- 完成後彈出綠色標頭 Modal，顯示完整報告（marked.js 渲染）
- **列印功能**：`printMoenvReport()` 開新視窗，套用列印樣式，觸發 `window.print()`
- Alpine.js 狀態：`moenvGenerating`, `moenvLogs`, `moenvStatus`, `moenvContent`, `moenvModalOpen`, `moenvConfirmOpen`, `moenvSelectOpen`, `articleList`, `articleListLoading`, `excluded`

### 定期輿情總覽日期預設值（2026-04-23 修正）
- 原本用 `new Date().toISOString().slice(0,10)`（UTC），台灣 UTC+8 午夜前 8 小時會差一天
- 改為 `loadStatus()` 完成後從 `d.server_date` 取得（後端以台北時區計算）

---

## 已知歷史 bug 與修正記錄

| 問題 | 原因 | 修正 |
|------|------|------|
| `load_today_previous()` crash | glob 到 `_meta.json`，對 dict 做 list 操作 | 加 `if "_meta" in f.name: continue` |
| 情緒分析誤判行政公告為負向 | `污染`、`推動` 等廣義詞列為關鍵字 | 移除廣義詞，改用複合短語 |
| 爬梳結果只有碳費/環境部 | Perplexity 查詢與 RSS 來源為硬寫常數 | 改為動態根據 config.json 建構 |
| filter_today 回傳 0 篇 | 原本只取當天，新聞常有 2～3 天延遲 | 改為 48 小時滾動視窗 |
| Windows 中文 encoding 錯誤 | cp950 無法顯示 ✓/✗ | `io.TextIOWrapper(stdout.buffer, encoding='utf-8')` |
| 標題加重忽略 DIMINISHERS | 標題 bonus 計算用命中數（len(hits)×2），DIMINISHERS 乘數無效 | 改為分數加權：`pos_title_bonus = (phrase_score + kw_score) × 2` |
| `暫不` 自我削弱 | 同時列入 DIMINISHERS 和 NEGATIVE_KEYWORDS，分析時自乘 ×0.5 | 僅保留於 NEGATIVE_KEYWORDS，從 DIMINISHERS 移除 |
| 輿情報告議題分群固定不變 | TOPIC_GROUPS 為硬寫常數，關鍵字異動不反映 | 改為動態 AI 分群（reporter_moenv.py） |
| Perplexity API 單次失敗即放棄 | 無重試機制，Connection error 直接跳過 | 加入 `_with_retry()`，最多重試 2 次（間隔 3/6 秒） |
| 瀏覽器 console 出現大量 404 | 瀏覽器自動請求 `/favicon.ico`，系統未提供 | 在 HTML `<head>` 加入 SVG data URI 內嵌圖示 |
| 定期輿情總覽預設日期與台灣日期不符 | `new Date().toISOString()` 回傳 UTC，台灣 UTC+8 最多差一天 | `/api/status` 新增 `server_date` 欄位（台北時區），前端從伺服器取得 |
| 爬梳出現 4/30 等未來日期但內容為舊聞 | Perplexity 偶爾回傳錯誤日期，`filter_today` 無上界檢查 | `filter_today` 加入上界：`dt > now + 2h` 即捨棄，並印出警告 log |
| 跨次去重僅比對當天、只用 URL | `load_today_previous` 只讀同日前綴檔，`cross_run_dedup` 無標題比對 | 改為 `load_previous_48h()`（讀 48h 內所有 run），新增標題正規化 30 字比對 |

---

---

## 方案三：BERT + 規則混合情緒分析引擎（analyzer_hybrid.py）— 2026-04-21 新增

### 架構
```
標題 + 摘要
    ↓ 行政短語遮蔽（NEUTRAL_ADMIN_PHRASES）
    ├─→ BERT（Erlangshen-Roberta-110M）→ bert_score ∈ [-1, +1]   ×0.6
    └─→ 規則引擎（方案一）            → rule_score ∈ [-1, +1]   ×0.4
               ↓ 加權合併 combined = 0.6×bert + 0.4×rule
               ↓ 動態閾值判斷
               最終情緒標籤
```

### 動態閾值設計（解決 BERT 行政公告偏誤）
- **規則引擎有命中**（`|rule_score| > 0.1`）：閾值 ±0.20（兩引擎協作）
- **規則引擎靜默**（`|rule_score| ≤ 0.1`）：閾值 ±0.55（要求 BERT 更高信心）
  - 原因：BERT 對「發布」「修正」等行政動詞有正向偏誤，需規則引擎校正
  - 若規則引擎完全無法判斷，保守歸入中立，避免誤判行政公告

### 補充詞彙（不影響 analyzer.py）
- `EXTRA_NEGATIVE_PHRASES`：「最高罰」「違者最高罰」「專案督察」「強制停工」
- `EXTRA_NEGATIVE_KEYWORDS`：「違者」「裁罰」「停業」

### 退回機制
- `transformers` 未安裝 → 自動退回方案一（`analyzer.py`），功能無損
- BERT 推論失敗（個別文章）→ 改用方案一分析該篇

### 模式查詢
- `is_bert_available()` → 觸發懶載，回傳 bool
- `get_analyzer_mode()` → 不觸發載入，回傳 `"hybrid"` | `"rule"` | `"pending"`

### 測試集（8 題，準確率 100%）
| 案例 | 預期 | 說明 |
|------|------|------|
| 工廠違法排放廢水遭環保署開罰 | 負向 | 規則+BERT 均負向 |
| 空氣品質改善歷史新低 | 正向 | 規則+BERT 均正向 |
| 修正發布水污染防治措施 | 中立 | BERT 弱正向+規則靜默 → 保守中立 |
| 碳費費率審議說明 | 中立 | 同上，行政公告 |
| 毒氣外洩釀2死工廠強制停工 | 負向 | BERT 強負向 |
| 碳費暫不調漲待評估成效 | 中立 | 規則弱負向+BERT 弱正向 → 中立 |
| 環評通過業者自主減量計畫核准 | 正向 | 規則+BERT 均強正向 |
| 環管署啟動全國督察違者最高罰2000萬 | 負向 | 補充詞「違者最高罰」觸發規則 |

### 前端顯示
- Header 右上角指示燈：🤖 BERT+規則 / 📋 規則式 / ⏳ 初始化中
- `/api/status` 回傳 `analyzer_mode` 欄位

---

---

## 對外部署（ngrok）— 2026-04-22

### 啟動方式
```bash
# 1. 啟動後端
python server.py

# 2. 另開終端機啟動 ngrok（已設定 authtoken）
%USERPROFILE%\ngrok\ngrok.exe http 8000

# 3. 查詢公開網址
# 開啟 http://localhost:4040 或查看 ngrok 視窗
```

### 說明
- ngrok 執行檔位置：`%USERPROFILE%\ngrok\ngrok.exe`
- authtoken 已儲存至：`%LOCALAPPDATA%\ngrok\ngrok.yml`
- 免費版每次重啟 ngrok 網址會改變，需重新分享
- 目前網址（2026-04-22）：`https://submarine-islamic-scam.ngrok-free.app`

### 外部使用者注意
- 首次連線會看到 ngrok 警告頁，點「Visit Site」繼續
- 可透過 http://localhost:4040 監控所有連線請求

---

## 爬梳關鍵字（config.json）— 目前 60 個（2026-04-22 更新）

### 關鍵字分類
| 類別 | 關鍵字 |
|------|--------|
| 環境部機關 | 環境部、彭啓明、氣候變遷署、化學物質管理署、資源循環署、環境管理署、國家環境研究院、環境資訊科司、水質保護司、大氣監測司、環境保護司 |
| 碳費/淨零 | 碳費、碳排放、淨零、淨零人才、能源轉型、氣候變遷 |
| 空氣品質 | 空污、空氣品質、PM2.5 |
| 能源/核能 | 核能、核三、核安會、核電重啟、非核家園、能源安全、綠電、耗電、用電量 |
| 台積電/產業 | 台積電、楠梓 |
| 廢棄物 | 非法棄置、資源回收、區域垃圾、廢棄物清理、環境設施、焚化爐、戴奧辛、廚餘、石棉、廢鋰電池 |
| 環評/政策 | 環評、限塑 |
| 生態/水質 | 生態保護、登革熱 |
| 化學物質 | 化學物質 |
| 氣候調適 | 氣候調適、熱傷害、都市林、植樹 |
| 政治人物 | 賴清德、蕭美琴、環團、世界地球日 |
| 永續 | 永續、地球解方、資源循環推動法、再生資源、環境教育、環境監測 |

### 關鍵字新增歷程
- 初版：29 個（環境部核心機關 + 基本議題）
- 2026-04-22 第一批：+16 個（台積電/能源/政治人物）→ 45 個
- 2026-04-22 第二批：+15 個（彭啓明/焚化爐/核三/氣候調適等）→ 60 個

---

## Perplexity API 重試機制（reporter_moenv.py）— 2026-04-22

### _with_retry() 函式
```python
def _with_retry(fn, max_retries=2, base_delay=3.0):
    """連線失敗最多重試 max_retries 次，間隔 base_delay × attempt 秒"""
```
- 動態分群呼叫與敘事生成呼叫均套用
- OpenAI client 加入 `timeout=60.0` 秒
- 錯誤訊息改為 `{type(e).__name__}: {e}` 格式，方便診斷

---

## Git 重要 commit 記錄

| commit | 說明 |
|--------|------|
| `feat(scraper): 關鍵字與查詢完全連動` | 動態建構 Perplexity/RSS 查詢 |
| `feat(reporter_moenv): 新增仿環境部格式輿情報告產生器` | reporter_moenv.py 初版 |
| `feat(reporter_moenv): 議題分群改為依當前關鍵字動態產生` | commit 3455792，動態 AI 分群 |
| `feat(analyzer): 新增方案三 BERT+規則混合情緒分析引擎` | commit e45a23d，analyzer_hybrid.py |
| `fix(reporter_moenv): 加入 Perplexity API 重試機制與 timeout` | commit 0dec482 |
| `fix(scraper): filter_today 加入未來日期上界過濾` | 2026-04-23，捨棄 dt > now+2h 的文章 |
| `fix(main): 跨次去重改為 48 小時範圍 + 標題比對` | 2026-04-23，load_previous_48h + title_key |
| `fix(server): /api/status 加入 server_date 台北時區` | 2026-04-23，前端日期預設值改從伺服器取得 |
| `feat(server,frontend): 輿情報告新聞選擇功能` | 2026-04-23，新增 /api/articles、excluded_idx 參數、詢問 Modal、新聞選擇 Modal |
