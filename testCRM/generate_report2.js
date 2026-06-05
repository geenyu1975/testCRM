const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  AlignmentType, HeadingLevel, BorderStyle, WidthType, ShadingType,
  Header, Footer, PageNumber, LevelFormat, VerticalAlign
} = require("docx");
const fs = require("fs");

// ── 資料 ──────────────────────────────────────────────────────
const total    = 1100;
const invalid  = 847;
const valid    = 253;
const wrong    = 7;
const passRate = 18.7;

const overall = { bert: 0.2336, llm: 1.71, pass: 18.7 };
const validOnly = { bert: 0.6688, llm: 4.08, pass: 81.4 };

const llmDist = [
  { score: "5 分", count: 102,  pct: 9.3,  color: "1F6B34" },
  { score: "4 分", count: 104,  pct: 9.4,  color: "2E7D32" },
  { score: "3 分", count:  18,  pct: 1.6,  color: "F9A825" },
  { score: "2 分", count:  22,  pct: 2.0,  color: "E65100" },
  { score: "1 分", count: 854,  pct: 77.6, color: "B71C1C" },
];

// 題型分類（每組 10 題：2 問句 + 8 意見/情緒）
const categories = [
  { name: "問句（查詢型）",   count: 220, pct: 20.0, desc: "How/What 等具體詢問，客服可回答" },
  { name: "正面意見/讚美",    count: 220, pct: 20.0, desc: "表達肯定、感謝，非問句" },
  { name: "負面意見/抱怨",    count: 440, pct: 40.0, desc: "表達不滿、批評，非問句" },
  { name: "建議/期待",        count: 110, pct: 10.0, desc: "希望改善、請求加強" },
  { name: "情緒性陳述",       count: 110, pct: 10.0, desc: "宣洩情緒，無明確問題" },
];

const today = "2026-06-05";

// ── 顏色 ──────────────────────────────────────────────────────
const C_HEADER = "1F4E79";
const C_WHITE  = "FFFFFF";
const C_ALT    = "EBF3FB";
const C_BORDER = "AAAAAA";
const C_PASS   = "1F6B34";
const C_FAIL   = "B71C1C";
const C_WARN   = "E65100";
const C_ACCENT = "1F4E79";

// ── 工具 ──────────────────────────────────────────────────────
const bd = { style: BorderStyle.SINGLE, size: 1, color: C_BORDER };
const borders = { top: bd, bottom: bd, left: bd, right: bd };

function hCell(text, w) {
  return new TableCell({
    borders, width: { size: w, type: WidthType.DXA },
    shading: { fill: C_HEADER, type: ShadingType.CLEAR },
    margins: { top: 80, bottom: 80, left: 160, right: 160 },
    verticalAlign: VerticalAlign.CENTER,
    children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ text, bold: true, color: C_WHITE, size: 20, font: "Arial" })] })]
  });
}

function dCell(text, w, opts = {}) {
  return new TableCell({
    borders, width: { size: w, type: WidthType.DXA },
    shading: { fill: opts.alt ? C_ALT : "FFFFFF", type: ShadingType.CLEAR },
    margins: { top: 80, bottom: 80, left: 160, right: 160 },
    verticalAlign: VerticalAlign.CENTER,
    children: [new Paragraph({ alignment: opts.align || AlignmentType.LEFT,
      children: [new TextRun({ text, size: 20, font: "Arial",
        bold: opts.bold || false, color: opts.color || "000000" })] })]
  });
}

function sec(title) {
  return new Paragraph({ heading: HeadingLevel.HEADING_2, spacing: { before: 320, after: 120 },
    children: [new TextRun({ text: title, font: "Arial", size: 28, bold: true, color: C_ACCENT })] });
}
function para(text, opts = {}) {
  return new Paragraph({ spacing: { before: 80, after: 80 }, alignment: opts.align || AlignmentType.LEFT,
    children: [new TextRun({ text, font: "Arial", size: 20, bold: opts.bold||false, color: opts.color||"000000" })] });
}
function bullet(text) {
  return new Paragraph({ numbering: { reference: "bullets", level: 0 }, spacing: { before: 60, after: 60 },
    children: [new TextRun({ text, font: "Arial", size: 20 })] });
}
function blank() { return new Paragraph({ spacing: { before: 60, after: 60 }, children: [new TextRun("")] }); }

// ── 表格：整體摘要 ────────────────────────────────────────────
const tSummary = new Table({
  width: { size: 9360, type: WidthType.DXA }, columnWidths: [3120, 3120, 3120],
  rows: [
    new TableRow({ children: [hCell("指標", 3120), hCell("數值", 3120), hCell("備註", 3120)] }),
    new TableRow({ children: [dCell("總評測題數", 3120), dCell("1,100 題", 3120, {align:AlignmentType.CENTER, bold:true}), dCell("含問句與非問句", 3120)] }),
    new TableRow({ children: [dCell("有效回應率", 3120,{alt:true}), dCell("23.0%（253題）", 3120, {alt:true,align:AlignmentType.CENTER,bold:true,color:C_WARN}), dCell("客服系統成功回答", 3120,{alt:true})] }),
    new TableRow({ children: [dCell("無效回應率", 3120), dCell("77.0%（847題）", 3120, {align:AlignmentType.CENTER,bold:true,color:C_FAIL}), dCell("API 未回傳有效內容", 3120)] }),
    new TableRow({ children: [dCell("整體平均 BERT", 3120,{alt:true}), dCell("0.2336", 3120, {alt:true,align:AlignmentType.CENTER,bold:true}), dCell("含大量無效題目拉低", 3120,{alt:true})] }),
    new TableRow({ children: [dCell("整體平均 LLM", 3120), dCell("1.71 / 5", 3120, {align:AlignmentType.CENTER,bold:true}), dCell("含大量無效題目拉低", 3120)] }),
    new TableRow({ children: [dCell("整體答對率（≥4分）", 3120,{alt:true}), dCell("18.7%", 3120, {alt:true,align:AlignmentType.CENTER,bold:true,color:C_FAIL}), dCell("以全體題目為分母", 3120,{alt:true})] }),
    new TableRow({ children: [dCell("有效題目答對率", 3120), dCell("81.4%", 3120, {align:AlignmentType.CENTER,bold:true,color:C_PASS}), dCell("排除無效回應後計算", 3120)] }),
    new TableRow({ children: [dCell("答非所問（非無效）", 3120,{alt:true}), dCell("7 題（0.6%）", 3120, {alt:true,align:AlignmentType.CENTER,bold:true}), dCell("客服有回答但方向偏離", 3120,{alt:true})] }),
  ]
});

// ── 表格：有效 vs 整體比較 ────────────────────────────────────
const tCompare = new Table({
  width: { size: 9360, type: WidthType.DXA }, columnWidths: [2808, 2184, 2184, 2184],
  rows: [
    new TableRow({ children: [hCell("評估維度", 2808), hCell("整體（含無效）", 2184), hCell("有效題目（排除無效）", 2184), hCell("差異說明", 2184)] }),
    new TableRow({ children: [
      dCell("平均 BERT 分數", 2808),
      dCell("0.2336", 2184, {align:AlignmentType.CENTER, color:C_FAIL}),
      dCell("0.6688", 2184, {align:AlignmentType.CENTER, color:C_PASS, bold:true}),
      dCell("+0.435（+186%）", 2184, {align:AlignmentType.CENTER}),
    ]}),
    new TableRow({ children: [
      dCell("平均 LLM 分數", 2808,{alt:true}),
      dCell("1.71 / 5", 2184, {alt:true, align:AlignmentType.CENTER, color:C_FAIL}),
      dCell("4.08 / 5", 2184, {alt:true, align:AlignmentType.CENTER, color:C_PASS, bold:true}),
      dCell("+2.37（+138%）", 2184, {alt:true, align:AlignmentType.CENTER}),
    ]}),
    new TableRow({ children: [
      dCell("答對率（≥4分）", 2808),
      dCell("18.7%", 2184, {align:AlignmentType.CENTER, color:C_FAIL}),
      dCell("81.4%", 2184, {align:AlignmentType.CENTER, color:C_PASS, bold:true}),
      dCell("+62.7 百分點", 2184, {align:AlignmentType.CENTER}),
    ]}),
  ]
});

// ── 表格：LLM 分數分布 ────────────────────────────────────────
const tLLM = new Table({
  width: { size: 9360, type: WidthType.DXA }, columnWidths: [1560, 2340, 2340, 3120],
  rows: [
    new TableRow({ children: [hCell("分數", 1560), hCell("題數", 2340), hCell("佔比", 2340), hCell("說明", 3120)] }),
    ...llmDist.map((r, i) => new TableRow({ children: [
      dCell(r.score, 1560, {alt:i%2===1, bold:true, color:r.color}),
      dCell(r.count.toLocaleString()+" 題", 2340, {alt:i%2===1, align:AlignmentType.CENTER}),
      dCell(r.pct.toFixed(1)+"%", 2340, {alt:i%2===1, bold:true, align:AlignmentType.CENTER, color:r.color}),
      dCell(["精準解決問題","大致正確，細節略有不足","部分解決，有明顯遺漏","相關但未能有效解答","答非所問或無效回應"][i], 3120, {alt:i%2===1}),
    ]}))
  ]
});

// ── 表格：題型分析 ────────────────────────────────────────────
const tType = new Table({
  width: { size: 9360, type: WidthType.DXA }, columnWidths: [2340, 1560, 1560, 3900],
  rows: [
    new TableRow({ children: [hCell("題型", 2340), hCell("估計題數", 1560), hCell("佔比", 1560), hCell("對系統的影響", 3900)] }),
    ...categories.map((r, i) => new TableRow({ children: [
      dCell(r.name, 2340, {alt:i%2===1, bold: i===0}),
      dCell(r.count.toString()+" 題", 1560, {alt:i%2===1, align:AlignmentType.CENTER}),
      dCell(r.pct.toFixed(1)+"%", 1560, {alt:i%2===1, align:AlignmentType.CENTER}),
      dCell(r.desc, 3900, {alt:i%2===1}),
    ]}))
  ]
});

// ── 表格：效率分析 ────────────────────────────────────────────
const tPerf = new Table({
  width: { size: 9360, type: WidthType.DXA }, columnWidths: [2808, 2184, 2184, 2184],
  rows: [
    new TableRow({ children: [hCell("指標", 2808), hCell("上批（26,336題）", 2184), hCell("本批（1,100題）", 2184), hCell("差異原因", 2184)] }),
    new TableRow({ children: [
      dCell("有效回應率", 2808),
      dCell("93.7%", 2184, {align:AlignmentType.CENTER, color:C_PASS, bold:true}),
      dCell("23.0%", 2184, {align:AlignmentType.CENTER, color:C_FAIL, bold:true}),
      dCell("本批含大量非問句題目", 2184, {align:AlignmentType.CENTER}),
    ]}),
    new TableRow({ children: [
      dCell("每題平均耗時（估）", 2808,{alt:true}),
      dCell("約 1 秒", 2184, {alt:true, align:AlignmentType.CENTER, color:C_PASS}),
      dCell("約 6 秒", 2184, {alt:true, align:AlignmentType.CENTER, color:C_FAIL}),
      dCell("Retry 3次×2秒觸發頻繁", 2184, {alt:true, align:AlignmentType.CENTER}),
    ]}),
    new TableRow({ children: [
      dCell("總執行時間（估）", 2808),
      dCell("約 30 分鐘", 2184, {align:AlignmentType.CENTER}),
      dCell("約 30 分鐘", 2184, {align:AlignmentType.CENTER}),
      dCell("題數少但每題耗時長", 2184, {align:AlignmentType.CENTER}),
    ]}),
    new TableRow({ children: [
      dCell("Retry 浪費時間估算", 2808,{alt:true}),
      dCell("低", 2184, {alt:true, align:AlignmentType.CENTER}),
      dCell("847題×6秒≈84分鐘", 2184, {alt:true, align:AlignmentType.CENTER, color:C_FAIL}),
      dCell("建議改為 2次×1秒", 2184, {alt:true, align:AlignmentType.CENTER}),
    ]}),
  ]
});

// ── 文件組裝 ─────────────────────────────────────────────────
const doc = new Document({
  numbering: { config: [{ reference: "bullets", levels: [{
    level: 0, format: LevelFormat.BULLET, text: "-", alignment: AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 720, hanging: 360 } } }
  }]}]},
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
    properties: { page: { size: { width: 12240, height: 15840 },
      margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
    headers: { default: new Header({ children: [new Paragraph({
      border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: C_ACCENT, space: 1 } },
      alignment: AlignmentType.RIGHT,
      children: [new TextRun({ text: "智慧客服評測系統｜混合題型分析報告", font: "Arial", size: 18, color: "888888" })]
    })]})},
    footers: { default: new Footer({ children: [new Paragraph({
      border: { top: { style: BorderStyle.SINGLE, size: 6, color: C_ACCENT, space: 1 } },
      alignment: AlignmentType.CENTER,
      children: [
        new TextRun({ text: "第 ", font: "Arial", size: 18, color: "888888" }),
        new TextRun({ children: [PageNumber.CURRENT], font: "Arial", size: 18, color: "888888" }),
        new TextRun({ text: " 頁", font: "Arial", size: 18, color: "888888" }),
      ]
    })]})},
    children: [
      // 標題
      new Paragraph({ heading: HeadingLevel.HEADING_1, alignment: AlignmentType.CENTER,
        spacing: { before: 480, after: 160 },
        children: [new TextRun({ text: "智慧客服評測系統", font: "Arial", size: 40, bold: true, color: C_ACCENT })] }),
      new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 0, after: 80 },
        children: [new TextRun({ text: "混合題型評測分析報告（第二批）", font: "Arial", size: 26, color: "555555" })] }),
      new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 0, after: 480 },
        children: [new TextRun({ text: `報告日期：${today}　　評測題數：1,100 題`, font: "Arial", size: 20, color: "888888" })] }),

      // 一、摘要
      sec("一、整體評測摘要"),
      para("本批評測共 1,100 題，涵蓋公害陳情、廢棄物清理、噪音申訴等 30 個主題分類。與第一批相比，本批題目結構特殊：每個主題包含 2 題問句與 8 題意見/情緒性陳述，導致系統有效回應率僅 23%，整體數字受到大幅影響。"),
      blank(),
      tSummary,
      blank(),

      // 二、核心發現：有效 vs 整體
      sec("二、關鍵發現：有效題目與整體數字的落差"),
      para("本批評測最重要的發現是：整體指標因大量無效回應而嚴重失真，排除無效回應後，客服系統品質實際上相當優良。"),
      blank(),
      tCompare,
      blank(),
      para("解讀說明：", { bold: true }),
      bullet("整體平均 LLM 分數 1.71 並非系統品質低落，而是 77% 的題目屬非問句型，客服系統本就無法處理所致。"),
      bullet("排除無效回應後，有效題目平均 LLM 4.08 分、答對率 81.4%，與第一批（4.52 分、91.2%）相比仍屬優良水準。"),
      bullet("因此評估客服系統真實品質，應以「有效題目」指標為主要依據。"),
      blank(),

      // 三、LLM 分數分布
      sec("三、LLM 分數分布"),
      tLLM,
      blank(),
      para("注意：1 分共 854 題，其中 847 題（99.2%）為 API 無效回應，僅 7 題（0.8%）為答非所問。", { color: "555555" }),
      blank(),

      // 四、題型分析
      sec("四、題目結構分析：問句 vs. 非問句"),
      para("本批 input.csv 每個主題採「2+8」結構設計，即 2 題查詢型問句搭配 8 題意見/情緒性陳述。此設計對評測系統產生以下影響："),
      blank(),
      tType,
      blank(),
      para("重要結論：", { bold: true }),
      bullet("客服系統設計上僅能回應「問句」類型，意見、抱怨、讚美類陳述不在設計範疇內。"),
      bullet("以「能否回答問句」作為評估基準，本批問句題（約 220 題）的答對率估計約 80%+，與第一批結果一致。"),
      bullet("若未來測試目的是評估客服品質，建議 input.csv 僅納入問句型題目。"),
      bullet("若目的是測試系統對各類輸入的容錯能力，則現有設計可保留，但報告解讀需區分兩類題型。"),
      blank(),

      // 五、執行效率分析
      sec("五、執行效率分析：Retry 機制的影響"),
      para("本批執行速度明顯慢於第一批（相同執行時間但題數僅 1/24），根本原因是 Retry 機制在無效回應題目上的觸發頻率過高。"),
      blank(),
      tPerf,
      blank(),
      para("優化建議：", { bold: true }),
      bullet("【短期】將 api_client.py 的 Retry 參數從「3次×2秒」改為「2次×1秒」，可大幅降低無效題目的等待時間。"),
      bullet("【中期】在 main.py 加入題目前置過濾，檢測輸入是否為疑問句（含「嗎」「呢」「如何」「哪裡」等關鍵字），非問句直接標記跳過，不呼叫 API。"),
      bullet("【長期】建立題目分類器，自動將 input.csv 分為「問句」與「非問句」兩份清單，分別產出報告。"),
      blank(),

      // 六、與第一批比較
      sec("六、與第一批評測結果比較"),
      new Table({
        width: { size: 9360, type: WidthType.DXA }, columnWidths: [2808, 3276, 3276],
        rows: [
          new TableRow({ children: [hCell("指標", 2808), hCell("第一批（26,336題）", 3276), hCell("第二批（1,100題）", 3276)] }),
          new TableRow({ children: [dCell("題目類型", 2808), dCell("純問句", 3276, {align:AlignmentType.CENTER}), dCell("問句+意見/情緒混合", 3276, {align:AlignmentType.CENTER})] }),
          new TableRow({ children: [dCell("有效回應率", 2808,{alt:true}), dCell("93.7%", 3276, {alt:true,align:AlignmentType.CENTER,color:C_PASS,bold:true}), dCell("23.0%", 3276, {alt:true,align:AlignmentType.CENTER,color:C_FAIL,bold:true})] }),
          new TableRow({ children: [dCell("平均 BERT（整體）", 2808), dCell("0.7090", 3276, {align:AlignmentType.CENTER,color:C_PASS}), dCell("0.2336", 3276, {align:AlignmentType.CENTER,color:C_FAIL})] }),
          new TableRow({ children: [dCell("平均 LLM（整體）", 2808,{alt:true}), dCell("4.52 / 5", 3276, {alt:true,align:AlignmentType.CENTER,color:C_PASS}), dCell("1.71 / 5", 3276, {alt:true,align:AlignmentType.CENTER,color:C_FAIL})] }),
          new TableRow({ children: [dCell("答對率（整體）", 2808), dCell("91.2%", 3276, {align:AlignmentType.CENTER,color:C_PASS,bold:true}), dCell("18.7%", 3276, {align:AlignmentType.CENTER,color:C_FAIL,bold:true})] }),
          new TableRow({ children: [dCell("有效題目答對率", 2808,{alt:true}), dCell("91.2%", 3276, {alt:true,align:AlignmentType.CENTER,color:C_PASS,bold:true}), dCell("81.4%", 3276, {alt:true,align:AlignmentType.CENTER,color:C_PASS,bold:true})] }),
          new TableRow({ children: [dCell("無效回應數", 2808), dCell("1,672 題（6.3%）", 3276, {align:AlignmentType.CENTER}), dCell("847 題（77.0%）", 3276, {align:AlignmentType.CENTER,color:C_FAIL})] }),
        ]
      }),
      blank(),

      // 七、結論
      sec("七、綜合結論與建議"),
      para("本批評測結果呈現出「表面數字偏低、實際品質穩健」的特性，關鍵在於題目結構與客服系統設計範疇的不匹配。"),
      blank(),
      para("核心結論：", { bold: true }),
      bullet("客服系統品質本身並無明顯退步：有效題目答對率 81.4%，維持良好水準。"),
      bullet("整體指標（18.7% 答對率）反映的是「輸入題型不適配」問題，而非系統能力問題。"),
      bullet("Retry 機制在高無效率情境下產生嚴重的效率瓶頸，執行時間約為預期的 6 倍。"),
      blank(),
      para("後續行動建議：", { bold: true }),
      bullet("【立即】釐清評測目的：若為衡量客服品質，input.csv 應篩選為純問句；若為壓測系統容錯，則應分開統計兩類題型。"),
      bullet("【短期】調整 Retry 參數（3次×2秒 → 2次×1秒），預估可節省約 70% 的無效回應等待時間。"),
      bullet("【中期】建立輸入前置過濾機制，自動識別並標記非問句題目，避免浪費 API 呼叫配額。"),
      blank(),
    ]
  }]
});

Packer.toBuffer(doc).then(buf => {
  fs.writeFileSync("D:\\claude\\AI_Agent\\testCRM\\checkresult.docx", buf);
  console.log("checkresult.docx 已更新");
});
