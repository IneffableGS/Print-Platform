import React from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileJson,
  Loader2,
  Mail,
  RefreshCw,
} from 'lucide-react';
import { BatchEmailAttachmentSummary, BatchJob } from '../types/batch';
import {
  evaluateBatchEmailSendReadiness,
  formatAttachmentBytes,
  getAttachmentStatusMeta,
  shouldShowAttachmentSummary,
} from '../utils/batchEmailAttachment';

export interface BatchEmailAttachmentSummaryCardProps {
  attachSourceJson: boolean;
  expectedJobId: string | null;
  summary: BatchEmailAttachmentSummary | null;
  loading: boolean;
  error: string | null;
  jobs?: BatchJob[];
  onSelectJobId?: (jobId: string) => void;
  onRefresh?: () => void;
  onSendBatchEmail?: () => void;
  sending?: boolean;
  sendNote?: string | null;
  sendError?: string | null;
  disableSendReason?: string | null;
}

export const BatchEmailAttachmentSummaryCard: React.FC<
  BatchEmailAttachmentSummaryCardProps
> = ({
  attachSourceJson,
  expectedJobId,
  summary,
  loading,
  error,
  jobs,
  onSelectJobId,
  onRefresh,
  onSendBatchEmail,
  sending = false,
  sendNote = null,
  sendError = null,
  disableSendReason = null,
}) => {
  if (!shouldShowAttachmentSummary(attachSourceJson)) {
    return null;
  }

  const readiness = evaluateBatchEmailSendReadiness({
    attachSourceJson,
    expectedJobId,
    summary,
    loading,
  });

  const statusMeta = summary
    ? getAttachmentStatusMeta(summary.status)
    : loading
      ? { label: '校验中', badgeClass: 'wb-badge-brand', isError: false }
      : { label: '未生成', badgeClass: 'wb-badge-warning', isError: true };

  return (
    <div
      className="wb-glass-well p-4 sm:p-5 space-y-4 border border-border-subtle"
      aria-label="邮件发送前源 JSON 附件摘要"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <FileJson className="w-4 h-4 text-brand-700 shrink-0" strokeWidth={1.75} />
            <span className="text-[13.5px] font-semibold text-ink-900">
              邮件发送前 · 源 JSON 附件摘要
            </span>
            <span className={`wb-badge ${statusMeta.badgeClass}`}>
              {summary?.statusLabel || statusMeta.label}
            </span>
          </div>
          <p className="wb-meta text-ink-600">
            附带后端生成的完整源 JSON（UTF-8 · application/json），不使用前端裁剪或筛选后的展示数据。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {jobs && jobs.length > 0 && onSelectJobId && (
            <label className="flex items-center gap-2 text-[12.5px] text-ink-600">
              <span className="shrink-0">核验批次</span>
              <select
                aria-label="选择需要核验源 JSON 附件的批量任务"
                value={expectedJobId || ''}
                onChange={(e) => onSelectJobId(e.target.value)}
                className="wb-input py-1.5 text-[12.5px] wb-mono min-w-[180px]"
              >
                {jobs.map((job) => (
                  <option key={job.id} value={job.id}>
                    {job.id} · {job.name || '批量任务'} ({job.totalItems} 项)
                  </option>
                ))}
              </select>
            </label>
          )}
          {onRefresh && (
            <button
              type="button"
              className="wb-btn-secondary"
              disabled={loading || !expectedJobId}
              onClick={onRefresh}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>重新校验</span>
            </button>
          )}
          {onSendBatchEmail && (
            <button
              type="button"
              className="wb-btn-primary"
              disabled={sending || !readiness.canSend || Boolean(disableSendReason)}
              title={disableSendReason || readiness.reason}
              onClick={onSendBatchEmail}
            >
              {sending ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Mail className="w-3.5 h-3.5" />
              )}
              <span>{sending ? '推送中…' : '推送本批邮件'}</span>
            </button>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-[3px] bg-danger-soft border border-danger-line px-3 py-2 text-[13px] font-medium text-danger flex items-start gap-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {!expectedJobId ? (
        <div className="text-[13px] text-ink-600">
          当前暂无可核验的批量对比任务。执行批量任务后，系统将按任务 ID 生成完整源 JSON 并在发送邮件前自动校验完整性与任务关联。
        </div>
      ) : loading && !summary ? (
        <div className="inline-flex items-center gap-2 text-[13px] text-brand-700">
          <Loader2 className="w-4 h-4 animate-spin" />
          <span>正在核验任务 {expectedJobId} 的后端完整源 JSON 附件…</span>
        </div>
      ) : (
        <>
          <dl className="wb-hairline-grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5">
            <div className="wb-hairline-cell px-3.5 py-2.5">
              <dt className="wb-meta">JSON 文件名</dt>
              <dd className="wb-mono text-[13px] font-medium text-ink-900 mt-1 break-all">
                {summary?.filename || '—'}
              </dd>
            </div>
            <div className="wb-hairline-cell px-3.5 py-2.5">
              <dt className="wb-meta">文件大小</dt>
              <dd className="wb-num text-[13.5px] font-semibold text-ink-900 mt-1">
                {summary && summary.sizeBytes > 0
                  ? `${formatAttachmentBytes(summary.sizeBytes)} (${summary.sizeBytes.toLocaleString()} B)`
                  : '0 B'}
              </dd>
            </div>
            <div className="wb-hairline-cell px-3.5 py-2.5">
              <dt className="wb-meta">批量任务 ID</dt>
              <dd className="wb-mono text-[13px] font-medium text-ink-900 mt-1 break-all">
                {summary?.jobId || expectedJobId}
              </dd>
            </div>
            <div className="wb-hairline-cell px-3.5 py-2.5">
              <dt className="wb-meta">包含 PDF 比对任务数</dt>
              <dd className="wb-num text-[13.5px] font-semibold text-ink-900 mt-1">
                {summary ? `${summary.taskCount} 项` : '—'}
                {summary && (
                  <span className="wb-meta font-normal ml-1">
                    (已比对 {summary.comparedTaskCount})
                  </span>
                )}
              </dd>
            </div>
            <div className="wb-hairline-cell px-3.5 py-2.5">
              <dt className="wb-meta">JSON 生成状态</dt>
              <dd className="mt-1 flex flex-wrap items-center gap-1.5">
                <span className={`wb-badge ${statusMeta.badgeClass}`}>
                  {summary?.statusLabel || statusMeta.label}
                </span>
              </dd>
            </div>
          </dl>

          <div
            role={readiness.canSend ? 'status' : 'alert'}
            className={`rounded-[3px] px-3.5 py-2.5 text-[12.5px] flex items-start gap-2 border ${
              readiness.canSend
                ? 'bg-success-soft/70 border-success-line text-ink-800'
                : 'bg-danger-soft border-danger-line text-danger font-medium'
            }`}
          >
            {readiness.canSend ? (
              <CheckCircle2 className="w-4 h-4 text-success shrink-0 mt-0.5" />
            ) : (
              <AlertCircle className="w-4 h-4 text-danger shrink-0 mt-0.5" />
            )}
            <div className="space-y-0.5 min-w-0">
              <div>{readiness.reason}</div>
              {summary && summary.status === 'ready' && (
                <div className="wb-meta wb-mono text-[12px] text-ink-600">
                  MIME：{summary.contentType || `${summary.mimeType}; charset=${summary.encoding}`}
                  {summary.sha256 ? ` · SHA-256：${summary.sha256.slice(0, 12)}…` : ''}
                </div>
              )}
            </div>
          </div>
        </>
      )}

      {sendNote && (
        <div
          role="status"
          className="rounded-[3px] bg-success-soft/70 border border-success-line px-3 py-2 text-[12.5px] text-ink-800"
        >
          {sendNote}
        </div>
      )}
      {sendError && (
        <div
          role="alert"
          className="rounded-[3px] bg-danger-soft border border-danger-line px-3 py-2 text-[12.5px] font-medium text-danger"
        >
          {sendError}
        </div>
      )}
    </div>
  );
};
