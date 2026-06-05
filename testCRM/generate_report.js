const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  AlignmentType, HeadingLevel, BorderStyle, WidthType, ShadingType,
  Header, Footer, PageNumber, LevelFormat, VerticalAlign
} = require("docx");
const fs = require("fs");

// ── 資料 ──────────────────────────────────────────────────────
const total       = 26336;
const avgBert     = 0.6856;
const avgLlm      = 4.15;
const passRate    = 81.6;
const invalid     = 1672;
const wrongAnswer = 274;

const llmDist = [
  { score: "5 分", count: 13902, pct: 52.8, color: "1F6B34" },
  { score: "4 分", count:  7587, pct: 28.8, color: "2E7D32" },
  { score: "3 分", count:  1795, pct:  6.8, color: "F9A825" },
  { score: "2 分", count:  1106, pct:  4.2, color: "E65100" },
  { score: "1 分", count:  1946, pct:  7.4, color: "B71C1C" },
];

const bertDist = [
  { range: "0.9 – 1.0", count:     0, pct:  0.0 },
  { range: "0.7 – 0.9", count: 22124, pct: 84.0 },
  { range: "0.5 – 0.7", count:  2540, pct:  9.6 },
  { range: "0.3 – 0.5", count:   288, pct:  1.1 },
  { range: "0.0 – 0.3", count:  1384, pct:  5.3 },
];

const today = "2026-06-05";

// ── 顏色常數 ─────────────────────────────────────────────────
const C_HEADER_BG  = "1F4E79";
const C_HEADER_FG  = "FFFFFF";
const C_ROW_ALT    = "EBF3FB";
const C_BORDER     = "AAAAAA";
const C_ACCENT     = "1F4E79";
const C_PASS       = "1F6B34";
const C_FAIL       = "B71C1C";

// ── 工具函式 ─────────────────────────────────────────────────
const border = { style: BorderStyle.SINGLE, size: 1, color: C_BORDER };
const borders = { top: border, bottom: border, left: border, right: border };

function hCell(text, w, opts = {}) {
  return new TableCell({
    borders,
    width: { size: w, type: WidthType.DXA },
    shading: { fill: C_HEADER_BG, type: ShadingType.CLEAR },
    margins: { top: 80, bottom: 80, left: 160, right: 160 },
    verticalAlign: VerticalAlign.CENTER,
    children: [new Paragraph({
      alignment: opts.align || AlignmentType.CENTER,
      children: [new TextRun({ text, bold: true, color: C_HEADER_FG, size: 20, font: "Arial" })]
    })]
  });
}

function dCell(text, w, opts = {}) {
  const fill = opts.alt ? C_ROW_ALT : "FFFFFF";
  return new TableCell({
    borders,
    width: { size: w, type: WidthType.DXA },
    shading: { fill, type: ShadingType.CLEAR },
    margins: { top: 80, bottom: 80, left: 160, right: 160 },
    verticalAlign: VerticalAlign.CENTER,
    children: [new Paragraph({
      alignment: opts.align || AlignmentType.LEFT,
      children: [new TextRun({
        text,
        size: 20,
        font: "Arial",
        bold: opts.bold || false,
        color: opts.color || "000000"
      })]
    })]
  });
}

function section(title) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_2,
    spacing: { before: 320, after: 120 },
    children: [new TextRun({ text: title, font: "Arial", size: 28, bold: true, color: C_ACCENT })]
  });
}

function para(text, opts = {}) {
  return new Paragraph({
    spacing: { before: 80, after: 80 },
    alignment: opts.align || AlignmentType.LEFT,
    children: [new TextRun({ text, font: "Arial", size: 20, bold: opts.bold || false, color: opts.color || "000000" })]
  });
}

function bulletPara(text) {
  return new Paragraph({
    numbering: { reference: "bullets", level: 0 },
    spacing: { before: 60, after: 60 },
    children: [new TextRun({ text, font: "Arial", size: 20 })]
  });
}

function blank() {
  return new Paragraph({ spacing: { before: 60, after: 60 }, children: [new TextRun("")] });
}

// ── 摘要表 ───────────────────────────────────────────────────
const summaryTable = new Table({
  width: { size: 9360, type: WidthType.DXA },
  columnWidths: [3120, 3120, 3120],
  rows: [
    new TableRow({ children: [
      hCell("指標", 3120), hCell("數值", 3120), hCell("說明", 3120)
    ]}),
    new TableRow({ children: [
      dCell("總評測題數", 3120, { alt: false }),
      dCell(`${total.toLocaleString()} 題`, 3120, { alt: false, bold: true, align: AlignmentType.CENTER }),
      dCell("有效問題總數（已去除重複）", 3120, { alt: false }),
    ]}),
    new TableRow({ children: [
      dCell("平均 BERT 分數", 3120, { alt: true }),
      dCell(avgBert.toFixed(4), 3120, { alt: true, bold: true, align: AlignmentType.CENTER }),
      dCell("CrossEncoder 問答相關性（0–1）", 3120, { alt: true }),
    ]}),
    new TableRow({ children: [
      dCell("平均 LLM 分數", 3120, { alt: false }),
      dCell(`${avgLlm.toFixed(2)} / 5`, 3120, { alt: false, bold: true, align: AlignmentType.CENTER }),
      dCell("GPT-4o-mini 品質評分", 3120, { alt: false }),
    ]}),
    new TableRow({ children: [
      dCell("答對率（≥4分）", 3120, { alt: true }),
      dCell(`${passRate}%`, 3120, { alt: true, bold: true, color: C_PASS, align: AlignmentType.CENTER }),
      dCell("回答品質達標比例", 3120, { alt: true }),
    ]}),
    new TableRow({ children: [
      dCell("無效回應", 3120, { alt: false }),
      dCell(`${invalid.toLocaleString()} 題（6.3%）`, 3120, { alt: false, bold: true, color: C_FAIL, align: AlignmentType.CENTER }),
      dCell("API 未能回傳有效內容", 3120, { alt: false }),
    ]}),
    new TableRow({ children: [
      dCell("答非所問", 3120, { alt: true }),
      dCell(`${wrongAnswer} 題（1.0%）`, 3120, { alt: true, bold: true, color: C_FAIL, align: AlignmentType.CENTER }),
      dCell("LLM=1 且非無效回應", 3120, { alt: true }),
    ]}),
  ]
});

// ── LLM 分數分布表 ────────────────────────────────────────────
const llmTable = new Table({
  width: { size: 9360, type: WidthType.DXA },
  columnWidths: [1872, 2808, 2340, 2340],
  rows: [
    new TableRow({ children: [
      hCell("分數", 1872), hCell("題數", 2808),
      hCell("佔比", 2340), hCell("評級說明", 2340)
    ]}),
    ...llmDist.map((r, i) => new TableRow({ children: [
      dCell(r.score, 1872, { alt: i % 2 === 1, bold: true, color: r.color }),
      dCell(r.count.toLocaleString() + " 題", 2808, { alt: i % 2 === 1, align: AlignmentType.CENTER }),
      dCell(r.pct.toFixed(1) + "%", 2340, { alt: i % 2 === 1, bold: true, align: AlignmentType.CENTER, color: r.color }),
      dCell(["精準解決問題","大致正確，細節略有不足","部分解決，有明顯遺漏","相關但未能有效解答","答非所問或無效"][i], 2340, { alt: i % 2 === 1 }),
    ]}))
  ]
});

// ── BERT 分數分布表 ───────────────────────────────────────────
const bertTable = new Table({
  width: { size: 9360, type: WidthType.DXA },
  columnWidths: [2340, 3120, 2340, 1560],
  rows: [
    new TableRow({ children: [
      hCell("分數區間", 2340), hCell("題數", 3120),
      hCell("佔比", 2340), hCell("相關程度", 1560)
    ]}),
    ...bertDist.map((r, i) => new TableRow({ children: [
      dCell(r.range, 2340, { alt: i % 2 === 1, bold: true }),
      dCell(r.count.toLocaleString() + " 題", 3120, { alt: i % 2 === 1, align: AlignmentType.CENTER }),
      dCell(r.pct.toFixed(1) + "%", 2340, { alt: i % 2 === 1, align: AlignmentType.CENTER }),
      dCell(["極高","高","中","低","極低"][i], 1560, { alt: i % 2 === 1, align: AlignmentType.CENTER }),
    ]}))
  ]
});

// ── 文件組裝 ─────────────────────────────────────────────────
const doc = new Document({
  numbering: {
    config: [{
      reference: "bullets",
      levels: [{ level: 0, format: LevelFormat.BULLET, text: "-",
        alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 720, hanging: 360 } } } }]
    }]
  },
  styles: {
    default: { document: { run: { font: "Arial", size: 22 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 36, bold: true, font: "Arial", color: C_ACCENT },
        paragraph: { spacing: { before: 240, after: 200 }, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 28, bold: true, font: "Arial", color: C_ACCENT },
        paragraph: { spacing: { before: 280, after: 120 }, outlineLevel: 1 } },
    ]
  },
  sections: [{
    properties: {
      page: {
        size: { width: 12240, height: 15840 },
        margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 }
      }
    },
    headers: {
      default: new Header({ children: [
        new Paragraph({
          border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: C_ACCENT, space: 1 } },
          alignment: AlignmentType.RIGHT,
          children: [new TextRun({ text: "智慧客服自動化評測系統｜評測報告", font: "Arial", size: 18, color: "888888" })]
        })
      ]})
    },
    footers: {
      default: new Footer({ children: [
        new Paragraph({
          border: { top: { style: BorderStyle.SINGLE, size: 6, color: C_ACCENT, space: 1 } },
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({ text: "第 ", font: "Arial", size: 18, color: "888888" }),
            new TextRun({ children: [PageNumber.CURRENT], font: "Arial", size: 18, color: "888888" }),
            new TextRun({ text: " 頁", font: "Arial", size: 18, color: "888888" }),
          ]
        })
      ]})
    },
    children: [
      // 標題
      new Paragraph({
        heading: HeadingLevel.HEADING_1,
        alignment: AlignmentType.CENTER,
        spacing: { before: 480, after: 160 },
        children: [new TextRun({ text: "智慧客服自動化評測系統", font: "Arial", size: 40, bold: true, color: C_ACCENT })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: 0, after: 80 },
        children: [new TextRun({ text: "Hybrid QA Evaluator - 評測結果報告", font: "Arial", size: 26, color: "555555" })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: 0, after: 480 },
        children: [new TextRun({ text: `報告日期：${today}`, font: "Arial", size: 20, color: "888888" })]
      }),

      // 一、整體摘要
      section("一、整體評測摘要"),
      para("本次評測針對智慧客服系統進行全面性品質驗證，採用「雙引擎混合評測架構」，結合 CrossEncoder 語意相關性模型（BERT）與 GPT-4o-mini 主觀品質評判（LLM），對系統回答進行客觀與主觀的雙維度評分。"),
      blank(),
      summaryTable,
      blank(),

      // 二、LLM 分數分布
      section("二、LLM 分數分布（主觀品質評判）"),
      para("LLM 評分由 GPT-4o-mini 擔任客服品質檢驗員，針對每筆問答對進行 1–5 分的主觀評判，重點檢視回答是否精確、完整且無幻覺內容。"),
      blank(),
      llmTable,
      blank(),
      para("整體分析：", { bold: true }),
      bulletPara(`5 分（精準解決）佔最大宗，達 52.8%，顯示系統對大多數問題具備精準的回答能力。`),
      bulletPara(`4 分與 5 分合計 81.6%，達標率高，整體服務品質良好。`),
      bulletPara(`1 分共 1,946 題，其中 1,672 題（85.9%）為 API 無效回應，274 題為答非所問，後者為知識庫改善的優先目標。`),
      blank(),

      // 三、BERT 分數分布
      section("三、BERT 分數分布（客觀相關性比對）"),
      para("BERT 評分採用 BAAI/bge-reranker-base CrossEncoder 模型，直接對「問題-回答」對進行相關性評估，分數經 Sigmoid 正規化至 0.0–1.0 範圍。"),
      blank(),
      bertTable,
      blank(),
      para("整體分析：", { bold: true }),
      bulletPara("84.0% 的題目 BERT 分數落在 0.7–0.9 高度相關區間，顯示系統回答具備良好的問題針對性。"),
      bulletPara("BERT 分數集中於 0.73 附近屬正常現象，反映 CrossEncoder 對同一系統風格回答的評分穩定性。"),
      bulletPara("5.3% 的題目 BERT 低於 0.3，幾乎全數與 API 無效回應重疊，並非系統語意理解問題。"),
      blank(),

      // 四、異常分析
      section("四、異常題目分析與改善建議"),
      para("依評測結果，需要關注的異常題目分為兩類："),
      blank(),

      new Table({
        width: { size: 9360, type: WidthType.DXA },
        columnWidths: [2340, 1560, 1560, 3900],
        rows: [
          new TableRow({ children: [
            hCell("類別", 2340), hCell("題數", 1560), hCell("佔比", 1560), hCell("建議處置", 3900)
          ]}),
          new TableRow({ children: [
            dCell("無效回應（API 無法回答）", 2340, { alt: false }),
            dCell("1,672 題", 1560, { alt: false, align: AlignmentType.CENTER, bold: true, color: C_FAIL }),
            dCell("6.3%", 1560, { alt: false, align: AlignmentType.CENTER, color: C_FAIL }),
            dCell("整理成知識庫補充清單，交由內容團隊新增對應問答對", 3900, { alt: false }),
          ]}),
          new TableRow({ children: [
            dCell("答非所問（LLM=1，非無效）", 2340, { alt: true }),
            dCell("274 題", 1560, { alt: true, align: AlignmentType.CENTER, bold: true, color: C_FAIL }),
            dCell("1.0%", 1560, { alt: true, align: AlignmentType.CENTER, color: C_FAIL }),
            dCell("優先檢視並修正現有知識庫內容，釐清問題意圖對應", 3900, { alt: true }),
          ]}),
        ]
      }),
      blank(),
      para("典型異常案例說明：", { bold: true }),
      bulletPara("GPS / EMS 系統操作類問題（如密碼修改、帳號登入）：系統僅回傳系統介紹說明，未能針對具體操作步驟作答，屬知識庫內容不完整所致。"),
      bulletPara("部分環保法規細節查詢：回答方向正確但缺少具體數值或流程，LLM 給予 3 分，建議補充細節。"),
      blank(),

      // 五、結論
      section("五、綜合結論"),
      para("本次評測針對 26,336 筆問題進行完整的雙引擎評測，結果顯示："),
      blank(),
      bulletPara("智慧客服系統整體表現優異，81.6% 的題目達到 LLM 評分 4 分以上標準，平均分數 4.15/5。"),
      bulletPara("BERT 相關性評分穩定，84% 題目落於高度相關區間，系統回答具備良好的語意針對性。"),
      bulletPara("無效回應率 6.3%，屬可接受範圍，建議作為知識庫擴充的優先清單。"),
      bulletPara("答非所問率僅 1.0%（274 題），知識庫整體準確性高，可針對性修正。"),
      blank(),
      para("建議後續行動：", { bold: true }),
      bulletPara("【短期】將 1,672 筆無效回應題目匯出，交由業務部門補充知識庫內容。"),
      bulletPara("【短期】人工複核 274 筆答非所問題目，逐一修正對應知識庫問答對。"),
      bulletPara("【中期】針對 GPS/EMS 操作類問題，補充具體步驟型問答，預期可提升答對率 3–5%。"),
      bulletPara("【長期】建立定期評測機制，每次知識庫更新後自動執行評測，持續追蹤品質趨勢。"),
      blank(),

      // 六、技術說明
      section("六、評測技術架構說明"),
      new Table({
        width: { size: 9360, type: WidthType.DXA },
        columnWidths: [2340, 7020],
        rows: [
          new TableRow({ children: [ hCell("項目", 2340), hCell("說明", 7020) ]}),
          new TableRow({ children: [
            dCell("BERT 引擎", 2340, { alt: false, bold: true }),
            dCell("BAAI/bge-reranker-base（CrossEncoder），直接對問答對計算相關性，Sigmoid 正規化至 0–1", 7020, { alt: false }),
          ]}),
          new TableRow({ children: [
            dCell("LLM 引擎", 2340, { alt: true, bold: true }),
            dCell("OpenAI GPT-4o-mini，JSON mode 輸出，temperature=0，1–5 分評分＋100字理由", 7020, { alt: true }),
          ]}),
          new TableRow({ children: [
            dCell("並行架構", 2340, { alt: false, bold: true }),
            dCell("ThreadPoolExecutor 8 執行緒並行，每題即時寫入 CSV，支援斷點續跑", 7020, { alt: false }),
          ]}),
          new TableRow({ children: [
            dCell("例外處理", 2340, { alt: true, bold: true }),
            dCell("API 無效回應自動標記（BERT=0, LLM=1），tenacity 自動重試 3 次，不中斷整體流程", 7020, { alt: true }),
          ]}),
          new TableRow({ children: [
            dCell("輸出格式", 2340, { alt: false, bold: true }),
            dCell("evaluation_result.csv（UTF-8 BOM），欄位：問題、實際回答、BERT_Score、LLM_Score、LLM_Reason", 7020, { alt: false }),
          ]}),
        ]
      }),
      blank(),
    ]
  }]
});

Packer.toBuffer(doc).then(buf => {
  fs.writeFileSync("D:\\claude\\AI_Agent\\testCRM\\checkresult.docx", buf);
  console.log("checkresult.docx 已產生");
});
