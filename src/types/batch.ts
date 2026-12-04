import { PdfCompareTask } from './pdfCompare';
import { VerificationRecord } from './contract';

export type BatchJobStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'COMPLETED_WITH_ERRORS'
  | 'FAILED'
  | 'CANCELLING'
  | 'CANCELLED'
  | 'INTERRUPTED'
  | 'SUCCESS'
  | 'PARTIAL';

export type BatchItemStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'SUCCESS'
  | 'FAILED'
  | 'SKIPPED'
  | 'INTERRUPTED';

export interface BatchJobItem {
  id: string;
  jobId: string;
  policyNo: string;
  status: BatchItemStatus;
  s3Uri: string;
  xmlKey: string;
  oldPdfKey: string;
  newPdfKey: string;
  mode: string;
  verificationRecordId: string | null;
  compareTaskId?: string | null;
  errorMessage: string;
  createdAt: string;
  updatedAt: string;
  finishedAt: string | null;
  startedAt?: string | null;
  durationMs?: number;
  contractName?: string;
  contractVersion?: string;
  oldPdfName?: string;
  newPdfName?: string;
  oldSha256?: string;
  newSha256?: string;
  oldPageCount?: number;
  newPageCount?: number;
  diffCount?: number;
  issueCount?: number;
  blockerCount?: number;
  majorCount?: number;
  minorCount?: number;
  severity?: string;
  skipReason?: string;
  outcome?: string;
  oldSourceKind?: 'LOCAL' | 'S3' | string;
  newSourceKind?: 'S3' | 'ORACLE_URL' | string;
  newPdfUrl?: string;
  newPdfLocalPath?: string;
  oracleMatchCount?: number;
  downloadAttempts?: number;
  downloadHttpStatus?: number | null;
  pairingState?: 'PAIRED' | 'WAITING_PAIR' | 'REPAIRED' | string;
  repairedByJobId?: string | null;
}

export interface BatchFinding {
  id: string;
  jobId: string;
  itemId: string;
  policyNo?: string;
  contractName?: string;
  verificationRecordId: string | null;
  compareDiffId?: string;
  fieldKey: string;
  fieldLabel: string;
  section: string;
  oldValue: string;
  newValue: string;
  xmlValue: string;
  diffType: string;
  severity: string;
  oldPage?: number | null;
  newPage?: number | null;
  positionJson?: Record<string, unknown>;
  isRuleException?: boolean;
  needsReview: boolean;
  basis: string;
  status: string;
}

export interface BatchEvent {
  id: string;
  jobId: string;
  itemId: string | null;
  at: string;
  level: string;
  stage: string;
  message: string;
  detail: string;
}

export interface BatchJob {
  id: string;
  createdAt: string;
  updatedAt: string;
  startedAt: string | null;
  finishedAt: string | null;
  trigger: 'SCHEDULE' | 'MANUAL' | string;
  status: BatchJobStatus;
  s3Prefix: string;
  totalItems: number;
  successItems: number;
  failedItems: number;
  errorSummary: string;
  name?: string;
  jobType?: string;
  actor?: string;
  source?: string;
  pendingItems?: number;
  runningItems?: number;
  skippedItems?: number;
  interruptedItems?: number;
  diffCount?: number;
  issueCount?: number;
  progress?: number;
  durationMs?: number;
  rulesVersion?: string;
  execVersion?: string;
  configJson?: Record<string, unknown>;
  items?: BatchJobItem[];
}

export interface BatchItemDetail {
  item: BatchJobItem;
  job: BatchJob | null;
  findings: BatchFinding[];
  events: BatchEvent[];
  verificationRecord: VerificationRecord | null;
  compareTask: PdfCompareTask | null;
}

export interface BatchHealth {
  pipelineMode?: 'QINGCLOUD_ORACLE' | 'LEGACY_S3_LOCAL' | string;
  s3Configured: boolean;
  s3MissingFields?: string[];
  s3OldPdfRoot?: string;
  s3VerifyPrefix?: string;
  oracleConfigured?: boolean;
  oracleDriverAvailable?: boolean;
  oracleMissingFields?: string[];
  oracleTarget?: string;
  downloadedNewPdfDir?: string;
  batchReady?: boolean;
  oldContractDirReady?: boolean;
  databaseDialect?: string;
  workerMode?: 'process_pool' | 'thread_pool' | string;
  concurrency?: number;
  itemTimeoutSeconds?: number;
  maxTasksPerChild?: number;
  scheduleEnabled: boolean;
  scheduleTime?: string;
  nextScheduledAt?: string | null;
  cron: string;
  scanPrefix?: string;
  oldSourceMode?: 'LOCAL_DIR' | 'S3_PREFIX' | string;
  oldScanPrefix?: string;
  oldContractDir?: string;
  lastScheduledAt: string | null;
  lastJobId: string | null;
}
