export type PdfCompareVerdict = '一致' | '存在异常' | '需复核' | '无法判定';

export type PdfCompareDiffType =
  | 'business_content'
  | 'text'
  | 'numeric'
  | 'table_data'
  | 'graphic'
  | 'qr'
  | 'page_structure'
  | 'layout'
  | 'technical'
  | 'undetermined';

export interface PdfBBoxPct {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PdfBBoxPdf {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface PdfCompareFile {
  name: string;
  size: number;
  sha256: string;
  pageCount: number;
  pdfVersion: string;
}

export interface PdfCompareCoverage {
  text: string;
  tables: string;
  vectors: string;
  images: string;
  visual: string;
  ocr: string;
  qr: string;
  notes: string[];
}

export interface PdfPageMatch {
  relation: string;
  oldPages: number[];
  newPages: number[];
  oldPage: number | null;
  newPage: number | null;
  score: number | null;
  confident: boolean;
  needsReview: boolean;
  reason: string;
}

export interface PdfCompareDiff {
  id: string;
  diffType: PdfCompareDiffType;
  risk: 'high' | 'medium' | 'low';
  confidence: number;
  needsReview: boolean;
  oldPage: number | null;
  newPage: number | null;
  oldText: string;
  newText: string;
  oldBBox: PdfBBoxPct | null;
  newBBox: PdfBBoxPct | null;
  oldBBoxPdf: PdfBBoxPdf | null;
  newBBoxPdf: PdfBBoxPdf | null;
  method: string;
  evidence: Record<string, unknown>;
}

export interface PdfVisualPage {
  oldPage: number;
  newPage: number;
  ssimBefore?: number;
  ssimAfter?: number;
  meanAbsDiffBefore?: number;
  meanAbsDiffAfter?: number;
  shiftDx?: number;
  shiftDy?: number;
  heatmapBefore?: string;
  heatmapAfter?: string;
  error?: string;
}

export interface PdfCompareTask {
  id: string;
  status: string;
  verdict: PdfCompareVerdict;
  statement: string;
  createdAt: string;
  finishedAt: string | null;
  oldFile: PdfCompareFile;
  newFile: PdfCompareFile;
  summary: {
    oldPageCount: number;
    newPageCount: number;
    matchedPages: number;
    addedPages: number;
    missingPages: number;
    splitMergeCandidates: number;
    diffCount: number;
    highRiskCount: number;
    reviewCount: number;
    coverage: PdfCompareCoverage;
  };
  pageMatches: PdfPageMatch[];
  diffs: PdfCompareDiff[];
  visualPages?: PdfVisualPage[];
  limitations: string[];
  error: string;
  reviews: Record<string, { status: string; note: string; updatedAt: string }>;
}

export const DIFF_TYPE_LABEL: Record<PdfCompareDiffType, string> = {
  business_content: '业务内容差异',
  text: '文字差异',
  numeric: '数值差异',
  table_data: '表格数据差异',
  graphic: '图形差异',
  qr: '二维码差异',
  page_structure: '页面结构差异',
  layout: '版面差异',
  technical: '技术性差异',
  undetermined: '无法判定',
};
