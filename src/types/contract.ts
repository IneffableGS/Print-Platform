/**
 * Insurance Policy Contract Diff & Diagnostic Types
 */

export interface ParsedXmlDataset {
  control: {
    contType: string;
    template: string;
    xmlDataSource: string;
  };
  lcCont: {
    contNo: string;
    prtNo: string;
    cValiDate: string;
    currency: string;
    payIntv: string;
    appntName: string;
    appntIDType: string;
    appntIDNo: string;
    appntBirthday: string;
    appntPostalAddress: string;
    appntZipCode: string;
    appntMobile: string;
    appntBankAccNo: string;
    manageCom: string;
    manageName: string;
    agentGroupName: string;
    agentName: string;
    agentCode: string;
    agentNameAndCode: string;
    bankAgentName: string;
    prem: string;
    shiftPrem: string;
    shiftPremAndPrem: string;
    content1: string;
    signDate: string;
    servicePhone: string;
    sumPrem: string;
    bankName: string;
    contFoundDate: string;
    policyVerifyUrl: string;
  };
  lcInsured: {
    insuredName: string;
    insuredSex: string;
    insuredAge: string;
    insuredIDType: string;
    insuredIDNo: string;
    relationToAppnt: string;
    insuredBnfLot: string;
    occupation: string;
    mobile: string;
  };
  lcBnfAlive: {
    beneficiaryText: string;
  };
  lcPol: {
    riskCode: string;
    riskName: string;
    amnt: string;
    prem: string;
    payIntv: string;
    cValiDate: string;
    cValiDateToEnd: string;
    years: string;
    payYears: string;
    payMode: string;
  };
  cashValues: Array<{
    years: number;
    cashValue: string;
    riskName: string;
    insuredName: string;
  }>;
}

export type DiffSeverity = 'blocker' | 'major' | 'minor';

export type DiffCategory = 
  | 'XPATH_MAPPING_ERROR'   // XPath路径错误（如指向错误字段或内容注释）
  | 'FORMAT_TRUNCATION'     // 字符截断/格式化缺失（如大写金额或工号截断）
  | 'LOOP_PAGINATION_BUG'   // 表格分页/行循环索引丢失
  | 'ENUM_CONVERSION_ERROR' // 枚举字典转换错误（如缴费方式或长期证件号）
  | 'FALLBACK_EMPTY_FIELD'; // 默认值缺失或为空

export interface ContractFieldDiff {
  id: string;
  fieldKey: string;
  fieldLabel: string;
  page: number; // 1: 首页/基本合同, 2: 投保人/险种明细, 3: 现金价值表, 4: 回执联
  xmlXPath: string;
  xmlValue: string;
  oldPlatformValue: string;
  newPlatformValue: string;
  severity: DiffSeverity;
  category: DiffCategory;
  bbox: {
    x: number; // percentage from left 0-100
    y: number; // percentage from top 0-100
    w: number;
    h: number;
  };
  rootCause: string;
  fixRecommendation: string;
  impactAnalysis: string;
  vtsPatch: string;
  xslfoPatch: string;
  javaPatch: string;
}

export interface ContractPageData {
  pageNumber: number;
  title: string;
  subtitle: string;
  sections: Array<{
    title: string;
    items: Array<{
      key: string;
      label: string;
      oldVal: string;
      newVal: string;
      isDiff: boolean;
      diffId?: string;
    }>;
  }>;
}

export interface BatchTestCase {
  id: string;
  policyNo: string;
  productName: string;
  branchName: string;
  applicant: string;
  insured: string;
  premium: string;
  channel: string;
  status: 'FAIL' | 'PASS';
  blockerCount: number;
  majorCount: number;
  minorCount: number;
  topDiffs: string[];
}

export type PageRecognitionMode =
  | 'VECTOR_TEXT'
  | 'SEAL_PAGE'
  | 'HYBRID_PENDING'
  | 'HYBRID'
  | 'VISION_OCR'
  | 'LOCAL_OCR'
  | 'PENDING_OCR';

export type VisualElementType =
  | 'SEAL'
  | 'QR_CODE'
  | 'BARCODE'
  | 'SIGNATURE'
  | 'CHECKBOX'
  | 'WATERMARK'
  | 'LOGO';

export interface PageKeyValueElement {
  id: string;
  label: string;
  value: string;
  category:
    | 'policy'
    | 'applicant'
    | 'insured'
    | 'beneficiary'
    | 'plan'
    | 'agent'
    | 'bank'
    | 'meta';
  importance: 'critical' | 'standard';
  source: 'vector' | 'ocr';
}

export interface PageTableElement {
  id: string;
  title: string;
  headers: string[];
  rows: string[][];
  source: 'vector' | 'ocr';
}

export interface PageVisualElement {
  id: string;
  type: VisualElementType;
  label: string;
  detail: string;
  checked?: boolean;
  source: 'vector' | 'ocr';
}

export interface PageComparableElements {
  pageNumber: number;
  sectionName: string;
  pageCode?: string;
  recognitionMode: PageRecognitionMode;
  needsVisionOcr: boolean;
  hasVisualSecurityElements: boolean;
  hasEmbeddedImages: boolean;
  imageOpCount: number;
  vectorCharCount: number;
  headings: string[];
  keyValues: PageKeyValueElement[];
  tables: PageTableElement[];
  visualElements: PageVisualElement[];
  paragraphs: string[];
  fullText: string;
  ocrNote?: string;
  providerUsed?: string;
  modelUsed?: string;
  ocrEngineType?: 'domestic-llm' | 'local-tesseract' | 'model_scene';
}

export interface VisionAttemptTrace {
  providerId: string;
  providerName: string;
  model: string;
  status: 'SUCCESS' | 'FAILED' | 'SKIPPED';
  durationMs: number;
  error?: string;
}

export interface VisionPageRecognitionResult {
  pageNumber: number;
  sectionName: string;
  pageCode?: string;
  headings: string[];
  keyValues: Array<{
    label: string;
    value: string;
    category: PageKeyValueElement['category'];
    importance: PageKeyValueElement['importance'];
  }>;
  tables: Array<{
    title: string;
    headers: string[];
    rows: string[][];
  }>;
  visualElements: Array<{
    type: VisualElementType;
    label: string;
    detail: string;
    checked?: boolean;
  }>;
  paragraphs: string[];
  fullText: string;
  ocrNote?: string;
  providerUsed?: string;
  modelUsed?: string;
  ocrEngineType?: 'domestic-llm' | 'local-tesseract' | 'model_scene';
  fallbackTrace?: VisionAttemptTrace[];
}

export type PageElementDiffCategory =
  | 'KEY_VALUE_DIFF'
  | 'TABLE_CELL_DIFF'
  | 'CHECKBOX_STATE_DIFF'
  | 'VISUAL_ELEMENT_DIFF'
  | 'TEXT_CLAUSE_DIFF';

export interface PageElementDiffItem {
  id: string;
  pageNumber: number;
  sectionName: string;
  category: PageElementDiffCategory;
  elementLabel: string;
  oldValue: string;
  newValue: string;
  xmlValue?: string;
  severity: DiffSeverity;
  note: string;
}

export interface PageComparisonSummary {
  pageNumber: number;
  sectionName: string;
  oldMode: PageRecognitionMode;
  newMode: PageRecognitionMode;
  comparableCount: number;
  diffCount: number;
  blockerCount: number;
  diffs: PageElementDiffItem[];
  oldElements?: PageComparableElements;
  newElements?: PageComparableElements;
}

export interface PdfTextItem {
  str: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export type PlacedPdfImageKind = 'qr' | 'seal' | 'signature' | 'logo';

export interface PlacedPdfImage {
  x: number;
  y: number;
  w: number;
  h: number;
  kind: PlacedPdfImageKind;
  text?: string;
}

export interface PdfPageData {
  pageNumber: number;
  lines: string[];
  fullText: string;
  items: PdfTextItem[];
  pageWidth?: number;
  pageHeight?: number;
  hasEmbeddedImages?: boolean;
  imageOpCount?: number;
  placedImages?: PlacedPdfImage[];
  elements?: PageComparableElements;
}

export interface UploadedPdfDoc {
  fileName: string;
  fileSize: number;
  pageCount: number;
  pages: PdfPageData[];
  fullText: string;
  arrayBuffer: ArrayBuffer;
}

export type ThreeWayStatus =
  | 'MATCH'
  | 'OLD_MATCH_XML_ONLY'
  | 'NEW_MATCH_XML_ONLY'
  | 'NEW_PLATFORM_ERR'
  | 'OLD_PLATFORM_DIFF'
  | 'BOTH_DIFF'
  | 'XML_ONLY';

export interface ThreeWayFieldCheck {
  id: string;
  fieldKey: string;
  fieldLabel: string;
  xmlXPath: string;
  xmlValue: string;
  oldPdfValue: string;
  newPdfValue: string;
  status: ThreeWayStatus;
  severity: DiffSeverity;
  page: number;
  note: string;
  oldPage?: number | null;
  newPage?: number | null;
  oldBBox?: { x: number; y: number; w: number; h: number } | null;
  newBBox?: { x: number; y: number; w: number; h: number } | null;
  exempted?: boolean;
  exemptRuleId?: string;
  exemptRuleName?: string;
  exemptReason?: string;
  evidenceOldPath?: string;
  evidenceNewPath?: string;
}

export type IgnoreRuleType = 'field' | 'region';

export interface IgnoreRule {
  id: string;
  name: string;
  ruleType: IgnoreRuleType;
  templatePrefix: string;
  fieldKey: string;
  page: number | null;
  x1: number | null;
  y1: number | null;
  x2: number | null;
  y2: number | null;
  tolerance: number;
  enabled: boolean;
  reason: string;
  createdBy: string;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface QuickExemptDraft {
  name: string;
  ruleType: IgnoreRuleType;
  templatePrefix?: string;
  fieldKey?: string;
  page?: number | null;
  x1?: number | null;
  y1?: number | null;
  x2?: number | null;
  y2?: number | null;
  tolerance?: number;
  reason: string;
}

export interface CompareDiffSnapshotItem {
  id: string;
  diffType: string;
  risk: 'high' | 'medium' | 'low' | string;
  confidence?: number;
  needsReview?: boolean;
  oldPage?: number | null;
  newPage?: number | null;
  fieldKey?: string;
  fieldLabel?: string;
  oldText?: string;
  newText?: string;
  oldBBox?: { x: number; y: number; w: number; h: number } | null;
  newBBox?: { x: number; y: number; w: number; h: number } | null;
  evidence?: Record<string, unknown>;
  exempted?: boolean;
  exemptRuleId?: string;
  exemptRuleName?: string;
  exemptReason?: string;
  evidenceOldPath?: string;
  evidenceNewPath?: string;
}

export interface VerificationRoundSummary {
  id: string;
  roundNo: number;
  previousRecordId: string | null;
  verdict: VerificationVerdict;
  source: VerificationSource;
  verifyEngine: VerifyEngineSource;
  reviewer: string;
  createdAt: string | null;
  stats: VerificationRecord['stats'];
}

export interface RoundDefectItem {
  signature: string;
  kind: 'field' | 'compare_diff';
  fieldKey: string;
  label: string;
  oldValue: string;
  newValue: string;
  status: string;
  exemptRuleName?: string;
  exemptReason?: string;
}

export interface RoundComparisonResult {
  recordId: string;
  policyNo: string;
  roundNo: number;
  previousRecordId: string | null;
  previousRoundNo: number | null;
  historyRounds: VerificationRoundSummary[];
  fixed: RoundDefectItem[];
  persisting: RoundDefectItem[];
  new: RoundDefectItem[];
  exempted: RoundDefectItem[];
}

export interface PageLineDiff {
  pageNumber: number;
  lineIndex: number;
  oldLine: string;
  newLine: string;
  xmlMatched: boolean;
  diffType: 'CHANGED' | 'ONLY_OLD' | 'ONLY_NEW';
}

export interface DomesticVisionProviderInfo {
  id: string;
  name: string;
  vendor: string;
  model: string;
  tier: number;
  envKey: string;
  configured: boolean;
  role: string;
}

export type VerificationVerdict = 'PASS' | 'FAIL' | 'PENDING_RETEST';

export type VerificationMode =
  | 'THREE_WAY_REAL'
  | 'OLD_PDF_ONLY'
  | 'NEW_PDF_ONLY'
  | 'DEMO_BASELINE';

export type VerificationSource = 'MANUAL' | 'BATCH_S3';

export type VerifyEngineSource = 'ai_final' | 'rule_fallback' | 'local_ocr_preview';

export interface AuditLogEntry {
  id: string;
  operator: string;
  action: string;
  targetType: string;
  targetId: string;
  detail: Record<string, unknown>;
  createdAt: string;
}

export interface VerificationRecord {
  id: string;
  createdAt: string;
  updatedAt: string;
  documentType?: string;
  documentKey?: string;
  policyNo: string;
  prtNo: string;
  productName: string;
  applicantName: string;
  mode: VerificationMode;
  xmlFileName: string;
  oldPdfFileName: string;
  oldPdfPageCount: number;
  newPdfFileName: string;
  newPdfPageCount: number;
  verdict: VerificationVerdict;
  reviewer: string;
  notes: string;
  source?: VerificationSource;
  batchItemId?: string | null;
  verifyEngine?: VerifyEngineSource;
  deletedAt?: string | null;
  deletedBy?: string | null;
  roundNo?: number;
  previousRecordId?: string | null;
  compareTaskId?: string | null;
  compareDiffsSnapshot?: CompareDiffSnapshotItem[];
  stats: {
    totalChecks: number;
    matchedCount: number;
    diffCount: number;
    blockerCount: number;
    majorCount: number;
    minorCount: number;
    exemptedCount?: number;
    recognizedPages: number;
    totalPages: number;
  };
  visionModelsUsed: string[];
  checksSnapshot: Array<{
    fieldKey: string;
    fieldLabel: string;
    xmlValue: string;
    oldPdfValue: string;
    newPdfValue: string;
    status: ThreeWayStatus;
    note: string;
    oldPage?: number | null;
    newPage?: number | null;
    exempted?: boolean;
    exemptRuleId?: string;
    exemptRuleName?: string;
    exemptReason?: string;
    evidenceOldPath?: string;
    evidenceNewPath?: string;
  }>;
  topDiffsSummary: string[];
}

export type RecordSeverityTier = 'PASS' | 'BLOCKER' | 'MAJOR' | 'MINOR';

export interface LedgerDrillFilter {
  source?: 'ALL' | VerificationSource;
  severityTier?: 'ALL' | RecordSeverityTier;
  verdict?: 'ALL' | VerificationVerdict;
  verifyEngine?: 'ALL' | VerifyEngineSource;
  fieldLabel?: string | null;
  searchQuery?: string;
  showAllRounds?: boolean;
  recordId?: string | null;
  token: number;
}

export interface AnalyticsEngineBreakdown {
  aiFinalCount: number;
  aiFinalRate: number;
  ruleFallbackCount: number;
  ruleFallbackRate: number;
  localOcrCount: number;
  localOcrRate: number;
}

export interface AnalyticsRecentRecordItem {
  id: string;
  policyNo: string;
  productName: string;
  applicantName: string;
  verdict: VerificationVerdict;
  severityTier: RecordSeverityTier;
  verifyEngine: VerifyEngineSource;
  roundNo: number;
  createdAt: string | null;
  diffCount: number;
  blockerCount: number;
  majorCount: number;
  minorCount: number;
}

export interface AnalyticsTrackSummary {
  totalCount: number;
  passCount: number;
  passRate: number;
  blockerCount: number;
  majorCount: number;
  minorCount: number;
  pendingRetestCount: number;
  defectItems: {
    blocker: number;
    major: number;
    minor: number;
  };
  engineBreakdown?: AnalyticsEngineBreakdown;
  recentRecords?: AnalyticsRecentRecordItem[];
}

export interface AnalyticsDefectFieldStat {
  fieldKey: string;
  fieldLabel: string;
  totalCount: number;
  manualCount: number;
  batchCount: number;
  severity: 'blocker' | 'major' | 'minor';
}

export interface AnalyticsTrendPoint {
  date: string;
  manualTotal: number;
  manualPass: number;
  manualPassRate: number;
  batchTotal: number;
  batchPass: number;
  batchPassRate: number;
  newBlockerCount: number;
}

export interface AnalyticsBatchSummary {
  totalJobs: number;
  completedJobs: number;
  interruptedJobs: number;
  cancelledJobs?: number;
  failedJobs: number;
  runningJobs: number;
  pairedSuccessItems: number;
  skippedUnpairedItems: number;
  waitingPairItems: number;
  repairedItems: number;
  failedItems: number;
}

export interface AnalyticsOverviewPayload {
  filters: {
    days: number | null;
    dedupByContract: boolean;
    generatedAt: string | null;
  };
  overall: AnalyticsTrackSummary;
  by_source: {
    manual: AnalyticsTrackSummary;
    batch: AnalyticsTrackSummary;
  };
  top_defect_fields: AnalyticsDefectFieldStat[];
  trends: AnalyticsTrendPoint[];
  batch_summary: AnalyticsBatchSummary;
}


