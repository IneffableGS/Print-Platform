export type BatchJobStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'SUCCESS'
  | 'PARTIAL'
  | 'FAILED';

export type BatchItemStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'SUCCESS'
  | 'FAILED'
  | 'SKIPPED';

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
  errorMessage: string;
  createdAt: string;
  updatedAt: string;
  finishedAt: string | null;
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
  items?: BatchJobItem[];
}

export interface BatchHealth {
  s3Configured: boolean;
  scheduleEnabled: boolean;
  cron: string;
  lastScheduledAt: string | null;
  lastJobId: string | null;
}
