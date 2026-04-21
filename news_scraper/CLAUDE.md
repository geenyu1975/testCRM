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
├── server.py       # FastAPI 後端（主入口，port 8000）
├── main.py         # 爬梳流程主程式（scrape→filter→dedup→analyze→report）
├── scraper.py      # 新聞爬取（Perplexity AI + Google News RSS）
├── analyzer.py     # 情緒分析引擎（方案一：強化規則式）
├── reporter.py     # Markdown 報告產生器
├── config.json     # 使用者設定的關鍵字（由前端介面寫入）
├── .env            # PERPLEXITY_API_KEY（不納入 git）
├── static/
│   └── index.html  # Alpine.js + Tailwind 前端介面
├── runs/           # 每次爬梳原始資料（不納入 git）
│   ├── YYYY-MM-DD_HHMMSS.json        # 文章列表
│   └── YYYY-MM-DD_HHMMSS_meta.json   # 統計摘要
└── reports/        # Markdown 報告（不納入 git）
    └── YYYY-MM-DD_HHMMSS_report.md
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
3. 過濾 48 小時內新聞（`filter_today(hours=48)`）
4. 跨次比對：同 URL 但摘要不同 → 標記 `is_updated=True` 保留；完全相同 → 略過

### 資料儲存
- 每次爬梳儲存 `runs/YYYY-MM-DD_HHMMSS.json`（所有文章）
- 同時儲存 `runs/YYYY-MM-DD_HHMMSS_meta.json`（pos/neu/neg 統計）
- `load_today_previous()` 讀取今日先前各次結果，注意須排除 `_meta.json`（已修正 bug）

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
| `GET /api/status` | 最後執行時間 + 是否忙碌 |
| `GET /api/scrape` | SSE 串流，執行 main.py 並即時回傳 log |
| `GET /api/keywords` | 讀取目前關鍵字 |
| `PUT /api/keywords` | 儲存關鍵字到 config.json |
| `GET /api/reports` | 列出所有歷史爬梳 meta |
| `GET /api/reports/{timestamp}` | 讀取指定報告 Markdown |
| `GET /api/overview?start=&end=` | 跨日期範圍輿情總覽 |

---

## 前端介面（static/index.html）
- Alpine.js + Tailwind CSS + marked.js
- 四大區塊：
  1. **執行爬梳**：按鈕觸發 SSE，即時顯示 log，完成後自動重整報告列表
  2. **關鍵字設定**：標籤顯示 + 編輯模式（新增/刪除標籤）+ 儲存/取消
  3. **定期輿情總覽**：日期範圍選擇（預設近 7 天），產出跨期 Markdown 報告
  4. **歷史爬梳紀錄**：列出所有 meta，點擊查看 Modal 報告

---

## 已知歷史 bug 與修正記錄

| 問題 | 原因 | 修正 |
|------|------|------|
| `load_today_previous()` crash | glob 到 `_meta.json`，對 dict 做 list 操作 | 加 `if "_meta" in f.name: continue` |
| 情緒分析誤判行政公告為負向 | `污染`、`推動` 等廣義詞列為關鍵字 | 移除廣義詞，改用複合短語 |
| 爬梳結果只有碳費/環境部 | Perplexity 查詢與 RSS 來源為硬寫常數 | 改為動態根據 config.json 建構 |
| filter_today 回傳 0 篇 | 原本只取當天，新聞常有 2～3 天延遲 | 改為 48 小時滾動視窗 |
| Windows 中文 encoding 錯誤 | cp950 無法顯示 ✓/✗ | `io.TextIOWrapper(stdout.buffer, encoding='utf-8')` |
