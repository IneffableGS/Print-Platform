import type {
  DiffSeverity,
  PageComparableElements,
  PageComparisonSummary,
  PageElementDiffItem,
  PageKeyValueElement,
  PageTableElement,
  PageVisualElement,
  ParsedXmlDataset,
  PdfPageData,
  VisionPageRecognitionResult,
} from '../types/contract.ts';

/**
 * Strips invalid PDF control/replacement characters and repairs spaced-out
 * grid-box digits or vertical CJK headings.
 */
export function sanitizePdfText(raw: string): string {
  if (!raw) return '';
  let text = raw
    .replace(/\ufffd+/g, '')
    // eslint-disable-next-line no-control-regex
    .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/g, '');

  // Collapse grid-box separated digits (e.g. "1 4 0 1 0 1 1 9 9 0 1 0 0 1 0 4 9 3" -> "140101199010010493")
  text = text.replace(/(?:\b[0-9Xx]\s+){5,}[0-9Xx]\b/g, (match) =>
    match.replace(/\s+/g, '')
  );

  // Collapse spaced single-character CJK headings like "客 户 服 务 指 南" -> "客户服务指南"
  text = text.replace(
    /([\u4e00-\u9fa5])(?:\s+(?=[\u4e00-\u9fa5])){1,}/g,
    (match) => match.replace(/\s+/g, '')
  );

  return text.replace(/[ \t]+/g, ' ').trim();
}

function normalizeKeyLabel(label: string): string {
  return label
    .replace(/[：:\s（）()【】\[\]|丨]/g, '')
    .replace(/号码$/, '号')
    .trim();
}

function normalizeCompareValue(val: string): string {
  return val.replace(/[\s\u00A0]+/g, '').trim();
}

function inferCategory(label: string): {
  category: PageKeyValueElement['category'];
  importance: PageKeyValueElement['importance'];
} {
  if (/合同号|合同编号|保单号|投保单号|印刷号|生效日|成立日|险种名称|保险金额|保额|每期保险费|首期保险费|交费期间|交费方式|保险期间/.test(label)) {
    return {
      category: /险种|保额|保险金额|保费|交费|期间/.test(label) ? 'plan' : 'policy',
      importance: 'critical',
    };
  }
  if (/投保人/.test(label)) {
    return { category: 'applicant', importance: 'critical' };
  }
  if (/被保险人|被保人|职业|出生日期|年龄|性别|证件/.test(label)) {
    return { category: 'insured', importance: 'critical' };
  }
  if (/受益人|受益/.test(label)) {
    return { category: 'beneficiary', importance: 'critical' };
  }
  if (/客户经理|业务员|网点销售|营业部|机构|支公司/.test(label)) {
    return { category: 'agent', importance: 'standard' };
  }
  if (/开户行|银行|账号|邮编|地址|电话|E-mail/i.test(label)) {
    return { category: 'bank', importance: 'standard' };
  }
  return { category: 'meta', importance: 'standard' };
}

export function classifyPageSection(
  pageNumber: number,
  cleanText: string,
  hasEmbeddedImages: boolean
): { sectionName: string; pageCode?: string } {
  const codeMatch = cleanText.match(/\b(\d{2}\/\d{2})\b/);
  const pageCode = codeMatch ? codeMatch[1] : undefined;
  const compact = cleanText.replace(/\s+/g, '');
  const head = compact.slice(0, 180);

  if (pageNumber === 1 && compact.length < 80) {
    return { sectionName: '封面 / 风险提示', pageCode };
  }
  if (pageNumber === 2 && compact.length < 80) {
    return { sectionName: '公司简介 (图片页)', pageCode };
  }
  if (compact.includes('公司简介') || compact.includes('公司概况')) {
    return { sectionName: '公司简介', pageCode };
  }

  // 条款目录 / 产品条款导引 (check before 合同目录)
  if (
    head.includes('条款目录') ||
    head.includes('条款阅读指引') ||
    (pageCode && pageCode.endsWith('/18')) ||
    /^\d+\.\d+[\u4e00-\u9fa5]/.test(head) ||
    /条款$/.test(head.slice(0, 40))
  ) {
    return { sectionName: '产品条款', pageCode };
  }

  // 合同目录 must be checked BEFORE 现金价值表 / 保险单 (because 目录 lists them!)
  if (
    head.includes('目录') ||
    (compact.includes('合计：') && compact.includes('保险单') && compact.includes('投保单'))
  ) {
    return { sectionName: '合同目录', pageCode };
  }

  // 个人保险合同扉页
  if (
    (head.includes('个人保险合同') || compact.includes('保单验真') || compact.includes('签章')) &&
    compact.includes('保险合同编号')
  ) {
    return { sectionName: '个人保险合同扉页', pageCode };
  }

  // 批注栏
  if (head.includes('批注栏') || compact.includes('批注栏01/01')) {
    return { sectionName: '批注栏', pageCode };
  }

  // 现金价值表 (including split multi-column headers like "保单年现金...度末价值")
  if (
    head.includes('现金价值表') ||
    head.includes('保单年度末现金价值') ||
    /保单年.*现金.*度末.*价值/.test(head.slice(0, 60))
  ) {
    return { sectionName: '现金价值表', pageCode };
  }

  // 客户服务指南 (must check BEFORE 保险单明细 because P43 交费服务指南 mentions "保险单")
  if (
    head.includes('客户服务指南') ||
    head.includes('交费服务指南') ||
    head.includes('理赔服务指南') ||
    head.includes('保全服务指南') ||
    head.includes('发票服务指南') ||
    /客+户+服+务+指+南+/.test(compact) ||
    compact.includes('客户服务指南0')
  ) {
    return { sectionName: '客户服务指南', pageCode };
  }

  // 保险单明细
  if (
    head.includes('保险单') ||
    head.includes('保险合同编号') ||
    (compact.includes('营业部名称及代码') && compact.includes('银行代理机构名称'))
  ) {
    return { sectionName: '保险单明细', pageCode };
  }

  // 投保提示书 (pages 13-16)
  if (
    head.includes('人身保险投保提示书') ||
    head.includes('投保提示书') ||
    compact.includes('偿付能力报告摘要') ||
    compact.includes('消费维权热线') ||
    compact.includes('如果您选择购买分红保险产品') ||
    compact.includes('如果您为未成年子女购买保险产品')
  ) {
    return { sectionName: '投保提示书', pageCode };
  }

  // 投保单 / 告知声明
  if (
    head.includes('个人人身保险投保单') ||
    head.includes('人身保险投保单') ||
    head.includes('指定受益人') ||
    head.includes('年金领取方式') ||
    head.includes('投保人签名') ||
    compact.includes('投保须知') ||
    compact.includes('投保人声明与授权')
  ) {
    return { sectionName: '投保单 / 告知声明', pageCode };
  }

  // 客户须知
  if (head.includes('客户须知') || (pageNumber === 45 && compact.length < 80)) {
    return { sectionName: '客户须知', pageCode };
  }

  // Fallback 产品条款 body continuation (numbered clauses like 2.6, 10.6, (三)...)
  if (
    /\d+\.\d+[\u4e00-\u9fa5]/.test(compact) ||
    compact.includes('被保险人身故') ||
    compact.includes('责任免除') ||
    compact.includes('解除合同') ||
    compact.includes('保险费的支付')
  ) {
    return { sectionName: '产品条款', pageCode };
  }

  if (hasEmbeddedImages && compact.length < 40) {
    return {
      sectionName: pageNumber >= 44 ? '封底 / 附页 (图片页)' : '图片排版页',
      pageCode,
    };
  }

  return { sectionName: `第 ${pageNumber} 页正文`, pageCode };
}

/**
 * Extracts structured Key-Value pairs from sanitized PDF lines
 */
export function extractKeyValuesFromLines(
  lines: string[],
  pageNumber: number
): PageKeyValueElement[] {
  const results: PageKeyValueElement[] = [];
  const seen = new Set<string>();

  const pushKv = (rawLabel: string, rawVal: string) => {
    const label = rawLabel.replace(/^[|｜\s]+|[|｜\s]+$/g, '').trim();
    if (!label || label.length > 18 || label.length < 2) return;
    if (/^[0-9]/.test(label)) return;
    if (/^(?:第|注|本|如|若|请|温馨|您|因|根据|★)/.test(label)) return;
    const value = rawVal.replace(/^[：:\s]+/, '').trim() || '(空白)';
    const key = `${normalizeKeyLabel(label)}=${value}`;
    if (seen.has(key)) return;
    seen.add(key);

    const { category, importance } = inferCategory(label);
    results.push({
      id: `P${pageNumber}-KV-${results.length + 1}`,
      label,
      value,
      category,
      importance,
      source: 'vector',
    });
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    // Inject separator before packed multi-column labels that had <4pt gap in PDF
    const normalizedLine = line.replace(
      /(?!^)(?=(?:币值单位|合同成立日|投保单号|性别|证件类型|证件号码|证件有效期限|证件有效期|联系电话|出生日期|职业|邮编|网点销售人员工号|银行代理机构名称)[：:])/g,
      ' | '
    );
    const segments = normalizedLine.split(/\s*[|｜]\s*/);
    for (const seg of segments) {
      const parts = seg.split(
        /\s+(?=[\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z/（）()]{1,15}[：:])/
      );
      for (const part of parts) {
        const m = part.match(
          /^([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z/（）()]{1,16})[：:]\s*(.*)$/
        );
        if (m) {
          pushKv(m[1], m[2]);
        }
      }
    }

    // Tabular insurance plan header -> extract 基本保险金额 & 每期保险费 from following data row
    if (/基本保险金额/.test(line) && /每期保险费/.test(line) && i + 1 < lines.length) {
      const dataRow = lines[i + 1];
      const amounts = dataRow.match(/(?:RMB|CNY|¥|￥)\s*[0-9,]+\.\d{2}/gi) || [];
      if (amounts[0]) pushKv('基本保险金额', amounts[0].replace(/\s+/g, ''));
      if (amounts[1]) pushKv('每期保险费', amounts[1].replace(/\s+/g, ''));
    }
  }

  return results;
}

/**
 * Extracts tabular structures from sanitized PDF lines (Cash Values, Plan Summary, TOC, Age Ratio)
 */
function extractTablesFromLines(
  lines: string[],
  sectionName: string,
  pageNumber: number
): PageTableElement[] {
  const tables: PageTableElement[] = [];

  // 1. Cash Value multi-column table
  if (sectionName.includes('现金价值')) {
    const cashRows: Array<{ year: number; label: string; value: string }> = [];
    for (const line of lines) {
      // Match repeating pairs like "1 1921.00 19 42240.25 37 78863.80 55 129377.70"
      const pairMatches = Array.from(
        line.matchAll(/\b(\d{1,3}(?:及以上)?)\s+([0-9,]+\.\d{2})\b/g)
      );
      for (const m of pairMatches) {
        const yrLabel = m[1];
        const yrNum = parseInt(yrLabel, 10);
        if (yrNum >= 1 && yrNum <= 120) {
          cashRows.push({
            year: yrNum,
            label: yrLabel,
            value: m[2],
          });
        }
      }
    }
    if (cashRows.length > 0) {
      cashRows.sort((a, b) => a.year - b.year);
      tables.push({
        id: `P${pageNumber}-TBL-CASH`,
        title: '现金价值明细表 (按保单年度排序)',
        headers: ['保单年度', '现金价值 (元)'],
        rows: cashRows.map((r) => [r.label, r.value]),
        source: 'vector',
      });
    }
  }

  // 2. Policy / Application Insurance Plan rows
  if (sectionName.includes('保险单') || sectionName.includes('投保单')) {
    const planRows: string[][] = [];
    for (const line of lines) {
      if (/(?:RMB|¥|￥)?\s*[0-9,]+\.\d{2}/.test(line) && /(终身|年交|一次交清|\d+年)/.test(line)) {
        planRows.push([line.trim()]);
      }
    }
    if (planRows.length > 0) {
      tables.push({
        id: `P${pageNumber}-TBL-PLAN`,
        title: '保险计划 / 险种保障明细行',
        headers: ['险种计划明细行'],
        rows: planRows,
        source: 'vector',
      });
    }
  }

  // 3. Directory / TOC table
  if (sectionName.includes('目录')) {
    const tocRows: string[][] = [];
    for (const line of lines) {
      const m = line.match(/^([\u4e00-\u9fa5A-Za-z0-9（）()\s]+?)\s+(\d+页)$/);
      if (m) {
        tocRows.push([m[1].trim(), m[2]]);
      }
    }
    if (tocRows.length > 0) {
      tables.push({
        id: `P${pageNumber}-TBL-TOC`,
        title: '合同构成目录页数表',
        headers: ['文档章节', '页数'],
        rows: tocRows,
        source: 'vector',
      });
    }
  }

  // 4. Clauses age payout ratio table
  if (sectionName.includes('条款')) {
    const ratioRows: string[][] = [];
    for (const line of lines) {
      const m = line.match(/^(.{4,24}?)\s+(1\d{2}%)$/);
      if (m) {
        ratioRows.push([m[1].trim(), m[2]]);
      }
    }
    if (ratioRows.length > 0) {
      tables.push({
        id: `P${pageNumber}-TBL-RATIO`,
        title: '给付比例对照表',
        headers: ['年龄区间', '对应给付比例'],
        rows: ratioRows,
        source: 'vector',
      });
    }
  }

  return tables;
}

/**
 * Extracts checkboxes, barcode/QR candidates, and embedded visual element markers
 */
function extractVisualElements(
  lines: string[],
  cleanText: string,
  sectionName: string,
  pageNumber: number,
  hasEmbeddedImages: boolean,
  imageOpCount: number
): PageVisualElement[] {
  const visuals: PageVisualElement[] = [];

  // Checkboxes: "✓男", "☑身份证", "□长期"
  const cbMatches = Array.from(
    cleanText.matchAll(/([✓✔☑□■])\s*([\u4e00-\u9fa5A-Za-z0-9（()）]{1,18})/g)
  );
  const seenCb = new Set<string>();
  for (const m of cbMatches) {
    const checked = m[1] !== '□';
    const label = m[2].trim();
    const key = `${checked}:${label}`;
    if (seenCb.has(key)) continue;
    seenCb.add(key);
    visuals.push({
      id: `P${pageNumber}-CB-${visuals.length + 1}`,
      type: 'CHECKBOX',
      label: `勾选框: ${label}`,
      detail: checked ? `已勾选 (${m[1]})` : '未勾选 (□)',
      checked,
      source: 'vector',
    });
  }

  // Watermarks detected in text layer
  if (/UAT\s*Only/i.test(cleanText)) {
    visuals.push({
      id: `P${pageNumber}-WM-1`,
      type: 'WATERMARK',
      label: '环境水印',
      detail: 'UAT Only 测试水印',
      source: 'vector',
    });
  }

  // Barcode / verification URL hints
  if (/保单验真|二维码|微信扫/.test(cleanText)) {
    visuals.push({
      id: `P${pageNumber}-QR-1`,
      type: 'QR_CODE',
      label: '核验/服务二维码区域',
      detail: '文本层包含二维码导引文字（建议通过 AI 视觉识别确认图像清晰完整）',
      source: 'vector',
    });
  }

  if (sectionName.includes('扉页') && hasEmbeddedImages) {
    visuals.push({
      id: `P${pageNumber}-SEAL-CAND`,
      type: 'SEAL',
      label: '合同专用章 / 总经理签章图像',
      detail: `检测到 ${imageOpCount} 个嵌入图像对象（含印章/签字/二维码），点击「AI 全要素识别」可读取章面文字与核验`,
      source: 'vector',
    });
  } else if (hasEmbeddedImages && imageOpCount > 0 && visuals.length === 0) {
    visuals.push({
      id: `P${pageNumber}-IMG-CAND`,
      type: 'LOGO',
      label: '嵌入图像 / 图形对象',
      detail: `检测到 ${imageOpCount} 个图像渲染指令，可通过 AI Vision 识别图像内全部文本与元素`,
      source: 'vector',
    });
  }

  // Explicit barcode number on application page
  for (const line of lines) {
    if (/^\d{14,18}$/.test(line.trim()) && sectionName.includes('投保单')) {
      visuals.push({
        id: `P${pageNumber}-BAR-1`,
        type: 'BARCODE',
        label: '投保单条形码编号',
        detail: line.trim(),
        source: 'vector',
      });
    }
  }

  return visuals;
}

/**
 * Deterministically builds comparable page elements from PDF.js vector extraction.
 * Flags image-heavy / image-only pages (`needsVisionOcr = true`) so the backend
 * Vision OCR guarantees 100% of every page is recognized.
 */
export function extractPageElementsFromVector(
  page: PdfPageData
): PageComparableElements {
  const sanitizedLines = page.lines
    .map((l) => sanitizePdfText(l))
    .filter((l) => l.length > 0);
  const cleanText = sanitizedLines.join('\n');
  const hasEmbeddedImages = Boolean(page.hasEmbeddedImages);
  const imageOpCount = page.imageOpCount ?? 0;

  const { sectionName, pageCode } = classifyPageSection(
    page.pageNumber,
    cleanText,
    hasEmbeddedImages
  );

  const headings: string[] = [];
  for (const l of sanitizedLines) {
    if (
      l.length >= 2 &&
      l.length <= 42 &&
      (/(?:^第[一二三四五六七八九十\d]+[条章节])|(?:^\d+\.\d+\s+[\u4e00-\u9fa5])|(?:^(?:保险合同|公司简介|个人保险合同|目录|保险单|现金价值表|个人人身保险投保单|投保须知|人身保险投保提示书|客户服务指南|理赔服务指南|保全服务指南|批注栏|客户须知))/.test(
        l
      ))
    ) {
      if (!headings.includes(l)) headings.push(l);
    }
  }

  const keyValues = extractKeyValuesFromLines(sanitizedLines, page.pageNumber);
  const tables = extractTablesFromLines(
    sanitizedLines,
    sectionName,
    page.pageNumber
  );
  const visualElements = extractVisualElements(
    sanitizedLines,
    cleanText,
    sectionName,
    page.pageNumber,
    hasEmbeddedImages,
    imageOpCount
  );

  const paragraphs = sanitizedLines.filter(
    (l) => l.length > 28 && !headings.includes(l)
  );

  // Clean char count excluding whitespace
  const vectorCharCount = cleanText.replace(/\s+/g, '').length;

  // 1) Pure image / scanned body pages (0 chars or sidebar-only <60 chars) -> must OCR
  const needsVisionOcr = vectorCharCount < 60;

  // 2) Mixed vector + critical embedded images (seal/QR/signature pages like 扉页 or 投保单签名页)
  //    Exclude short-but-complete pure text pages like 合同目录 and 批注栏
  const isSparseCompleteTextPage =
    sectionName.includes('目录') || sectionName.includes('批注栏');
  const isHybridPending =
    !needsVisionOcr &&
    hasEmbeddedImages &&
    !isSparseCompleteTextPage &&
    (sectionName.includes('扉页') ||
      (sectionName.includes('投保单') && vectorCharCount < 220) ||
      vectorCharCount < 160);

  const recognitionMode: PageComparableElements['recognitionMode'] =
    needsVisionOcr
      ? 'PENDING_OCR'
      : isHybridPending
      ? 'HYBRID_PENDING'
      : 'VECTOR_TEXT';

  const hasVisualSecurityElements =
    hasEmbeddedImages &&
    (sectionName.includes('扉页') ||
      sectionName.includes('投保单') ||
      sectionName.includes('服务指南') ||
      needsVisionOcr ||
      isHybridPending);

  return {
    pageNumber: page.pageNumber,
    sectionName,
    pageCode,
    recognitionMode,
    needsVisionOcr,
    hasVisualSecurityElements,
    hasEmbeddedImages,
    imageOpCount,
    vectorCharCount,
    headings,
    keyValues,
    tables,
    visualElements,
    paragraphs,
    fullText: cleanText,
  };
}

/**
 * Merges server-side AI Vision OCR structured result into the page's comparable elements,
 * guaranteeing that image-only & hybrid pages expose full comparable fields, tables,
 * seals, QR codes, barcodes, checkboxes, and paragraphs.
 */
export function mergeVisionOcrIntoPageElements(
  base: PageComparableElements,
  ocr: VisionPageRecognitionResult
): PageComparableElements {
  const mergedKv: PageKeyValueElement[] = [...base.keyValues];
  const existingKvKeys = new Set(
    mergedKv.map((kv) => `${normalizeKeyLabel(kv.label)}=${normalizeCompareValue(kv.value)}`)
  );

  for (const item of ocr.keyValues || []) {
    const k = `${normalizeKeyLabel(item.label)}=${normalizeCompareValue(item.value)}`;
    if (!existingKvKeys.has(k) && item.label.trim()) {
      existingKvKeys.add(k);
      mergedKv.push({
        id: `P${base.pageNumber}-OCR-KV-${mergedKv.length + 1}`,
        label: item.label.trim(),
        value: item.value.trim() || '(空白)',
        category: item.category || 'meta',
        importance: item.importance || 'standard',
        source: 'ocr',
      });
    }
  }

  const mergedTables: PageTableElement[] = [...base.tables];
  for (const t of ocr.tables || []) {
    if (t.rows && t.rows.length > 0) {
      mergedTables.push({
        id: `P${base.pageNumber}-OCR-TBL-${mergedTables.length + 1}`,
        title: t.title || 'AI 识别表格',
        headers: t.headers || [],
        rows: t.rows,
        source: 'ocr',
      });
    }
  }

  // Prefer detailed OCR visual elements over generic candidate placeholders
  const keptVectorVisuals = base.visualElements.filter(
    (v) => !v.id.endsWith('-CAND')
  );
  const mergedVisuals: PageVisualElement[] = [...keptVectorVisuals];
  const existingVisKeys = new Set(
    mergedVisuals.map((v) => `${v.type}:${normalizeCompareValue(v.label)}`)
  );

  for (const v of ocr.visualElements || []) {
    const vk = `${v.type}:${normalizeCompareValue(v.label)}`;
    if (!existingVisKeys.has(vk)) {
      existingVisKeys.add(vk);
      mergedVisuals.push({
        id: `P${base.pageNumber}-OCR-VIS-${mergedVisuals.length + 1}`,
        type: v.type,
        label: v.label,
        detail: v.detail,
        checked: v.checked,
        source: 'ocr',
      });
    }
  }

  const mergedHeadings = Array.from(
    new Set([...base.headings, ...(ocr.headings || []).filter(Boolean)])
  );

  const mergedParagraphs =
    base.paragraphs.length >= (ocr.paragraphs?.length || 0)
      ? base.paragraphs
      : ocr.paragraphs || base.paragraphs;

  const combinedFullText =
    base.vectorCharCount < 180
      ? ocr.fullText || base.fullText
      : `${base.fullText}\n\n[视觉 OCR 补充识别]\n${ocr.fullText || ''}`.trim();

  const nextMode: PageComparableElements['recognitionMode'] =
    base.vectorCharCount >= 60
      ? 'HYBRID'
      : ocr.ocrEngineType === 'local-tesseract'
      ? 'LOCAL_OCR'
      : 'VISION_OCR';

  return {
    ...base,
    sectionName:
      ocr.sectionName && ocr.sectionName.trim().length > 0
        ? ocr.sectionName
        : base.sectionName,
    pageCode: ocr.pageCode || base.pageCode,
    recognitionMode: nextMode,
    needsVisionOcr: false,
    headings: mergedHeadings,
    keyValues: mergedKv,
    tables: mergedTables,
    visualElements: mergedVisuals,
    paragraphs: mergedParagraphs,
    fullText: combinedFullText,
    ocrNote: ocr.ocrNote,
    ocrEngineType: ocr.ocrEngineType,
  };
}

/**
 * Compares all structured elements of a single page across Old PDF, New PDF,
 * and optional XML ground truth.
 */
export function comparePageElements(
  pageNumber: number,
  oldEl?: PageComparableElements,
  newEl?: PageComparableElements,
  parsedXml?: ParsedXmlDataset
): PageComparisonSummary {
  const sectionName =
    oldEl?.sectionName || newEl?.sectionName || `第 ${pageNumber} 页`;
  const oldMode = oldEl?.recognitionMode || 'PENDING_OCR';
  const newMode = newEl?.recognitionMode || 'PENDING_OCR';

  const diffs: PageElementDiffItem[] = [];
  let comparableCount = 0;

  if (!oldEl && !newEl) {
    return {
      pageNumber,
      sectionName,
      oldMode,
      newMode,
      comparableCount: 0,
      diffCount: 0,
      blockerCount: 0,
      diffs: [],
    };
  }

  // XML ground truth lookup map for critical policy fields
  const xmlLookup = new Map<string, string>();
  if (parsedXml) {
    xmlLookup.set('保险合同编号', parsedXml.lcCont.contNo);
    xmlLookup.set('保单合同号', parsedXml.lcCont.contNo);
    xmlLookup.set('投保单号', parsedXml.lcCont.prtNo);
    xmlLookup.set('投保单印刷号', parsedXml.lcCont.prtNo);
    xmlLookup.set('投保人姓名', parsedXml.lcCont.appntName);
    xmlLookup.set('被保险人姓名', parsedXml.lcInsured.insuredName);
    xmlLookup.set('合同生效日', parsedXml.lcCont.cValiDate);
    xmlLookup.set('每期保险费', parsedXml.lcPol.prem);
    xmlLookup.set('基本保险金额', parsedXml.lcPol.amnt);
    xmlLookup.set('首期保险费合计', parsedXml.lcCont.shiftPremAndPrem);
    xmlLookup.set('邮编', parsedXml.lcCont.appntZipCode);
    xmlLookup.set('邮政编码', parsedXml.lcCont.appntZipCode);
  }

  const findXmlTruth = (label: string): string | undefined => {
    const norm = normalizeKeyLabel(label);
    for (const [k, v] of xmlLookup.entries()) {
      if (norm.includes(k) || k.includes(norm)) return v;
    }
    return undefined;
  };

  // Single-side mode: report extracted comparable element count cleanly without false diff alerts
  if (!oldEl || !newEl) {
    const active = (oldEl || newEl)!;
    comparableCount =
      active.keyValues.length +
      active.tables.reduce((acc, t) => acc + t.rows.length, 0) +
      active.visualElements.length;

    return {
      pageNumber,
      sectionName,
      oldMode,
      newMode,
      comparableCount,
      diffCount: 0,
      blockerCount: 0,
      diffs: [],
      oldElements: oldEl,
      newElements: newEl,
    };
  }

  // Two-sided full element comparison (Old PDF vs New PDF)
  // 1. Key-Value pairs
  const oldKvMap = new Map<string, PageKeyValueElement>();
  oldEl.keyValues.forEach((kv) => oldKvMap.set(normalizeKeyLabel(kv.label), kv));
  const newKvMap = new Map<string, PageKeyValueElement>();
  newEl.keyValues.forEach((kv) => newKvMap.set(normalizeKeyLabel(kv.label), kv));

  const allKvKeys = Array.from(
    new Set([...oldKvMap.keys(), ...newKvMap.keys()])
  );
  comparableCount += allKvKeys.length;

  for (const key of allKvKeys) {
    const o = oldKvMap.get(key);
    const n = newKvMap.get(key);
    const label = o?.label || n?.label || key;
    const oldVal = o?.value ?? '(缺失)';
    const newVal = n?.value ?? '(缺失)';
    if (normalizeCompareValue(oldVal) !== normalizeCompareValue(newVal)) {
      const importance = o?.importance || n?.importance || 'standard';
      const sev: DiffSeverity =
        importance === 'critical' ? 'blocker' : 'major';
      diffs.push({
        id: `P${pageNumber}-DIFF-${diffs.length + 1}`,
        pageNumber,
        sectionName,
        category: 'KEY_VALUE_DIFF',
        elementLabel: label,
        oldValue: oldVal,
        newValue: newVal,
        xmlValue: findXmlTruth(label),
        severity: sev,
        note:
          newVal === '(缺失)' || newVal === '(空白)'
            ? `新平台第${pageNumber}页字段「${label}」缺失或为空，旧平台为 "${oldVal}"`
            : `第${pageNumber}页字段「${label}」新旧不一致：旧="${oldVal}"，新="${newVal}"`,
      });
    }
  }

  // 2. Tables cell-by-cell comparison
  const maxTables = Math.max(oldEl.tables.length, newEl.tables.length);
  for (let ti = 0; ti < maxTables; ti++) {
    const ot = oldEl.tables[ti];
    const nt = newEl.tables[ti];
    const title = ot?.title || nt?.title || `表格 #${ti + 1}`;
    const oRows = ot?.rows || [];
    const nRows = nt?.rows || [];
    const maxR = Math.max(oRows.length, nRows.length);
    comparableCount += maxR;

    for (let r = 0; r < maxR; r++) {
      const oRowStr = (oRows[r] || []).join(' | ');
      const nRowStr = (nRows[r] || []).join(' | ');
      if (normalizeCompareValue(oRowStr) !== normalizeCompareValue(nRowStr)) {
        diffs.push({
          id: `P${pageNumber}-DIFF-${diffs.length + 1}`,
          pageNumber,
          sectionName,
          category: 'TABLE_CELL_DIFF',
          elementLabel: `${title} · 第${r + 1}行`,
          oldValue: oRowStr || '(空行)',
          newValue: nRowStr || '(空行)',
          severity: sectionName.includes('现金价值') || sectionName.includes('保险单')
            ? 'blocker'
            : 'major',
          note: `表格「${title}」第 ${r + 1} 行单元格内容不一致`,
        });
      }
    }
  }

  // 3. Visual Elements & Checkboxes
  const oldVisMap = new Map<string, PageVisualElement>();
  oldEl.visualElements.forEach((v) =>
    oldVisMap.set(`${v.type}:${normalizeKeyLabel(v.label)}`, v)
  );
  const newVisMap = new Map<string, PageVisualElement>();
  newEl.visualElements.forEach((v) =>
    newVisMap.set(`${v.type}:${normalizeKeyLabel(v.label)}`, v)
  );
  const allVisKeys = Array.from(
    new Set([...oldVisMap.keys(), ...newVisMap.keys()])
  );
  comparableCount += allVisKeys.length;

  for (const vk of allVisKeys) {
    const ov = oldVisMap.get(vk);
    const nv = newVisMap.get(vk);
    const label = ov?.label || nv?.label || vk;
    const isCheckbox = (ov?.type || nv?.type) === 'CHECKBOX';

    if (isCheckbox) {
      if (ov?.checked !== nv?.checked) {
        diffs.push({
          id: `P${pageNumber}-DIFF-${diffs.length + 1}`,
          pageNumber,
          sectionName,
          category: 'CHECKBOX_STATE_DIFF',
          elementLabel: label,
          oldValue: ov ? ov.detail : '(未检出)',
          newValue: nv ? nv.detail : '(未检出)',
          severity: 'major',
          note: `勾选框状态不一致：旧=${ov?.detail || '无'}，新=${nv?.detail || '无'}`,
        });
      }
    } else if (!ov || !nv || normalizeCompareValue(ov.detail) !== normalizeCompareValue(nv.detail)) {
      diffs.push({
        id: `P${pageNumber}-DIFF-${diffs.length + 1}`,
        pageNumber,
        sectionName,
        category: 'VISUAL_ELEMENT_DIFF',
        elementLabel: label,
        oldValue: ov?.detail || '(缺失)',
        newValue: nv?.detail || '(缺失)',
        severity: (ov?.type || nv?.type) === 'SEAL' ? 'blocker' : 'minor',
        note: `视觉元素「${label}」在双版页面存在差异`,
      });
    }
  }

  // 4. Page code & paragraph text diffs (when not already captured in KV/tables)
  if (
    oldEl.pageCode &&
    newEl.pageCode &&
    oldEl.pageCode !== newEl.pageCode
  ) {
    comparableCount += 1;
    diffs.push({
      id: `P${pageNumber}-DIFF-${diffs.length + 1}`,
      pageNumber,
      sectionName,
      category: 'TEXT_CLAUSE_DIFF',
      elementLabel: '分节页码角标',
      oldValue: oldEl.pageCode,
      newValue: newEl.pageCode,
      severity: 'minor',
      note: `分节页码标示不一致（旧=${oldEl.pageCode}，新=${newEl.pageCode}），可能存在分页偏移`,
    });
  }

  return {
    pageNumber,
    sectionName,
    oldMode,
    newMode,
    comparableCount,
    diffCount: diffs.length,
    blockerCount: diffs.filter((d) => d.severity === 'blocker').length,
    diffs,
    oldElements: oldEl,
    newElements: newEl,
  };
}
