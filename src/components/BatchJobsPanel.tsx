import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Loader2,
  Play,
  RefreshCw,
  X,
} from 'lucide-react';
import { apiJson } from '../utils/api';
import { BatchHealth, BatchJob, BatchJobStatus } from '../types/batch';

function jsonHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json' };
}

function statusBadge(status: BatchJobStatus | string) {
  if (status === 'SUCCESS') {
    return <span className="wb-badge wb-badge-success">{status}</span>;
  }
  if (status === 'FAILED') {
    return <span className="wb-badge wb-badge-danger">{status}</span>;
  }
  if (status === 'PARTIAL' || status === 'RUNNING' || status === 'PENDING') {
    return <span className="wb-badge wb-badge-warning">{status}</span>;
  }
  return <span className="wb-badge">{status}</span>;
}

export function BatchJobsPanel() {
  const [health, setHealth] = useState<BatchHealth | null>(null);
  const [jobs, setJobs] = useState<BatchJob[]>([]);
  const [selected, setSelected] = useState<BatchJob | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [healthRes, jobsRes] = await Promise.all([
        apiJson<{ data?: BatchHealth; error?: { message?: string } }>(
          '/api/v1/batch/health'
        ),
        apiJson<{
          data?: { jobs?: BatchJob[] };
          error?: { message?: string };
        }>('/api/v1/batch/jobs'),
      ]);
      if (!healthRes.response.ok) {
        throw new Error(healthRes.data?.error?.message || '读取批量健康状态失败');
      }
      if (!jobsRes.response.ok) {
        throw new Error(jobsRes.data?.error?.message || '读取批量任务失败');
      }
      setHealth(healthRes.data?.data ?? null);
      setJobs(jobsRes.data?.data?.jobs ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载批量任务失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const openDetail = async (jobId: string) => {
    setError(null);
    try {
      const { response, data } = await apiJson<{
        data?: { job?: BatchJob };
        error?: { message?: string };
      }>(`/api/v1/batch/jobs/${jobId}`);
      if (!response.ok || !data?.data?.job) {
        throw new Error(data?.error?.message || '读取任务详情失败');
      }
      setSelected(data.data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取任务详情失败');
    }
  };

  const runBatch = async () => {
    setRunning(true);
    setError(null);
    try {
      const { response, data } = await apiJson<{
        data?: { job?: BatchJob };
        error?: { message?: string };
      }>('/api/v1/batch/run', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify({}),
      });
      if (!response.ok || !data?.data?.job) {
        throw new Error(data?.error?.message || '触发批量任务失败');
      }
      setSelected(data.data.job);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : '触发批量任务失败');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <h2 className="wb-title">批量任务</h2>
          <p className="wb-meta">
            从 S3 incoming 扫描合同目录；可手动触发或查看定时任务结果。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="wb-btn-secondary"
            onClick={() => void load()}
            disabled={loading || running}
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
            刷新
          </button>
          <button
            type="button"
            className="wb-btn-primary"
            onClick={() => void runBatch()}
            disabled={running || health?.s3Configured === false}
            title={
              health?.s3Configured === false
                ? 'S3 未配置，无法触发'
                : '手动触发一批'
            }
          >
            {running ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Play className="w-3.5 h-3.5" />
            )}
            手动跑批
          </button>
        </div>
      </div>

      {health && (
        <div className="flex flex-wrap gap-2">
          <span className="wb-badge">
            S3 {health.s3Configured ? '已配置' : '未配置'}
          </span>
          <span className="wb-badge">
            调度 {health.scheduleEnabled ? '开' : '关'} · {health.cron || '—'}
          </span>
          {health.lastScheduledAt && (
            <span className="wb-badge">
              最近调度 {new Date(health.lastScheduledAt).toLocaleString('zh-CN')}
            </span>
          )}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-md bg-danger-soft border border-danger-line text-xs text-danger flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="space-y-1.5">
        {jobs.length === 0 && !loading ? (
          <div className="dir-sheet px-6 py-12 text-center space-y-2">
            <p className="wb-title">暂无批量任务</p>
            <p className="wb-meta">配置 S3 后可手动跑批，或等待定时调度。</p>
          </div>
        ) : (
          jobs.map((job) => (
            <button
              key={job.id}
              type="button"
              className="wb-row w-full flex items-center gap-3 text-left"
              onClick={() => void openDetail(job.id)}
            >
              <span className="dir-list-title wb-data truncate min-w-0 flex-1">
                {job.id}
              </span>
              {statusBadge(job.status)}
              <span className="wb-data shrink-0 text-ink-600">
                成功 {job.successItems} · 失败 {job.failedItems} / {job.totalItems}
              </span>
              <span className="wb-meta shrink-0 hidden sm:inline">
                {job.trigger === 'SCHEDULE' ? '定时' : '手动'} ·{' '}
                {new Date(job.createdAt).toLocaleString('zh-CN', {
                  month: '2-digit',
                  day: '2-digit',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </span>
            </button>
          ))
        )}
      </div>

      {selected && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="批量任务详情"
          onClick={() => setSelected(null)}
        >
          <div
            className="bg-surface-0 text-ink-800 rounded-xl shadow-lg w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-border-strong flex items-center justify-between gap-2">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="wb-data text-[15px] text-ink-900">
                    {selected.id}
                  </span>
                  {statusBadge(selected.status)}
                  <span className="wb-badge">
                    {selected.trigger === 'SCHEDULE' ? '定时' : '手动'}
                  </span>
                </div>
                <p className="wb-meta truncate">{selected.s3Prefix}</p>
              </div>
              <button
                type="button"
                className="wb-btn-secondary"
                onClick={() => setSelected(null)}
                aria-label="关闭"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="overflow-auto p-4 space-y-3">
              <p className="wb-meta">
                成功 {selected.successItems} · 失败 {selected.failedItems} · 合计{' '}
                {selected.totalItems}
              </p>
              {(selected.items || []).length === 0 ? (
                <p className="wb-meta">无明细</p>
              ) : (
                <div className="space-y-1.5">
                  {(selected.items || []).map((item) => (
                    <div
                      key={item.id}
                      className="wb-row flex flex-wrap items-center gap-2"
                    >
                      <span className="wb-data truncate min-w-0 flex-1">
                        {item.policyNo}
                      </span>
                      {statusBadge(item.status)}
                      {item.verificationRecordId && (
                        <span className="wb-meta">{item.verificationRecordId}</span>
                      )}
                      {item.errorMessage && (
                        <span className="wb-meta text-danger w-full">
                          {item.errorMessage}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
