# CHANGELOG — 環境政策輿情分析系統

本檔案依日期由新至舊記錄本專案所有重要變更。
格式參考 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.0.0/)。

---

## [2026-04-23]

### 新增
- **`/api/articles` 端點**（server.py）：回傳指定日期範圍內所有文章清單（含 `idx`），供前端新聞選擇 Modal 使用
- **輿情報告新聞選擇功能**（server.py + index.html）：
  - `/api/moenv-report` 新增 `excluded_idx` 查詢參數（逗號分隔的排除文章索引）
  - 前端新增「詢問 Modal」：產生報告前詢問是否手動選擇新聞
  - 前端新增「新聞選擇 Modal」：列出所有文章（預設全勾選），可逐篇排除，底部顯示排除則數
  - Alpine.js 新增狀態：`moenvConfirmOpen`、`moenvSelectOpen`、`articleList`、`articleListLoading`、`excluded`
- **關鍵字新增第三批**（config.json）：+9 個 → 共 68 個
  - `堆肥`、`塑膠袋`、`總量管制`、`碳稅`、`碳價`、`氰化物`、`毒災`、`環保基金`、`濫倒`
  - 來源：2026-04-23 環境輿情報告新聞標題萃取

### 修正
- **`/api/status` 新增 `server_date` 欄位**（server.py）：以台北時區（UTC+8）計算當日日期，解決前端用 `toISOString()` 在台灣時間午夜前差一天的問題
- **`filter_today` 加入未來日期上界過濾**（scraper.py）：捨棄 `dt > now + 2h` 的文章（Perplexity 偶爾回傳錯誤日期如 2026-04-30），並印出警告 log
- **跨次去重改為 48 小時範圍 + 標題比對**（main.py）：
  - `load_today_previous()` → `load_previous_48h()`，改讀過去 48 小時所有 run 檔（不再只讀當天）
  - `cross_run_dedup` 新增標題正規化前 30 字比對，避免同篇新聞因 URL 略異而重複

---

## [2026-04-22]

### 新增
- **`analyzer_hybrid.py`**：方案三 BERT + 規則混合情緒分析引擎
  - BERT 模型：`IDEA-CCNL/Erlangshen-Roberta-110M-Sentiment`（約 400MB，離線使用）
  - 加權組合：BERT ×0.6 + 規則 ×0.4
  - **動態閾值**：規則引擎有命中（`|rule_score| > 0.1`）→ 閾值 ±0.20；規則靜默 → 閾值 ±0.55（防止 BERT 誤判行政公告）
  - **補充負向詞彙**：`EXTRA_NEGATIVE_PHRASES`（最高罰、強制停工等）、`EXTRA_NEGATIVE_KEYWORDS`（違者、裁罰、停業）
  - 懶載機制：首次推論時載入 BERT，`get_analyzer_mode()` 不觸發載入
  - 退回機制：`transformers` 未安裝或推論失敗 → 自動改用方案一（analyzer.py）
  - 測試集 8 題，準確率 100%
- **前端分析器模式指示燈**（index.html）：Header 右上角顯示 🤖 BERT+規則 / 📋 規則式 / ⏳ 初始化中
- **Favicon**（index.html）：內嵌 SVG data URI（🌿），解決瀏覽器自動請求 `/favicon.ico` 造成的 404
- **關鍵字新增第一批**（config.json）：+16 個 → 共 45 個
  - `台積電`、`楠梓`、`耗電`、`用電量`、`綠電`、`核電重啟`、`非核家園`、`能源安全`
  - `賴清德`、`環團`、`世界地球日`、`蕭美琴`、`永續`、`地球解方`、`資源循環推動法`、`再生資源`
- **關鍵字新增第二批**（config.json）：+15 個 → 共 60 個
  - `彭啓明`、`限塑`、`焚化爐`、`核三`、`核安會`、`戴奧辛`、`氣候調適`、`熱傷害`
  - `廚餘`、`石棉`、`登革熱`、`廢鋰電池`、`都市林`、`環境教育`、`植樹`
- **`操作說明.docx`**：前台介面操作說明文件（A4，含系統概述、狀態列、功能說明、操作流程、常見問題）
- **ngrok 對外部署**：已設定 authtoken，執行檔位於 `%USERPROFILE%\ngrok\ngrok.exe`

### 修正
- **Perplexity API 重試機制**（reporter_moenv.py）：
  - 新增 `_with_retry(fn, max_retries=2, base_delay=3.0)`，連線失敗最多重試 2 次（間隔 3s / 6s）
  - 動態分群呼叫與敘事生成呼叫均套用
  - OpenAI client 加入 `timeout=60.0` 秒
  - 錯誤訊息改為 `{type(e).__name__}: {e}` 格式
- **`main.py` 改用 hybrid 分析器**：`from analyzer_hybrid import batch_analyze`（失敗退回 analyzer.py）
- **`server.py` 狀態端點**：新增 `analyzer_mode` 欄位（回傳 "hybrid"/"rule"/"pending"）

---

## [2026-04-21]

### 新增
- **`reporter_moenv.py`**：仿環境部格式輿情報告產生器
  - 報告結構：每議題含新聞清單 + Perplexity 生成的「新聞輿情重點」與「各方表示內容」
  - **動態 AI 議題分群**：`_build_dynamic_topic_groups()` 呼叫 Perplexity 依當前關鍵字自動分群（4–7 組）
  - **備用分群**：`_fallback_topic_groups()`，語意字典映射，未知關鍵字歸入「其他環境議題」
  - 進度回呼（`progress_cb`）供 SSE 串流使用
- **`/api/overview` 端點**（server.py）：跨日期範圍輿情總覽，含輿情溫度計與負評前三名
- **`/api/moenv-report` SSE 端點**（server.py）：串流生成仿環境部格式報告，完成後以 base64 推送完整 Markdown
- **`_load_articles_for_range()`**（server.py）：共用輔助函式，供 overview 與 moenv-report 使用
- **前端 MOENV 報告 UI**（index.html）：進度 log 方塊、綠色標頭 Modal、列印功能（`printMoenvReport()`）
- **定期輿情總覽日期預設值改為當日**（index.html）：從伺服器 `server_date` 取得（原為 UTC `toISOString()`）

### 修正
- **`scraper.py` 關鍵字與查詢完全連動**：
  - 移除硬寫的 `PERPLEXITY_QUERIES` 和 `RSS_SOURCES` 常數
  - 新增 `build_perplexity_queries(keywords, batch_size=4)`：每 4 個關鍵字組一個查詢
  - 新增 `build_rss_sources(keywords, batch_size=3)`：每 3 個關鍵字組一個 RSS URL
- **`load_today_previous()` 崩潰**（main.py）：`glob("*.json")` 含入 `_meta.json`，對 dict 做 list 操作導致 crash；加入 `if "_meta" in f.name: continue`
- **`filter_today` 回傳 0 篇**（scraper.py）：原本只取當天文章，新聞常有 2–3 天延遲；改為 48 小時滾動視窗
- **Windows 中文 encoding 錯誤**（main.py）：cp950 無法顯示 ✓/✗；改用 `io.TextIOWrapper(stdout.buffer, encoding='utf-8')`
- **`analyzer.py` 過廣關鍵字移除**：
  - 移除 `污染`（單詞）→ 已由複合短語覆蓋
  - 移除 `毒`、`廢氣`（單詞）→ 改用「毒氣外洩」「廢氣超標」等短語
  - 移除 `推動`、`落實`、`執行`、`成效`（正向單詞）→ 政府公文通用動詞，不帶情緒
- **`analyzer.py` 標題加重忽略 DIMINISHERS**：計算標題 bonus 改為分數加權 `(phrase_score + kw_score) × 2`
- **`analyzer.py` `暫不` 自我削弱**：從 `DIMINISHERS` 移除，僅保留於 `NEGATIVE_KEYWORDS`

---

## [初版]（2026-04-20 以前）

### 建立
- **`scraper.py`**：Perplexity AI（sonar model）+ Google News RSS 並行爬取，URL + 標題模糊去重
- **`analyzer.py`**：規則式情緒分析引擎（方案一），含行政短語遮蔽、否定詞偵測、強度詞加權
- **`reporter.py`**：每日 Markdown 輿情報告產生器，含輿情溫度計與正/負/中立分類
- **`main.py`**：爬梳流程主程式（scrape → filter → dedup → analyze → report → save）
- **`server.py`**：FastAPI 後端，提供前端靜態頁面與 SSE 爬梳串流
- **`static/index.html`**：Alpine.js + Tailwind CSS + marked.js 前端介面，四大功能區塊
- **`config.json`**：初版 29 個關鍵字（環境部核心機關 + 基本議題）
- **`.env`**：`PERPLEXITY_API_KEY` 存放（不納入 git）
- **GitHub Repo**：`https://github.com/geenyu1975/env-news-scraper`（Private）
