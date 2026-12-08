import type {
  AiTraceBundle,
  AuditLogItem,
  BatchConnectionsCheck,
  BatchHealthData,
  BatchJob,
  BatchJobEvent,
  BatchJobFinding,
  BatchJobItem,
  BatchReportData,
  IgnoreRuleItem,
  QingcloudDownloadItem,
  RoadmapEntryItem,
  UserSession,
  VerificationRecordItem,
  WorkbenchSettingsData,
} from '../types';

const SESSION_KEY = 'ruizhi_workbench_session_v1';
const OPERATOR_KEY = 'ruizhi_workbench_operator_v1';

export function loadStoredSession(): UserSession | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as UserSession;
    return parsed?.token ? parsed : null;
  } catch {
    return null;
  }
}

export function saveStoredSession(session: UserSession | null) {
  if (!session) {
    localStorage.removeItem(SESSION_KEY);
    return;
  }
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  localStorage.setItem(OPERATOR_KEY, session.displayName || session.username);
}

export function getOperatorName(): string {
  return localStorage.getItem(OPERATOR_KEY) || loadStoredSession()?.displayName || '复核员';
}

export function setOperatorName(name: string) {
  localStorage.setItem(OPERATOR_KEY, name);
}

let onUnauthorizedHandler: (() => void) | null = null;

export function registerUnauthorizedHandler(fn: () => void) {
  onUnauthorizedHandler = fn;
}

async function apiFetch<T>(url: string, init: RequestInit = {}): Promise<T> {
  const session = loadStoredSession();
  const headers = new Headers(init.headers);
  if (session?.token) {
    headers.set('Authorization', `Bearer ${session.token}`);
  }
  const op = getOperatorName();
  if (op) {
    headers.set('X-Operator-Name', encodeURIComponent(op));
  }
  if (!(init.body instanceof FormData) && init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(url, { ...init, headers });
  if (res.status === 401) {
    saveStoredSession(null);
    onUnauthorizedHandler?.();
    throw new Error('登录会话已失效，请重新登录');
  }
  if (res.status === 204) {
    return undefined as T;
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(json?.error?.message || `请求失败 (${res.status})`);
  }
  return json.data as T;
}

export const api = {
  login: (username: string, password: string) =>
    apiFetch<UserSession>('/api/v1/sessions', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),

  currentSession: () => apiFetch<{ username: string; displayName: string; role: string }>('/api/v1/sessions/current'),

  logout: () => apiFetch<void>('/api/v1/sessions/current', { method: 'DELETE' }),

  submitCompareTask: (oldPdf: File, newPdf: File, documentType: string, llmEnabled: boolean) => {
    const fd = new FormData();
    fd.append('old_pdf', oldPdf);
    fd.append('new_pdf', newPdf);
    fd.append('documentType', documentType);
    fd.append('llmEnabled', String(llmEnabled));
    return apiFetch<{ task: Record<string, unknown> }>('/api/v1/pdf-compare/tasks', {
      method: 'POST',
      body: fd,
    });
  },

  getCompareTask: (taskId: string) =>
    apiFetch<{ task: Record<string, unknown> }>(`/api/v1/pdf-compare/tasks/${encodeURIComponent(taskId)}`),

  getCompareTaskAiTrace: (taskId: string) =>
    apiFetch<AiTraceBundle>(`/api/v1/pdf-compare/tasks/${encodeURIComponent(taskId)}/ai-trace`),

  listRecords: (includeDeleted = false) =>
    apiFetch<{ records: VerificationRecordItem[]; total: number; trashCount: number }>(
      `/api/v1/verification-records?includeDeleted=${includeDeleted}`
    ),

  getRecordAiTrace: (recordId: string) =>
    apiFetch<AiTraceBundle>(`/api/v1/verification-records/${encodeURIComponent(recordId)}/ai-trace`),

  createRecord: (payload: Partial<VerificationRecordItem>) =>
    apiFetch<{ record: VerificationRecordItem }>('/api/v1/verification-records', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteRecord: (id: string) =>
    apiFetch<{ record: VerificationRecordItem }>(`/api/v1/verification-records/${id}`, {
      method: 'DELETE',
    }),

  restoreRecord: (id: string) =>
    apiFetch<{ record: VerificationRecordItem }>(`/api/v1/verification-records/${id}/restore`, {
      method: 'POST',
    }),

  analyticsOverview: (mode: 'latest' | 'all' = 'latest') =>
    apiFetch<{
      totalDocs: number;
      passCount: number;
      passRate: number;
      criticalCount: number;
      majorCount: number;
      minorCount: number;
      manualTrack: { total: number; passed: number; passRate: number };
      batchTrack: { total: number; passed: number; passRate: number };
    }>(`/api/v1/analytics/overview?mode=${mode}`),

  getBatchHealth: () => apiFetch<BatchHealthData>('/api/v1/batch/health'),

  checkBatchConnections: (prefix?: string) =>
    apiFetch<BatchConnectionsCheck>('/api/v1/batch/connections/check', {
      method: 'POST',
      body: JSON.stringify(prefix ? { prefix } : {}),
    }),

  listBatchJobs: (limit = 50) =>
    apiFetch<{
      jobs: BatchJob[];
      s3Configured: boolean;
      batchReady?: boolean;
      health?: BatchHealthData;
      schedule: WorkbenchSettingsData['batchSchedule'];
    }>(`/api/v1/batch/jobs?limit=${limit}`),

  getBatchJob: (jobId: string) => apiFetch<{ job: BatchJob }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}`),

  getBatchJobItems: (jobId: string) =>
    apiFetch<{ items: BatchJobItem[] }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/items`),

  getBatchItemAiTrace: (jobId: string, itemId: string) =>
    apiFetch<AiTraceBundle>(
      `/api/v1/batch/jobs/${encodeURIComponent(jobId)}/items/${encodeURIComponent(itemId)}/ai-trace`
    ),

  getBatchJobFindings: (jobId: string) =>
    apiFetch<{ findings: BatchJobFinding[] }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/findings`),

  getBatchJobEvents: (jobId: string) =>
    apiFetch<{ events: BatchJobEvent[] }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/events`),

  getBatchJobReport: (jobId: string) =>
    apiFetch<{ report: BatchReportData }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/report`),

  triggerBatchJob: (payload?: { prefix?: string; async?: boolean; idempotencyKey?: string }) =>
    apiFetch<{ job: BatchJob; deduplicated?: boolean }>('/api/v1/batch/jobs', {
      method: 'POST',
      headers: payload?.idempotencyKey ? { 'Idempotency-Key': payload.idempotencyKey } : undefined,
      body: JSON.stringify({
        prefix: payload?.prefix,
        async: payload?.async ?? true,
      }),
    }),

  cancelBatchJob: (jobId: string) =>
    apiFetch<{ job: BatchJob }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    }),

  resumeBatchJob: (jobId: string, payload?: { async?: boolean }) =>
    apiFetch<{ job: BatchJob }>(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/resume`, {
      method: 'POST',
      body: JSON.stringify({ async: payload?.async ?? true }),
    }),

  listBatchDownloads: (params?: { policyNo?: string; status?: string; scanDate?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.policyNo) qs.set('policyNo', params.policyNo);
    if (params?.status) qs.set('status', params.status);
    if (params?.scanDate) qs.set('scanDate', params.scanDate);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset) qs.set('offset', String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiFetch<{ downloads: QingcloudDownloadItem[]; total: number; limit: number; offset: number }>(
      `/api/v1/batch/downloads${suffix}`
    );
  },

  getSettings: () => apiFetch<{ settings: WorkbenchSettingsData }>('/api/v1/workbench-settings'),

  saveSettings: (settings: WorkbenchSettingsData) =>
    apiFetch<{ settings: WorkbenchSettingsData }>('/api/v1/workbench-settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    }),

  listIgnoreRules: () => apiFetch<{ rules: IgnoreRuleItem[] }>('/api/v1/ignore-rules'),

  createIgnoreRule: (payload: Partial<IgnoreRuleItem>) =>
    apiFetch<{ rule: IgnoreRuleItem }>('/api/v1/ignore-rules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  toggleIgnoreRule: (id: string, enabled: boolean) =>
    apiFetch<{ rule: IgnoreRuleItem }>(`/api/v1/ignore-rules/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ enabled }),
    }),

  deleteIgnoreRule: (id: string) =>
    apiFetch<void>(`/api/v1/ignore-rules/${id}`, { method: 'DELETE' }),

  listAuditLogs: (action = 'ALL') =>
    apiFetch<{ logs: AuditLogItem[] }>(`/api/v1/audit-logs?action=${encodeURIComponent(action)}`),

  listRoadmap: () => apiFetch<{ entries: RoadmapEntryItem[] }>('/api/v1/roadmap-entries'),

  createRoadmap: (payload: Partial<RoadmapEntryItem>) =>
    apiFetch<{ entry: RoadmapEntryItem }>('/api/v1/roadmap-entries', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteRoadmap: (id: string) =>
    apiFetch<void>(`/api/v1/roadmap-entries/${id}`, { method: 'DELETE' }),
};
