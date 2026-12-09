/** View models used by the unmounted SecondaryPages draft. Values come from the FastAPI responses. */

export interface RecordDiffItem {
  id: string;
  title: string;
  oldText: string;
  newText: string;
}

export interface VerificationRecordItem {
  id: string;
  createdAt: string;
  source: string;
  verdict: string;
  docKey: string;
  oldFileName: string;
  newFileName: string;
  operator: string;
  diffCount: number;
  criticalCount: number;
  majorCount: number;
  minorCount: number;
  round: number;
  coreConsistencyRate: number;
  diffs: RecordDiffItem[];
  compareTaskId: string | null;
}

export interface BatchJobItem {
  id: string;
  jobId: string;
  policyNo: string;
  status: string;
  oldSourceKey: string;
  errorMessage: string;
  durationMs: number;
  diffCount: number;
  verdict: string;
  qingcloudReused: boolean;
  repairedFromWaiting: boolean;
  compareTaskId: string | null;
}

export interface BatchJob {
  id: string;
  name: string;
  status: string;
  createdAt: string;
  actor: string;
  sourceType: string;
  s3Prefix: string;
  progress: number;
  totalCount: number;
  successCount: number;
  failedCount: number;
  skippedCount: number;
  diffTotal: number;
  durationMs: number;
  waitingPairCount: number;
  interruptedCount: number;
  queuedCount: number;
  runningCount: number;
  findingTotal: number;
  startedAt: string | null;
  finishedAt: string | null;
  rulesVersion: string;
  errorCode?: string;
  errorSummary: string;
}

export interface BatchJobFinding {
  id: string;
  policyNo: string;
  title: string;
  severity: string;
  oldValue: string;
  newValue: string;
}

export interface BatchJobEvent {
  id: string;
  level: string;
  eventType: string;
  createdAt: string;
  message: string;
}

export interface BatchScheduleView {
  enabled: boolean;
  dailyTime: string;
}

export interface BatchHealthData {
  batchReady?: boolean;
  pipelineMode?: string;
  s3Configured?: boolean;
  s3ConnectTimeoutSeconds?: number;
  s3ReadTimeoutSeconds?: number;
  s3MaxAttempts?: number;
  s3BypassProxy?: boolean;
  s3QingcloudScanRoot?: string;
  waitingPairCount?: number;
}

export interface BatchConnectionProbe {
  ok: boolean;
  latencyMs?: number;
  errorCode?: string;
  error?: string;
}

export interface BatchConnectionsCheck {
  ready: boolean;
  checkedAt: string;
  s3: BatchConnectionProbe;
  pubEmail?: BatchConnectionProbe;
}

export interface BatchReportSummaryView {
  coreConsistencyRate: number;
  consistentCount: number;
  inconsistentCount: number;
  needsReviewCount: number;
  failedCount: number;
  waitingPairCount: number;
}

export interface BatchReportData {
  jobId: string;
  coreOnlyPolicy: string;
  summary: BatchReportSummaryView;
}

export interface IgnoreRuleItem {
  id: string;
  scope: 'field' | 'region';
  fieldName: string;
  page?: number | null;
  reason: string;
  enabled: boolean;
}

export interface LlmAssistView {
  enabled: boolean;
  timeoutSeconds: number;
  maxBatchSize: number;
  allowFallbackExtract: boolean;
}

export interface WorkbenchSettingsData {
  focusFields: string[];
  batchSchedule: BatchScheduleView;
  alerts: {
    enabled: boolean;
    smtpHost: string;
    smtpUser: string;
    smtpPassword: string;
    recipients: string[];
    waitingPairThreshold: number;
  };
  llmAssist: LlmAssistView;
}

export interface RoadmapEntryItem {
  id: string;
  date: string;
  category: 'architecture' | 'feature' | 'ui' | 'engine' | 'infra' | 'fix' | string;
  version: string;
  title: string;
  summary: string;
}
