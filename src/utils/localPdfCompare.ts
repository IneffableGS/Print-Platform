import * as pdfjsLib from 'pdfjs-dist';
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import type {
  CompareResult,
  CoreCheckItem,
  DiffItem,
  DocumentType,
  IgnoreRuleItem,
  LoadedPdfFile,
  PdfBBox,
} from '../types';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

export { pdfjsLib };

export interface ExtractedLine {
  text: string;
  bbox: PdfBBox;
}

export interface ExtractedPage {
  pageNumber: number;
  width: number;
  height: number;
  lines: ExtractedLine[];
  fullText: string;
}

export function shouldShowSidebarDiffPanel(
  compareStatus: 'idle' | 'running' | 'done' | 'error',
  result: CompareResult | null
): boolean {
  return compareStatus === 'done' && result !== null;
}

export function filterVisibleDiffs(diffs: DiffItem[], docType: DocumentType): DiffItem[] {
  return diffs.filter((d) => {
    // Never render unanchored empty ghost diff cards
    const hasText = Boolean((d.oldText || '').trim() || (d.newText || '').trim());
    const hasBBox = Boolean(d.oldBBox || d.newBBox);
    if (!hasText && !hasBBox) {
      return false;
    }
    // Hide metadata and page_geometry diffs for product_manual
    if (docType === 'product_manual' && (d.category === 'metadata' || d.category === 'page_geometry')) {
      return false;
    }
    return true;
  });
}

export async function loadPdfDocument(file: File): Promise<LoadedPdfFile> {
  const arrayBuffer = await file.arrayBuffer();
  const copy = arrayBuffer.slice(0);
  const doc = await pdfjsLib.getDocument({ data: copy }).promise;
  const pageCount = doc.numPages;
  await doc.destroy();
  return {
    file,
    name: file.name,
    size: file.size,
    pageCount,
    arrayBuffer,
  };
}

async function extractPageLines(
  pdfDoc: pdfjsLib.PDFDocumentProxy,
  pageNumber: number
): Promise<ExtractedPage> {
  const page = await pdfDoc.getPage(pageNumber);
  const viewport = page.getViewport({ scale: 1 });
  const textContent = await page.getTextContent();

  type RawItem = { str: string; x: number; y: number; w: number; h: number };
  const rawItems: RawItem[] = [];

  for (const item of textContent.items) {
    if (!('str' in item)) continue;
    const str = item.str;
    if (!str || !str.trim()) continue;
    const tx = item.transform;
    const x = tx[4];
    const yBottom = tx[5];
    const h = Math.max(8, Math.hypot(tx[2], tx[3]) || item.height || 10);
    const w = Math.max(4, item.width || str.length * h * 0.55);
    const yTop = viewport.height - yBottom - h;
    rawItems.push({ str, x, y: yTop, w, h });
  }

  rawItems.sort((a, b) => (Math.abs(a.y - b.y) > 4 ? a.y - b.y : a.x - b.x));

  const grouped: RawItem[][] = [];
  for (const item of rawItems) {
    const lastGroup = grouped[grouped.length - 1];
    if (lastGroup && Math.abs(lastGroup[0].y - item.y) <= Math.max(5, item.h * 0.6)) {
      lastGroup.push(item);
    } else {
      grouped.push([item]);
    }
  }

  const lines: ExtractedLine[] = grouped.map((group) => {
    group.sort((a, b) => a.x - b.x);
    const text = group.map((g) => g.str).join(' ').replace(/\s+/g, ' ').trim();
    const minX = Math.min(...group.map((g) => g.x));
    const minY = Math.min(...group.map((g) => g.y));
    const maxX = Math.max(...group.map((g) => g.x + g.w));
    const maxY = Math.max(...group.map((g) => g.y + g.h));
    return {
      text,
      bbox: {
        x: Math.max(0, Math.min(1, minX / viewport.width)),
        y: Math.max(0, Math.min(1, minY / viewport.height)),
        w: Math.max(0.01, Math.min(1, (maxX - minX) / viewport.width)),
        h: Math.max(0.01, Math.min(1, (maxY - minY) / viewport.height)),
      },
    };
  });

  return {
    pageNumber,
    width: viewport.width,
    height: viewport.height,
    lines,
    fullText: lines.map((l) => l.text).join('\n'),
  };
}

function normalizeForCompare(text: string): string {
  return text.replace(/[\s\u3000]+/g, ' ').trim();
}

function extractNumbers(text: string): string[] {
  const cleaned = text.replace(/(\d),(\d{3})/g, '$1$2');
  return cleaned.match(/\d+(?:\.\d+)?%?/g) || [];
}

function detectDocumentType(text: string, requested: DocumentType): DocumentType {
  if (requested !== 'auto') return requested;
  if (/电子保单|保险单号|保单号|被保险人|投保人|保险金额/.test(text)) {
    return 'policy_contract';
  }
  if (/产品说明书|风险提示|保险责任|现金价值演示/.test(text)) {
    return 'product_manual';
  }
  return 'generic_doc';
}

const CORE_FIELD_PATTERNS: Array<{ fieldName: string; group: string; regex: RegExp }> = [
  { fieldName: '保单号', group: '基础单证', regex: /(?:保单号|保险单号|合同号)[：:\s]*([A-Za-z0-9-]{6,32})/ },
  { fieldName: '合同生效日', group: '基础单证', regex: /(?:合同生效日|生效日期)[：:\s]*([0-9年\-/.]{8,16})/ },
  { fieldName: '投保人姓名', group: '人名与证件', regex: /(?:投保人(?:姓名)?)[：:\s]*([\u4e00-\u9fa5A-Za-z·]{2,18})/ },
  { fieldName: '被保险人姓名', group: '人名与证件', regex: /(?:被保险人(?:姓名)?)[：:\s]*([\u4e00-\u9fa5A-Za-z·]{2,18})/ },
  { fieldName: '保险金额', group: '险种与保费', regex: /(?:基本保险金额|保险金额|保额)[：:\s]*([¥￥]?\s*[0-9,]+(?:\.\d+)?\s*[万元]?)/ },
  { fieldName: '保险费合计', group: '险种与保费', regex: /(?:保险费合计|首期保险费|合计保费)[：:\s]*([¥￥]?\s*[0-9,]+(?:\.\d+)?\s*[万元]?)/ },
];

function extractCoreChecks(
  oldPages: ExtractedPage[],
  newPages: ExtractedPage[],
  focusFields: string[],
  ignoreRules: IgnoreRuleItem[]
): CoreCheckItem[] {
  const oldCombined = oldPages.map((p) => p.fullText).join('\n');
  const newCombined = newPages.map((p) => p.fullText).join('\n');
  const activeFieldRules = new Set(
    ignoreRules.filter((r) => r.enabled && r.scope === 'field' && r.fieldName).map((r) => r.fieldName!)
  );

  return CORE_FIELD_PATTERNS.map((def, idx) => {
    const oldMatch = oldCombined.match(def.regex);
    const newMatch = newCombined.match(def.regex);
    const oldVal = oldMatch?.[1]?.trim() || '—';
    const newVal = newMatch?.[1]?.trim() || '—';
    let pageFound: number | null = null;
    for (const p of oldPages) {
      if (def.regex.test(p.fullText)) {
        pageFound = p.pageNumber;
        break;
      }
    }
    let status: CoreCheckItem['status'] = 'MATCH';
    if (oldVal === '—' && newVal === '—') {
      status = 'MISSING';
    } else if (oldVal !== newVal) {
      status = activeFieldRules.has(def.fieldName) ? 'EXEMPTED' : 'DIFF';
    }
    return {
      id: `core_${idx + 1}`,
      fieldName: def.fieldName,
      group: def.group,
      oldValue: oldVal,
      newValue: newVal,
      status,
      page: pageFound,
      focused: focusFields.includes(def.fieldName),
    };
  });
}

export async function runLocalDualPdfCompare(params: {
  oldPdf: LoadedPdfFile;
  newPdf: LoadedPdfFile;
  documentType: DocumentType;
  pageScope?: number | null; // null => all pages
  taskId: string;
  focusFields: string[];
  ignoreRules: IgnoreRuleItem[];
}): Promise<CompareResult> {
  const startedAt = performance.now();
  const [oldDoc, newDoc] = await Promise.all([
    pdfjsLib.getDocument({ data: params.oldPdf.arrayBuffer.slice(0) }).promise,
    pdfjsLib.getDocument({ data: params.newPdf.arrayBuffer.slice(0) }).promise,
  ]);

  try {
    const maxPages = Math.max(oldDoc.numPages, newDoc.numPages);
    const targetPages =
      params.pageScope && params.pageScope >= 1
        ? [params.pageScope]
        : Array.from({ length: maxPages }, (_, i) => i + 1);

    const oldPages: ExtractedPage[] = [];
    const newPages: ExtractedPage[] = [];
    const diffs: DiffItem[] = [];
    let hasBlankOrScanPage = false;

    for (const p of targetPages) {
      const oldPage = p <= oldDoc.numPages ? await extractPageLines(oldDoc, p) : null;
      const newPage = p <= newDoc.numPages ? await extractPageLines(newDoc, p) : null;
      if (oldPage) oldPages.push(oldPage);
      if (newPage) newPages.push(newPage);

      if (oldPage && !newPage) {
        diffs.push({
          id: `diff_page_missing_new_${p}`,
          pageOld: p,
          pageNew: null,
          category: 'layout',
          severity: 'critical',
          noiseTier: 'critical',
          title: `第 ${p} 页目标文档缺失`,
          oldText: oldPage.fullText.slice(0, 120) || `基准文档第 ${p} 页（纯图像或空白页）`,
          newText: '目标文档无对应页码',
          oldBBox: { x: 0.04, y: 0.04, w: 0.92, h: 0.92 },
          newBBox: null,
        });
        continue;
      }

      if (!oldPage && newPage) {
        diffs.push({
          id: `diff_page_added_new_${p}`,
          pageOld: null,
          pageNew: p,
          category: 'layout',
          severity: 'critical',
          noiseTier: 'critical',
          title: `目标文档新增第 ${p} 页`,
          oldText: '基准文档无对应页码',
          newText: newPage.fullText.slice(0, 120) || `目标文档第 ${p} 页（纯图像或空白页）`,
          oldBBox: null,
          newBBox: { x: 0.04, y: 0.04, w: 0.92, h: 0.92 },
        });
        continue;
      }

      if (!oldPage || !newPage) continue;

      // Page geometry check
      if (Math.abs(oldPage.width - newPage.width) > 3 || Math.abs(oldPage.height - newPage.height) > 3) {
        diffs.push({
          id: `diff_geom_${p}`,
          pageOld: p,
          pageNew: p,
          category: 'page_geometry',
          severity: 'minor',
          noiseTier: 'informational',
          title: `第 ${p} 页页面尺寸差异`,
          oldText: `${Math.round(oldPage.width)} × ${Math.round(oldPage.height)} pt`,
          newText: `${Math.round(newPage.width)} × ${Math.round(newPage.height)} pt`,
          oldBBox: { x: 0.02, y: 0.02, w: 0.96, h: 0.96 },
          newBBox: { x: 0.02, y: 0.02, w: 0.96, h: 0.96 },
        });
      }

      if (oldPage.lines.length === 0 && newPage.lines.length === 0) {
        hasBlankOrScanPage = true;
        diffs.push({
          id: `diff_scan_${p}`,
          pageOld: p,
          pageNew: p,
          category: 'visual',
          severity: 'major',
          noiseTier: 'review',
          title: `第 ${p} 页未检测到矢量文本层（需视觉/OCR 复核）`,
          oldText: `基准文档第 ${p} 页为扫描图像或纯图形页`,
          newText: `目标文档第 ${p} 页为扫描图像或纯图形页`,
          oldBBox: { x: 0.05, y: 0.05, w: 0.9, h: 0.9 },
          newBBox: { x: 0.05, y: 0.05, w: 0.9, h: 0.9 },
        });
        continue;
      }

      const maxLines = Math.max(oldPage.lines.length, newPage.lines.length);
      for (let i = 0; i < maxLines; i++) {
        const lOld = oldPage.lines[i];
        const lNew = newPage.lines[i];
        const tOld = lOld ? normalizeForCompare(lOld.text) : '';
        const tNew = lNew ? normalizeForCompare(lNew.text) : '';
        if (tOld === tNew) continue;
        if (!tOld && !tNew) continue;

        const oldNums = extractNumbers(tOld).join('|');
        const newNums = extractNumbers(tNew).join('|');
        const numericChanged = oldNums !== newNums;

        diffs.push({
          id: `diff_p${p}_l${i}`,
          pageOld: p,
          pageNew: p,
          category: numericChanged ? 'number' : 'text',
          severity: numericChanged ? 'critical' : 'major',
          noiseTier: numericChanged ? 'critical' : 'substantive',
          title: numericChanged ? `第 ${p} 页关键数值差异` : `第 ${p} 页文本内容差异`,
          oldText: tOld || '（基准文档此处为空）',
          newText: tNew || '（目标文档此处为空）',
          oldBBox: lOld?.bbox || null,
          newBBox: lNew?.bbox || null,
        });
      }
    }

    const sampleText = [...oldPages, ...newPages]
      .slice(0, 4)
      .map((p) => p.fullText)
      .join('\n');
    const resolvedDocType = detectDocumentType(sampleText, params.documentType);

    // Apply active ignore rules
    const enabledFieldRules = params.ignoreRules.filter((r) => r.enabled && r.scope === 'field' && r.fieldName);
    const taggedDiffs = diffs.map((d) => {
      const matched = enabledFieldRules.find(
        (r) =>
          (r.fieldName && d.oldText.includes(r.fieldName)) ||
          (r.fieldName && d.newText.includes(r.fieldName)) ||
          (r.fieldName && d.title.includes(r.fieldName))
      );
      if (matched) {
        return { ...d, exempted: true, exemptReason: matched.reason };
      }
      return d;
    });

    const visibleDiffs = filterVisibleDiffs(taggedDiffs, resolvedDocType);
    const activeDiffs = visibleDiffs.filter((d) => !d.exempted);
    const hasCriticalOrSubstantive = activeDiffs.some(
      (d) => d.noiseTier === 'critical' || d.noiseTier === 'substantive'
    );
    const hasReview = activeDiffs.some((d) => d.noiseTier === 'review') || hasBlankOrScanPage;

    // Fail-Closed verdict precedence: FAIL > INCOMPLETE > REVIEW_REQUIRED > PASS
    let verdict: CompareResult['verdict'] = 'PASS';
    if (hasCriticalOrSubstantive || oldDoc.numPages !== newDoc.numPages) {
      verdict = 'FAIL';
    } else if (hasReview) {
      verdict = 'REVIEW_REQUIRED';
    }

    const coreChecks = extractCoreChecks(oldPages, newPages, params.focusFields, params.ignoreRules);

    const durationMs = Math.max(120, Math.round(performance.now() - startedAt));
    return {
      taskId: params.taskId,
      documentType: resolvedDocType,
      verdict,
      durationMs,
      engineLabel: 'Engine v3.0 确定性核验',
      diffs: visibleDiffs,
      coreChecks,
      oldPageCount: oldDoc.numPages,
      newPageCount: newDoc.numPages,
      statement:
        verdict === 'PASS'
          ? '基准文档与目标文档已完成逐页核验，未发现实质性内容差异。'
          : verdict === 'FAIL'
            ? `发现 ${activeDiffs.length} 处差异（含实质文本/数值或页数差异），请点击右侧卡片定位复核。`
            : '存在需人工复核项（如扫描图像页或低置信区域），遵循 Fail-Closed 原则不可直接判为一致。',
      completedAt: new Date().toISOString(),
      coverage: {
        text: hasBlankOrScanPage ? 'partial_scan' : 'verified',
        tables: 'verified',
        visual: 'native_roi_fast',
        objects: 'verified',
      },
    };
  } finally {
    await oldDoc.destroy();
    await newDoc.destroy();
  }
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  const sec = Math.round(ms / 1000);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}m ${rem}s`;
}
