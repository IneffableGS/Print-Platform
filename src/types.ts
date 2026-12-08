export type DocumentType = 'auto' | 'generic_doc' | 'policy_contract' | 'product_manual';

export type ConsistencyVerdict =
  | 'IDLE'
  | 'SINGLE_SIDE'
  | 'READY'
  | 'RUNNING'
  | 'PASS'
  | 'FAIL'
  | 'REVIEW_REQUIRED'
  | 'INCOMPLETE';

export type NoiseTier = 'critical' | 'substantive' | 'review' | 'informational' | 'noise';

export interface PdfBBox {
  x: number; // normalized 0..1
  y: number; // normalized 0..1
  w: number; // normalized 0..1
  h: number; // normalized 0..1
}

export interface DiffItem {
  id: string;
  pageOld: number | null;
  pageNew: number | null;
  category: 'text' | 'number' | 'table' | 'layout' | 'metadata' | 'page_geometry' | 'object' | 'visual';
  severity: 'critical' | 'major' | 'minor' | 'info';
  noiseTier: NoiseTier;
  title: string;
  oldText: string;
  newText: string;
  oldBBox: PdfBBox | null;
  newBBox: PdfBBox | null;
  exempted?: boolean;
  exemptReason?: string;
}

export interface CoreCheckItem {
  id: string;
  fieldName: string;
  group: string;
  oldValue: string;
  newValue: string;
  status: 'MATCH' | 'DIFF' | 'EXEMPTED' | 'MISSING';
  page: number | null;
  focused: boolean;
}

export interface LoadedPdfFile {
  file: File;
  name: string;
  size: number;
  pageCount: number;
  arrayBuffer: ArrayBuffer;
}

export interface AiCallTraceItem {
  callId: string;
  purpose: string;
  task: string;
  sceneDomain: string;
  sceneVersion: string;
  model: string;
  title: string;
  calledAt: string;
  elapsedMs: number;
  ok: boolean;
  error: string;
  promptChars: number;
  requestPreview: string;
  responseChars: number;
  rawResponse: string;
}

export interface LlmAssistCluster {
  clusterId: string;
  theme: string;
  diffIds: string[];
  explanation: string;
}

export interface LlmAssistSuggestion {
  status: string;
  claim: string;
  quote: string;
  side: 'old' | 'new' | string;
  suggestedRisk: 'low' | 'medium' | 'high' | string;
  quoteVerified: boolean;
  authoritative: boolean;
}

export interface LlmAssistConflict {
  diffId: string;
  llmClaim: string;
  deterministicRisk?: string;
  resolution: string;
}

export interface LlmAssistExtractedCandidate {
  fieldKey: string;
  side: string;
  quote: string;
  quoteVerified: boolean;
  status: string;
}

export interface LlmAssistResult {
  enabled: boolean;
  status: string;
  model: string;
  modelVersion?: string;
  calledAt?: string;
  elapsedMs?: number;
  inputScope?: {
    diffCountSent?: number;
    diffCountTotal?: number;
    policyId?: string;
    scopedDiffIds?: string[];
  };
  promptHash?: string;
  clusters?: LlmAssistCluster[];
  summary?: string;
  diffNotes?: Record<string, string>;
  suggestions?: LlmAssistSuggestion[];
  extractedCheckCandidates?: LlmAssistExtractedCandidate[];
  conflicts?: LlmAssistConflict[];
  fallbackReason?: string;
  rawRequest?: string;
  rawResponse?: string;
  parsedPayload?: Record<string, unknown> | null;
  aiCalls?: AiCallTraceItem[];
}

export interface FinalVerifyFieldFinding {
  fieldKey?: string;
  fieldLabel?: string;
  status?: string;
  exempted?: boolean;
  note?: string;
  reason?: string;
}

export interface FinalVerifyResult {
  verdict: string;
  summary: string;
  focusFields?: string[];
  engine: string;
  verifyEngine: string;
  aiUsed: boolean;
  exemptedCount?: number;
  aiError?: string;
  model?: string;
  calledAt?: string;
  elapsedMs?: number;
  rawRequest?: string;
  rawResponse?: string;
  parsedPayload?: Record<string, unknown> | null;
  aiTrace?: AiCallTraceItem | null;
  legacySnapshot?: boolean;
  fieldFindings?: FinalVerifyFieldFinding[];
}

export interface AiTraceBundle {
  taskId?: string;
  recordId?: string;
  itemId?: string;
  jobId?: string;
  policyNo?: string;
  documentKey?: string;
  documentType?: string;
  compareTaskId?: string | null;
  verificationRecordId?: string | null;
  verdict?: string;
  verifyEngine?: string;
  llmAssist: LlmAssistResult | null;
  finalVerify: FinalVerifyResult | null;
  aiTrace: AiCallTraceItem[];
}

export interface CompareResult {
  taskId: string;
  documentType: DocumentType;
  verdict: 'PASS' | 'FAIL' | 'REVIEW_REQUIRED' | 'INCOMPLETE';
  durationMs: number;
  engineLabel: string;
  diffs: DiffItem[];
  coreChecks: CoreCheckItem[];
  oldPageCount: number;
  newPageCount: number;
  statement: string;
  completedAt: string;
  coverage: {
    text: string;
    tables: string;
    visual: string;
    objects: string;
  };
  llmAssist?: LlmAssistResult | null;
  finalVerify?: FinalVerifyResult | null;
  aiTrace?: AiCallTraceItem[];
}

export interface UserSession {
  token: string;
  username: string;
  displayName: string;
  role: string;
}

export interface VerificationRecordItem {
  id: string;
  docKey: string;
  documentType: string;
  source: 'MANUAL' | 'BATCH_S3';
  verdict: 'PASS' | 'FAIL' | 'REVIEW_REQUIRED' | 'INCOMPLETE';
  riskLevel: 'NONE' | 'LOW' | 'MEDIUM' | 'HIGH';
  engineLabel: string;
  oldFileName: string;
  newFileName: string;
  oldPageCount: number;
  newPageCount: number;
  diffCount: number;
  criticalCount: number;
  majorCount: number;
  minorCount: number;
  exemptedCount: number;
  coreConsistencyRate: number;
  operator: string;
  note: string;
  deleted: boolean;
  deletedAt: string | null;
  createdAt: string;
  diffs: DiffItem[];
  coreChecks: CoreCheckItem[];
  round: number;
  compareTaskId?: string | null;
}

export interface AuditLogItem {
  id: string;
  action: string;
  operator: string;
  target: string;
  detail: string;
  createdAt: string;
}

export interface IgnoreRuleItem {
  id: string;
  scope: 'field' | 'region';
  fieldName?: string;
  page?: number;
  bbox?: [number, number, number, number];
  reason: string;
  enabled: boolean;
  createdAt: string;
}

export interface WorkbenchSettingsData {
  focusFields: string[];
  batchSchedule: {
    enabled: boolean;
    dailyTime: string;
    s3Prefix: string;
    oldSourceMode: string;
    s3Configured: boolean;
  };
  alerts: {
    enabled: boolean;
    smtpHost: string;
    smtpPort: number;
    smtpUser: string;
    smtpPassword: string;
    useTls: boolean;
    recipients: string[];
    waitingPairThreshold: number;
    lastResult: null | { status: string; message: string; sentAt: string };
  };
  llmAssist: {
    enabled: boolean;
    timeoutSeconds: number;
    maxBatchSize: number;
    allowFallbackExtract: boolean;
  };
}

export interface RoadmapEntryItem {
  id: string;
  date: string;
  category: 'architecture' | 'ui' | 'engine' | 'fix';
  status: 'done' | 'in_progress' | 'planned';
  title: string;
  summary: string;
  version: string;
}

export type BatchPipelineMode = 'qingcloud_mysql' | 'qingcloud_oracle' | 'legacy_s3_local';

export type BatchJobStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'COMPLETED'
  | 'PARTIAL_FAILED'
  | 'FAILED'
  | 'CANCELLED'
  | 'INTERRUPTED';

export type BatchItemStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'DONE'
  | 'WAITING_PAIR'
  | 'SKIPPED'
  | 'FAILED'
  | 'INTERRUPTED';

export interface BatchHealthData {
  pipelineMode: BatchPipelineMode;
  s3Configured: boolean;
  s3MissingFields?: string[];
  s3Endpoint?: string;
  s3Bucket?: string;
  s3QingcloudScanRoot?: string;
  downloadedQingcloudPdfDir?: string;
  s3ConnectTimeoutSeconds?: number;
  s3ReadTimeoutSeconds?: number;
  s3MaxAttempts?: number;
  s3BypassProxy?: boolean;
  pubEmailConfigured?: boolean;
  pubEmailDriverAvailable?: boolean;
  pubEmailMissingFields?: string[];
  pubEmailTarget?: string;
  oracleConfigured?: boolean;
  batchReady: boolean;
  scheduleEnabled: boolean;
  scheduleTime?: string;
  scheduleIntervalMinutes?: number;
  scheduleSummary?: string;
  nextScheduledAt?: string | null;
  runningJobs: number;
  waitingPairCount: number;
  maxConcurrency?: number;
  useSubprocess?: boolean;
}

export interface BatchConnectionProbe {
  ok: boolean;
  root?: string;
  endpoint?: string;
  bucket?: string;
  target?: string;
  latencyMs?: number;
  errorCode?: string | null;
  error?: string | null;
  connectTimeoutSeconds?: number;
  maxAttempts?: number;
}

export interface BatchConnectionsCheck {
  pipelineMode: BatchPipelineMode;
  ready: boolean;
  checkedAt: string;
  s3: BatchConnectionProbe;
  pubEmail?: BatchConnectionProbe | null;
  oracle?: BatchConnectionProbe | null;
}

export interface BatchJobItem {
  id: string;
  jobId: string;
  policyNo: string;
  docType?: string;
  status: BatchItemStatus;
  verdict?: string | null;
  riskLevel?: string | null;
  diffCount: number;
  findingCount: number;
  coreConsistencyRate?: number | null;
  oldSourceKey?: string | null;
  newSourceKey?: string | null;
  newSourceKind?: string | null;
  qingcloudObjectIdentity?: string | null;
  qingcloudLocalPath?: string | null;
  qingcloudReused?: boolean;
  repairedFromWaiting?: boolean;
  errorCode?: string | null;
  errorMessage?: string | null;
  verificationRecordId?: string | null;
  compareTaskId?: string | null;
  startedAt?: string | null;
  finishedAt?: string | null;
  durationMs?: number | null;
}

export interface BatchJob {
  id: string;
  name: string;
  taskType: string;
  triggerType: 'MANUAL' | 'SCHEDULED' | 'RESUME';
  sourceType: string;
  pipelineMode: BatchPipelineMode;
  actor: string;
  status: BatchJobStatus;
  s3Prefix: string;
  execVersion: string;
  rulesVersion: string;
  totalCount: number;
  successCount: number;
  failedCount: number;
  skippedCount: number;
  interruptedCount: number;
  queuedCount: number;
  runningCount: number;
  waitingPairCount: number;
  repairedCount?: number;
  diffTotal: number;
  findingTotal: number;
  progress: number;
  errorCode?: string | null;
  errorSummary?: string | null;
  createdAt: string;
  startedAt?: string | null;
  finishedAt?: string | null;
  durationMs?: number | null;
  heartbeatAt?: string | null;
  resumedCount?: number;
}

export interface BatchJobEvent {
  id: string;
  jobId: string;
  level: 'INFO' | 'WARN' | 'ERROR';
  eventType: string;
  message: string;
  policyNo?: string | null;
  createdAt: string;
}

export interface BatchJobFinding {
  id: string;
  jobId: string;
  itemId?: string | null;
  policyNo: string;
  category: string;
  severity: 'critical' | 'major' | 'minor' | 'info';
  title: string;
  oldValue?: string;
  newValue?: string;
  needsReview: boolean;
  createdAt: string;
}

export interface BatchReportData {
  jobId: string;
  generatedAt: string;
  rulesVersion: string;
  coreOnlyPolicy: string;
  summary: {
    totalPolicies: number;
    consistentCount: number;
    inconsistentCount: number;
    needsReviewCount: number;
    failedCount: number;
    waitingPairCount: number;
    coreConsistencyRate: number;
  };
  policies: Array<{
    policyNo: string;
    status: BatchItemStatus;
    coreConsistent: boolean | null;
    verdict: string | null;
    diffCount: number;
    errorCode?: string | null;
    errorMessage?: string | null;
  }>;
}

export interface QingcloudDownloadItem {
  id: string;
  policyNo: string;
  objectIdentity: string;
  s3Key: string;
  localPath: string;
  scanDate: string;
  status: string;
  sizeBytes: number;
  sha256: string;
  reusedCount: number;
  updatedAt: string;
}

