import type { PdfCompareTask } from '../types/pdfCompare';
import type { VerificationRecord } from '../types/contract';
import { CORE_FIELD_OPTIONS } from '../utils/coreFields';
import { buildAiTraceView, type AiTraceViewModel } from '../utils/pdfCompareHelpers';
import { apiJson } from '../utils/api';
import type {
  BatchConnectionsCheck,
  BatchHealthData,
  BatchJob,
  BatchJobEvent,
  BatchJobFinding,
  BatchJobItem,
  BatchReportData,
  IgnoreRuleItem,
  RoadmapEntryItem,
  VerificationRecordItem,
  WorkbenchSettingsData,
} from '../types';

type ErrorBody = { error?: { code?: string; message?: string } };

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
  const { response, data } = await apiJson<T & ErrorBody>(path, init);
  if (!response.ok) {
    const message = data?.error?.message || `接口返回 HTTP ${response.status}`;
    throw new Error(message);
  }
  return data;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {};
}

function text(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function num(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

const ALLOWED_FOCUS = new Set(CORE_FIELD_OPTIONS.map((item) => item.fieldKey));
const LABEL_TO_KEY = new Map(CORE_FIELD_OPTIONS.map((item) => [item.fieldLabel, item.fieldKey]));

function focusKeysForSave(fields: string[]): string[] {
  const keys: string[] = [];
  for (const field of fields) {
    const key = ALLOWED_FOCUS.has(field) ? field : LABEL_TO_KEY.get(field);
    if (key && !keys.includes(key)) keys.push(key);
  }
  return keys;
}

function toRecordItem(raw: VerificationRecord): VerificationRecordItem {
  const stats = raw.stats || {
    totalChecks: 0,
    matchedCount: 0,
    diffCount: 0,
    blockerCount: 0,
    majorCount: 0,
    minorCount: 0,
    recognizedPages: 0,
    totalPages: 0,
  };
  const total = stats.totalChecks || 0;
  const matched = stats.matchedCount || 0;
  return {
    id: raw.id,
    createdAt: raw.createdAt,
    source: raw.source || 'MANUAL',
    verdict: raw.verdict,
    docKey: raw.documentKey || raw.policyNo || raw.id,
    oldFileName: raw.oldPdfFileName || '',
    newFileName: raw.newPdfFileName || '',
    operator: raw.reviewer || '',
    diffCount: stats.diffCount || 0,
    criticalCount: stats.blockerCount || 0,
    majorCount: stats.majorCount || 0,
    minorCount: stats.minorCount || 0,
    round: raw.roundNo || 1,
    coreConsistencyRate: total > 0 ? Math.round((matched / total) * 1000) / 10 : 0,
    compareTaskId: raw.compareTaskId || null,
    diffs: (raw.compareDiffsSnapshot || []).map((diff) => ({
      id: diff.id,
      title: diff.fieldLabel || diff.fieldKey || diff.diffType || '差异',
      oldText: diff.oldText || '',
      newText: diff.newText || '',
    })),
  };
}

function toJob(raw: Record<string, unknown>): BatchJob {
  return {
    id: text(raw.id),
    name: text(raw.name, text(raw.id)),
    status: text(raw.status),
    createdAt: text(raw.createdAt),
    actor: text(raw.actor),
    sourceType: text(raw.source),
    s3Prefix: text(raw.s3Prefix),
    progress: num(raw.progress),
    totalCount: num(raw.totalItems),
    successCount: num(raw.successItems),
    failedCount: num(raw.failedItems),
    skippedCount: num(raw.skippedItems),
    diffTotal: num(raw.diffCount),
    durationMs: num(raw.durationMs),
    waitingPairCount: num(raw.waitingPairCount),
    interruptedCount: num(raw.interruptedItems),
    queuedCount: num(raw.pendingItems),
    runningCount: num(raw.runningItems),
    findingTotal: num(raw.issueCount),
    startedAt: text(raw.startedAt) || null,
    finishedAt: text(raw.finishedAt) || null,
    rulesVersion: text(raw.rulesVersion),
    errorSummary: text(raw.errorSummary),
    errorCode: text(raw.errorCode) || undefined,
  };
}

function toItem(raw: Record<string, unknown>): BatchJobItem {
  const pairing = text(raw.pairingState);
  return {
    id: text(raw.id),
    jobId: text(raw.jobId),
    policyNo: text(raw.policyNo),
    status: text(raw.status),
    oldSourceKey: text(raw.oldPdfKey) || text(raw.oldPdfName),
    errorMessage: text(raw.errorMessage),
    durationMs: num(raw.durationMs),
    diffCount: num(raw.diffCount),
    verdict: text(raw.outcome),
    qingcloudReused: Boolean(raw.qingcloudReused),
    repairedFromWaiting: pairing === 'REPAIRED',
    compareTaskId: text(raw.compareTaskId) || null,
  };
}

function toSettings(raw: Record<string, unknown>): WorkbenchSettingsData {
  const alerts = asRecord(raw.alerts);
  const llm = asRecord(raw.llmAssist);
  const focus = Array.isArray(raw.focusFields) ? raw.focusFields.filter((item): item is string => typeof item === 'string') : [];
  return {
    focusFields: focus,
    batchSchedule: {
      enabled: Boolean(raw.scheduleEnabled),
      dailyTime: text(raw.scheduleTime, '08:00'),
    },
    alerts: {
      enabled: Boolean(alerts.enabled),
      smtpHost: text(alerts.smtpHost),
      smtpUser: text(alerts.smtpUsername),
      smtpPassword: '',
      recipients: Array.isArray(alerts.recipients)
        ? alerts.recipients.filter((item): item is string => typeof item === 'string')
        : [],
      waitingPairThreshold: num(alerts.pairingWaitingThreshold) || 10,
    },
    llmAssist: {
      enabled: Boolean(llm.enabled),
      timeoutSeconds: num(llm.timeoutSeconds) || 30,
      maxBatchSize: num(llm.maxBatchSize) || 1,
      allowFallbackExtract: Boolean(llm.allowFallbackExtract),
    },
  };
}

function toSettingsPayload(settings: WorkbenchSettingsData): Record<string, unknown> {
  const focusFields = focusKeysForSave(settings.focusFields);
  if (focusFields.length === 0) {
    throw new Error('关注字段与当前核心字段键不一致，未写入设置');
  }
  const alerts: Record<string, unknown> = {
    enabled: settings.alerts.enabled,
    smtpHost: settings.alerts.smtpHost,
    smtpUsername: settings.alerts.smtpUser,
    recipients: settings.alerts.recipients,
    pairingWaitingThreshold: settings.alerts.waitingPairThreshold,
  };
  if (settings.alerts.smtpPassword.trim()) {
    alerts.smtpPassword = settings.alerts.smtpPassword;
  }
  return {
    focusFields,
    scheduleEnabled: settings.batchSchedule.enabled,
    scheduleTime: settings.batchSchedule.dailyTime,
    alerts,
    llmAssist: settings.llmAssist,
  };
}

async function traceFromTask(task: PdfCompareTask | null | undefined): Promise<AiTraceViewModel | null> {
  if (!task) return null;
  return buildAiTraceView(task);
}

export const api = {
  async listRecords(showTrash: boolean): Promise<{ records: VerificationRecordItem[]; trashCount: number }> {
    const deleted = showTrash ? 'only' : 'exclude';
    const data = await readJson<{ data?: { records?: VerificationRecord[]; trashedCount?: number } }>(
      `/api/v1/verification-records?deleted=${deleted}&limit=200`
    );
    return {
      records: (data.data?.records || []).map(toRecordItem),
      trashCount: data.data?.trashedCount || 0,
    };
  },

  async restoreRecord(recordId: string): Promise<void> {
    await readJson(`/api/v1/verification-records/${encodeURIComponent(recordId)}/restore`, { method: 'POST' });
  },

  async deleteRecord(recordId: string): Promise<void> {
    await readJson(`/api/v1/verification-records/${encodeURIComponent(recordId)}`, { method: 'DELETE' });
  },

  async getRecordAiTrace(recordId: string): Promise<AiTraceViewModel | null> {
    const record = await readJson<{ data?: { record?: VerificationRecord } }>(
      `/api/v1/verification-records/${encodeURIComponent(recordId)}`
    );
    const taskId = record.data?.record?.compareTaskId;
    if (!taskId) return null;
    const task = await readJson<{ data?: { task?: PdfCompareTask } }>(
      `/api/v1/pdf-compare/tasks/${encodeURIComponent(taskId)}`
    );
    return traceFromTask(task.data?.task);
  },

  async listBatchJobs(limit: number): Promise<{ jobs: BatchJob[]; schedule: WorkbenchSettingsData['batchSchedule'] | null; health: BatchHealthData | null }> {
    const data = await readJson<{ data?: { jobs?: Record<string, unknown>[] } }>(
      `/api/v1/batch/jobs?limit=${limit}`
    );
    return { jobs: (data.data?.jobs || []).map(toJob), schedule: null, health: null };
  },

  async getBatchHealth(): Promise<BatchHealthData> {
    const data = await readJson<{ data?: BatchHealthData }>('/api/v1/batch/health');
    return data.data || {};
  },

  async getBatchJobItems(jobId: string): Promise<{ items: BatchJobItem[] }> {
    const data = await readJson<{ data?: { items?: Record<string, unknown>[] } }>(
      `/api/v1/batch/jobs/${encodeURIComponent(jobId)}/items`
    );
    return { items: (data.data?.items || []).map(toItem) };
  },

  async getBatchJobFindings(jobId: string): Promise<{ findings: BatchJobFinding[] }> {
    const data = await readJson<{ data?: { findings?: Record<string, unknown>[] } }>(
      `/api/v1/batch/jobs/${encodeURIComponent(jobId)}/findings`
    );
    return {
      findings: (data.data?.findings || []).map((raw) => ({
        id: text(raw.id),
        policyNo: text(raw.policyNo),
        title: text(raw.fieldLabel, text(raw.fieldKey, '差异')),
        severity: text(raw.severity),
        oldValue: text(raw.oldValue),
        newValue: text(raw.newValue),
      })),
    };
  },

  async getBatchJobEvents(jobId: string): Promise<{ events: BatchJobEvent[] }> {
    const data = await readJson<{ data?: { events?: Record<string, unknown>[] } }>(
      `/api/v1/batch/jobs/${encodeURIComponent(jobId)}/events`
    );
    return {
      events: (data.data?.events || []).map((raw) => ({
        id: text(raw.id),
        level: text(raw.level).toUpperCase(),
        eventType: text(raw.stage),
        createdAt: text(raw.at),
        message: text(raw.message),
      })),
    };
  },

  async getBatchItemAiTrace(jobId: string, itemId: string): Promise<AiTraceViewModel | null> {
    void jobId;
    const data = await readJson<{ data?: { compareTask?: PdfCompareTask | null } }>(
      `/api/v1/batch/items/${encodeURIComponent(itemId)}`
    );
    return traceFromTask(data.data?.compareTask);
  },

  async checkBatchConnections(prefix?: string): Promise<BatchConnectionsCheck> {
    const data = await readJson<{ data?: Record<string, unknown> }>('/api/v1/batch/connections/check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(prefix ? { prefix } : {}),
    });
    const body = data.data || {};
    const s3 = asRecord(body.s3);
    const s3Error = text(s3.error);
    return {
      ready: Boolean(body.ready),
      checkedAt: new Date().toISOString(),
      s3: {
        ok: Boolean(s3.ok),
        latencyMs: num(s3.latencyMs),
        error: s3Error,
        errorCode: s3.ok ? undefined : s3Error.includes('未配置') || s3Error.includes('缺失') ? 'S3_NOT_CONFIGURED' : undefined,
      },
      pubEmail: {
        ok: Boolean(body.pubEmailConfigured),
        errorCode: body.pubEmailConfigured ? undefined : 'NOT_CONFIGURED',
      },
    };
  },

  async triggerBatchJob(input: { prefix?: string; async?: boolean }): Promise<{ job: BatchJob }> {
    const data = await readJson<{ data?: { job?: Record<string, unknown> } }>('/api/v1/batch/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prefix: input.prefix, async: input.async === true }),
    });
    return { job: toJob(data.data?.job || {}) };
  },

  async resumeBatchJob(jobId: string, input: { async?: boolean }): Promise<{ job: BatchJob }> {
    const data = await readJson<{ data?: { job?: Record<string, unknown> } }>(
      `/api/v1/batch/jobs/${encodeURIComponent(jobId)}/resume`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ async: input.async === true }),
      }
    );
    return { job: toJob(data.data?.job || {}) };
  },

  async cancelBatchJob(jobId: string): Promise<void> {
    await readJson(`/api/v1/batch/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' });
  },

  async getBatchJobReport(jobId: string): Promise<{ report: BatchReportData }> {
    const data = await readJson<{ data?: { report?: Record<string, unknown> } }>(
      `/api/v1/batch/jobs/${encodeURIComponent(jobId)}/report`
    );
    const report = data.data?.report || {};
    const job = asRecord(report.job);
    const summary = asRecord(report.summary);
    return {
      report: {
        jobId: text(job.id, jobId),
        coreOnlyPolicy: text(report.reportScope, '核心字段'),
        summary: {
          coreConsistencyRate: num(summary.consistencyRate),
          consistentCount: num(summary.consistentPolicies),
          inconsistentCount: num(summary.inconsistentPolicies),
          needsReviewCount: 0,
          failedCount: num(summary.failedPolicies),
          waitingPairCount: num(summary.skippedPolicies),
        },
      },
    };
  },

  async getSettings(): Promise<{ settings: WorkbenchSettingsData }> {
    const data = await readJson<{ data?: { settings?: Record<string, unknown> } }>('/api/v1/workbench-settings');
    return { settings: toSettings(data.data?.settings || {}) };
  },

  async saveSettings(settings: WorkbenchSettingsData): Promise<{ settings: WorkbenchSettingsData }> {
    const data = await readJson<{ data?: { settings?: Record<string, unknown> } }>('/api/v1/workbench-settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(toSettingsPayload(settings)),
    });
    return { settings: toSettings(data.data?.settings || {}) };
  },

  async listIgnoreRules(): Promise<{ rules: IgnoreRuleItem[] }> {
    const data = await readJson<{ data?: { items?: Record<string, unknown>[] } }>('/api/v1/ignore-rules');
    return {
      rules: (data.data?.items || []).map((raw) => ({
        id: text(raw.id),
        scope: text(raw.ruleType) === 'region' ? 'region' : 'field',
        fieldName: text(raw.fieldKey) || text(raw.name),
        page: typeof raw.page === 'number' ? raw.page : null,
        reason: text(raw.reason),
        enabled: Boolean(raw.enabled),
      })),
    };
  },

  async createIgnoreRule(input: { scope: 'field' | 'region'; fieldName: string; reason: string }): Promise<{ rule: IgnoreRuleItem }> {
    const payload =
      input.scope === 'region'
        ? {
            ruleType: 'region',
            reason: input.reason,
            page: Number(input.fieldName.replace(/\D/g, '')) || 1,
            x1: 0,
            y1: 0,
            x2: 1,
            y2: 1,
          }
        : { ruleType: 'field', fieldKey: input.fieldName, reason: input.reason };
    const data = await readJson<{ data?: { item?: Record<string, unknown> } }>('/api/v1/ignore-rules', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const raw = data.data?.item || {};
    return {
      rule: {
        id: text(raw.id),
        scope: input.scope,
        fieldName: text(raw.fieldKey, input.fieldName),
        page: typeof raw.page === 'number' ? raw.page : null,
        reason: text(raw.reason, input.reason),
        enabled: raw.enabled !== false,
      },
    };
  },

  async toggleIgnoreRule(ruleId: string, enabled: boolean): Promise<{ rule: IgnoreRuleItem }> {
    const data = await readJson<{ data?: { item?: Record<string, unknown> } }>(
      `/api/v1/ignore-rules/${encodeURIComponent(ruleId)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      }
    );
    const raw = data.data?.item || {};
    return {
      rule: {
        id: text(raw.id, ruleId),
        scope: text(raw.ruleType) === 'region' ? 'region' : 'field',
        fieldName: text(raw.fieldKey) || text(raw.name),
        page: typeof raw.page === 'number' ? raw.page : null,
        reason: text(raw.reason),
        enabled: Boolean(raw.enabled),
      },
    };
  },

  async deleteIgnoreRule(ruleId: string): Promise<void> {
    await readJson(`/api/v1/ignore-rules/${encodeURIComponent(ruleId)}`, { method: 'DELETE' });
  },

  async listRoadmap(): Promise<{ entries: RoadmapEntryItem[] }> {
    const data = await readJson<{ data?: { items?: Record<string, unknown>[] } }>('/api/v1/roadmap-entries');
    return {
      entries: (data.data?.items || []).map((raw) => ({
        id: text(raw.id),
        date: text(raw.entryDate),
        category: text(raw.category, 'feature'),
        version: text(raw.status),
        title: text(raw.title),
        summary: text(raw.summary),
      })),
    };
  },
};
