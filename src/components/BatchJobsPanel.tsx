import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowDownUp,
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  Play,
  RefreshCw,
  Square,
  X,
} from 'lucide-react';
import { apiJson } from '../utils/api';
import { LiveStatusChip } from './DirectoryPrimitives';
import {
  StudioDistributionBars,
  StudioDualTrendChart,
  StudioSparkline,
} from './StudioAnalytics';
import {
  BatchEvent,
  BatchFinding,
  BatchHealth,
  BatchItemDetail,
  BatchJob,
  BatchJobItem,
  BatchJobStatus,
} from '../types/batch';

function jsonHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json' };
}

const STATUS_LABEL: Record<string, string> = {
  PENDING: '等待',
  RUNNING: '执行中',
  COMPLETED: '已完成',
  COMPLETED_WITH_ERRORS: '已完成(有异常)',
  FAILED: '失败',
  CANCELLING: '取消中',
  CANCELLED: '已取消',
  INTERRUPTED: '已中断',
  SUCCESS: '成功',
  PARTIAL: '部分成功',
  SKIPPED: '跳过',
};

const SEVERITY_LABEL: Record<string, string> = {
  blocker: '致命',
  major: '严重',
  minor: '轻微',
  none: '无问题',
};

const DIFF_TYPE_LABEL: Record<string, string> = {
  modified: '修改',
  added: '新增',
  deleted: '删除',
  missing: '缺失',
  format: '格式变化',
  structure: '结构变化',
};

const OUTCOME_LABEL: Record<string, string> = {
  PASS: '一致/通过',
  FAIL: '存在异常',
  PENDING_RETEST: '待复核',
};

const SKIP_REASON_LABEL: Record<string, string> = {
  MISSING_NEW: '缺少新合同',
  MISSING_OLD: '缺少旧合同',
  UNREADABLE_NAME: '文件名不可识别',
  CANCELLED: '任务取消',
};

const STAGE_LABEL: Record<string, string> = {
  create: '创建',
  scan: '扫描',
  item: '合同执行',
  finish: '汇总完成',
  recover: '中断恢复',
};

const JOB_FILTERS = [
  '',
  'PENDING',
  'RUNNING',
  'COMPLETED',
  'COMPLETED_WITH_ERRORS',
  'FAILED',
  'INTERRUPTED',
  'CANCELLED',
] as const;

const ITEM_FILTERS = ['', 'SUCCESS', 'FAILED', 'SKIPPED', 'INTERRUPTED', 'RUNNING', 'PENDING'] as const;

function statusBadge(status: BatchJobStatus | string) {
  const label = STATUS_LABEL[status] || status;
  if (status === 'COMPLETED' || status === 'SUCCESS') {
    return <span className="wb-badge wb-badge-success">{label}</span>;
  }
  if (status === 'FAILED' || status === 'INTERRUPTED') {
    return <span className="wb-badge wb-badge-danger">{label}</span>;
  }
  if (
    status === 'COMPLETED_WITH_ERRORS' ||
    status === 'PARTIAL' ||
    status === 'RUNNING' ||
    status === 'PENDING' ||
    status === 'CANCELLING' ||
    status === 'SKIPPED'
  ) {
    return <span className="wb-badge wb-badge-warning">{label}</span>;
  }
  if (status === 'CANCELLED') {
    return <span className="wb-badge">{label}</span>;
  }
  return <span className="wb-badge">{label}</span>;
}

function severityBadge(severity?: string) {
  const sev = severity || 'none';
  const label = SEVERITY_LABEL[sev] || sev;
  if (sev === 'blocker') return <span className="wb-badge wb-badge-danger">{label}</span>;
  if (sev === 'major') return <span className="wb-badge wb-badge-warning">{label}</span>;
  if (sev === 'minor') return <span className="wb-badge wb-badge-brand">{label}</span>;
  return <span className="wb-badge wb-badge-success">{label}</span>;
}

function outcomeBadge(outcome?: string) {
  if (!outcome) return null;
  const label = OUTCOME_LABEL[outcome] || outcome;
  if (outcome === 'PASS') return <span className="wb-badge wb-badge-success">{label}</span>;
  if (outcome === 'FAIL') return <span className="wb-badge wb-badge-danger">{label}</span>;
  return <span className="wb-badge wb-badge-warning">{label}</span>;
}

function formatDuration(ms?: number): string {
  if (!ms) return '—';
  if (ms < 1000) return `${ms} 毫秒`;
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return `${seconds} 秒`;
  return `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
}

function formatTime(iso?: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('zh-CN');
}

function isOpen(status: string | undefined): boolean {
  return status === 'PENDING' || status === 'RUNNING' || status === 'CANCELLING';
}

export function BatchJobsPanel({
  onOpenRecord,
}: {
  onOpenRecord?: (recordId: string) => void;
}) {
  const [health, setHealth] = useState<BatchHealth | null>(null);
  const [jobs, setJobs] = useState<BatchJob[]>([]);
  const [total, setTotal] = useState(0);

  // Job list filters, sorting, pagination
  const [statusFilter, setStatusFilter] = useState('');
  const [sourceFilter, setSourceFilter] = useState('');
  const [triggerFilter, setTriggerFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [sortBy, setSortBy] = useState<'createdAt' | 'durationMs' | 'totalItems' | 'diffCount' | 'issueCount'>('createdAt');
  const [sortOrder, setSortOrder] = useState<'desc' | 'asc'>('desc');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const pageSize = 20;

  // Selected job & 4 detail areas
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<BatchJob | null>(null);
  const [items, setItems] = useState<BatchJobItem[]>([]);
  const [itemsTotal, setItemsTotal] = useState(0);
  const [itemStatusFilter, setItemStatusFilter] = useState('');
  const [itemSeverityFilter, setItemSeverityFilter] = useState('');
  const [itemIssuesOnly, setItemIssuesOnly] = useState(false);
  const [itemSortBy, setItemSortBy] = useState<'policyNo' | 'diffCount' | 'issueCount' | 'durationMs' | 'status'>('policyNo');
  const [itemSortOrder, setItemSortOrder] = useState<'asc' | 'desc'>('asc');
  const [itemQuery, setItemQuery] = useState('');
  const [itemPage, setItemPage] = useState(0);
  const itemPageSize = 50;

  const [findings, setFindings] = useState<BatchFinding[]>([]);
  const [findingPolicyFilter, setFindingPolicyFilter] = useState('');
  const [findingTypeFilter, setFindingTypeFilter] = useState('');
  const [findingSeverityFilter, setFindingSeverityFilter] = useState('');
  const [findingReviewOnly, setFindingReviewOnly] = useState(false);

  const [events, setEvents] = useState<BatchEvent[]>([]);
  const [eventLevelFilter, setEventLevelFilter] = useState('');
  const [eventStageFilter, setEventStageFilter] = useState('');
  const [expandedEventIds, setExpandedEventIds] = useState<Record<string, boolean>>({});

  // Single contract detail panel
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [itemDetail, setItemDetail] = useState<BatchItemDetail | null>(null);
  const [itemDetailLoading, setItemDetailLoading] = useState(false);
  const [highlightedFindingId, setHighlightedFindingId] = useState<string | null>(null);
  const itemDetailRef = useRef<HTMLDivElement | null>(null);

  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [resumingId, setResumingId] = useState<string | null>(null);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Schedule settings state
  const [scheduleEnabled, setScheduleEnabled] = useState(false);
  const [scheduleTime, setScheduleTime] = useState('08:00');
  const [scanPrefix, setScanPrefix] = useState('');
  const [scheduleSaving, setScheduleSaving] = useState(false);
  const [scheduleNote, setScheduleNote] = useState('');

  const load = useCallback(async () => {
    setError(null);
    try {
      const params = new URLSearchParams();
      if (statusFilter) params.set('status', statusFilter);
      if (sourceFilter) params.set('source', sourceFilter);
      if (triggerFilter) params.set('trigger', triggerFilter);
      if (dateFrom) params.set('dateFrom', dateFrom);
      if (dateTo) params.set('dateTo', dateTo);
      if (query.trim()) params.set('q', query.trim());
      params.set('sortBy', sortBy);
      params.set('sortOrder', sortOrder);
      params.set('limit', String(pageSize));
      params.set('offset', String(page * pageSize));

      const [healthRes, jobsRes] = await Promise.all([
        apiJson<{ data?: BatchHealth; error?: { message?: string } }>('/api/v1/batch/health'),
        apiJson<{
          data?: { jobs?: BatchJob[]; total?: number };
          error?: { message?: string };
        }>(`/api/v1/batch/jobs?${params.toString()}`),
      ]);
      if (!healthRes.response.ok) {
        throw new Error(healthRes.data?.error?.message || '读取批量健康状态失败');
      }
      if (!jobsRes.response.ok) {
        throw new Error(jobsRes.data?.error?.message || '读取批量任务失败');
      }
      const healthData = healthRes.data?.data ?? null;
      setHealth(healthData);
      if (healthData) {
        setScheduleEnabled(Boolean(healthData.scheduleEnabled));
        setScheduleTime(healthData.scheduleTime || '08:00');
        setScanPrefix(healthData.scanPrefix || '');
      }
      setJobs(jobsRes.data?.data?.jobs ?? []);
      setTotal(jobsRes.data?.data?.total ?? 0);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载批量任务失败');
    }
  }, [dateFrom, dateTo, page, query, sortBy, sortOrder, sourceFilter, statusFilter, triggerFilter]);

  const loadDetail = useCallback(
    async (jobId: string) => {
      const itemParams = new URLSearchParams();
      if (itemStatusFilter) itemParams.set('status', itemStatusFilter);
      if (itemSeverityFilter) itemParams.set('severity', itemSeverityFilter);
      if (itemQuery.trim()) itemParams.set('q', itemQuery.trim());
      itemParams.set('sortBy', itemSortBy);
      itemParams.set('sortOrder', itemSortOrder);
      itemParams.set('limit', String(itemPageSize));
      itemParams.set('offset', String(itemPage * itemPageSize));

      const findingParams = new URLSearchParams();
      if (findingPolicyFilter.trim()) findingParams.set('policyNo', findingPolicyFilter.trim());
      if (findingTypeFilter) findingParams.set('diffType', findingTypeFilter);
      if (findingSeverityFilter) findingParams.set('severity', findingSeverityFilter);
      if (findingReviewOnly) findingParams.set('needsReview', 'true');

      const eventParams = new URLSearchParams();
      if (eventLevelFilter) eventParams.set('level', eventLevelFilter);
      if (eventStageFilter) eventParams.set('stage', eventStageFilter);

      const [jobRes, itemRes, findingRes, eventRes] = await Promise.all([
        apiJson<{ data?: { job?: BatchJob } }>(`/api/v1/batch/jobs/${jobId}`),
        apiJson<{ data?: { items?: BatchJobItem[]; total?: number } }>(
          `/api/v1/batch/jobs/${jobId}/items?${itemParams.toString()}`
        ),
        apiJson<{ data?: { findings?: BatchFinding[] } }>(
          `/api/v1/batch/jobs/${jobId}/findings?${findingParams.toString()}`
        ),
        apiJson<{ data?: { events?: BatchEvent[] } }>(
          `/api/v1/batch/jobs/${jobId}/events?${eventParams.toString()}`
        ),
      ]);
      setDetail(jobRes.data?.data?.job ?? null);
      setItems(itemRes.data?.data?.items ?? []);
      setItemsTotal(itemRes.data?.data?.total ?? 0);
      setFindings(findingRes.data?.data?.findings ?? []);
      setEvents(eventRes.data?.data?.events ?? []);
    },
    [
      eventLevelFilter,
      eventStageFilter,
      findingPolicyFilter,
      findingReviewOnly,
      findingSeverityFilter,
      findingTypeFilter,
      itemPage,
      itemQuery,
      itemSeverityFilter,
      itemSortBy,
      itemSortOrder,
      itemStatusFilter,
    ]
  );

  const openItemDetail = useCallback(async (itemId: string, focusFindingId: string | null = null) => {
    setSelectedItemId(itemId);
    setHighlightedFindingId(focusFindingId);
    setItemDetailLoading(true);
    try {
      const { response, data } = await apiJson<{
        data?: BatchItemDetail;
        error?: { message?: string };
      }>(`/api/v1/batch/items/${itemId}`);
      if (!response.ok || !data?.data?.item) {
        throw new Error(data?.error?.message || '读取合同对比详情失败');
      }
      setItemDetail(data.data);
      window.setTimeout(() => {
        itemDetailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 60);
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取合同对比详情失败');
    } finally {
      setItemDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    void load().finally(() => setLoading(false));
  }, [load]);

  useEffect(() => {
    if (!selectedId) return;
    void loadDetail(selectedId);
  }, [loadDetail, selectedId]);

  const live = jobs.some((job) => isOpen(job.status)) || isOpen(detail?.status);
  useEffect(() => {
    if (!live) return;
    const timer = window.setInterval(() => {
      void load();
      if (selectedId) void loadDetail(selectedId);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [live, load, loadDetail, selectedId]);

  const runBatch = async () => {
    setRunning(true);
    setError(null);
    const idempotencyKey = `ui-manual-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    try {
      const { response, data } = await apiJson<{
        data?: { job?: BatchJob };
        error?: { message?: string };
      }>('/api/v1/batch/jobs', {
        method: 'POST',
        headers: { ...jsonHeaders(), 'Idempotency-Key': idempotencyKey },
        body: JSON.stringify({}),
      });
      if (!response.ok || !data?.data?.job) {
        throw new Error(data?.error?.message || '触发批量任务失败');
      }
      setSelectedId(data.data.job.id);
      setSelectedItemId(null);
      setItemDetail(null);
      await load();
      await loadDetail(data.data.job.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : '触发批量任务失败');
    } finally {
      setRunning(false);
    }
  };

  const cancelBatch = async (jobId: string) => {
    setCancellingId(jobId);
    setError(null);
    try {
      const { response, data } = await apiJson<{
        data?: { job?: BatchJob };
        error?: { message?: string };
      }>(`/api/v1/batch/jobs/${jobId}/cancellations`, {
        method: 'POST',
      });
      if (!response.ok || !data?.data?.job) {
        throw new Error(data?.error?.message || '取消批量任务失败');
      }
      await load();
      if (selectedId === jobId) await loadDetail(jobId);
    } catch (err) {
      setError(err instanceof Error ? err.message : '取消批量任务失败');
    } finally {
      setCancellingId(null);
    }
  };

  const resumeBatch = async (jobId: string) => {
    setResumingId(jobId);
    setError(null);
    try {
      const { response, data } = await apiJson<{
        data?: { job?: BatchJob };
        error?: { message?: string };
      }>(`/api/v1/batch/jobs/${jobId}/runs`, {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify({}),
      });
      if (!response.ok || !data?.data?.job) {
        throw new Error(data?.error?.message || '断点续跑失败');
      }
      setSelectedId(jobId);
      await load();
      await loadDetail(jobId);
    } catch (err) {
      setError(err instanceof Error ? err.message : '断点续跑失败');
    } finally {
      setResumingId(null);
    }
  };

  const downloadContractReport = (detailObj: BatchItemDetail) => {
    const blob = new Blob([JSON.stringify(detailObj, null, 2)], {
      type: 'application/json;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `contract-compare-${detailObj.item.policyNo}-${detailObj.item.id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const saveSchedule = async () => {
    setScheduleSaving(true);
    setScheduleNote('');
    setError(null);
    try {
      const { response, data } = await apiJson<{
        data?: {
          settings?: {
            scheduleEnabled: boolean;
            scheduleTime: string;
            scheduleCron: string;
            scanPrefix: string;
          };
        };
        error?: { message?: string };
      }>('/api/v1/workbench-settings', {
        method: 'PUT',
        headers: jsonHeaders(),
        body: JSON.stringify({
          scheduleEnabled,
          scheduleTime,
          scanPrefix,
        }),
      });
      if (!response.ok || !data?.data?.settings) {
        throw new Error(data?.error?.message || '保存定时调度失败');
      }
      setScheduleNote('定时调度设置已保存并立即生效');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存定时调度失败');
    } finally {
      setScheduleSaving(false);
    }
  };

  const batchReady = health ? (health.batchReady ?? health.s3Configured) : true;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const itemTotalPages = Math.max(1, Math.ceil(itemsTotal / itemPageSize));

  const failedOrInterruptedItems = useMemo(
    () => items.filter((item) => item.status === 'FAILED' || item.status === 'INTERRUPTED'),
    [items]
  );

  const batchSummary = useMemo(() => {
    const completed = jobs.filter((j) => j.status === 'COMPLETED').length;
    const withErrors = jobs.filter((j) => j.status === 'COMPLETED_WITH_ERRORS').length;
    const failedOrInterrupted = jobs.filter(
      (j) => j.status === 'FAILED' || j.status === 'INTERRUPTED'
    ).length;
    const activeJobs = jobs.filter(
      (j) => j.status === 'RUNNING' || j.status === 'PENDING' || j.status === 'CANCELLING'
    ).length;
    const contracts = jobs.reduce((acc, j) => acc + (j.totalItems ?? 0), 0);
    const totalDiffs = jobs.reduce((acc, j) => acc + (j.diffCount ?? 0), 0);
    const failedItemsCount = jobs.reduce((acc, j) => acc + (j.failedItems ?? 0), 0);
    const ordered = [...jobs]
      .sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime())
      .slice(-16);

    return {
      completed,
      withErrors,
      failedOrInterrupted,
      activeJobs,
      contracts,
      totalDiffs,
      failedItemsCount,
      contractSeries: ordered.map((j) => j.totalItems ?? 0),
      successSeries: ordered.map((j) => j.successItems ?? 0),
      diffSeries: ordered.map((j) => j.diffCount ?? 0),
      labels: ordered.map((j) => j.name || j.id.slice(0, 8)),
    };
  }, [jobs]);

  const jobsDenominator = Math.max(1, jobs.length);
  const completedJobPct =
    jobs.length > 0 ? Math.round((batchSummary.completed / jobsDenominator) * 100) : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <h2 className="wb-title">批量任务管理</h2>
          <p className="wb-body text-ink-600">
            每次启动均先创建持久化任务记录并逐份落库执行明细，无论成功、失败、部分成功、取消或中断均可完整追溯。
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            className="wb-btn-secondary"
            onClick={() => {
              void load();
              if (selectedId) void loadDetail(selectedId);
            }}
            disabled={loading || running}
          >
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            刷新
          </button>
          <button
            type="button"
            className="wb-btn-primary"
            onClick={() => void runBatch()}
            disabled={running || !batchReady}
            title={!batchReady ? '青云对象存储未配置，点击不会产生任务' : '手动触发一批'}
          >
            {running ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            手动跑批
          </button>
        </div>
      </div>

      {/* Studio Batch KPI Tiles with Sparklines */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-3.5">
        <div className="wb-glass-kpi wb-glass-kpi-brand flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="wb-meta">任务总数</span>
            <span className="wb-badge wb-badge-brand wb-num">分页 {jobs.length}</span>
          </div>
          <div className="wb-kpi-value">{total}</div>
          <StudioSparkline values={batchSummary.contractSeries} tone="brand" />
        </div>
        <div className="wb-glass-kpi wb-glass-kpi-success flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="wb-meta">本页已完成</span>
            <span className="wb-badge wb-badge-success wb-num">{completedJobPct}%</span>
          </div>
          <div className="wb-kpi-value text-success">{batchSummary.completed}</div>
          <StudioSparkline values={batchSummary.successSeries} tone="success" />
        </div>
        <div className="wb-glass-kpi flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="wb-meta">本页涉及合同</span>
            <span className="wb-badge wb-num">总 {batchSummary.contracts}</span>
          </div>
          <div className="wb-kpi-value">{batchSummary.contracts}</div>
          <StudioSparkline values={batchSummary.contractSeries} tone="neutral" />
        </div>
        <div className="wb-glass-kpi wb-glass-kpi-warning flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="wb-meta">累计差异项</span>
            <span className="wb-badge wb-badge-warning wb-num">
              失败 {batchSummary.failedItemsCount}
            </span>
          </div>
          <div className="wb-kpi-value text-warning">{batchSummary.totalDiffs}</div>
          <StudioSparkline values={batchSummary.diffSeries} tone="warning" />
        </div>
      </div>

      {/* 1.75fr / 1fr Studio Batch Chart Row */}
      <div className="grid grid-cols-1 lg:grid-cols-[1.75fr_1fr] gap-3.5 items-stretch">
        <StudioDualTrendChart
          title="批次合同处理与差异趋势"
          subtitle="按近期批次创建顺序展示扫描合同数与检出差异数量"
          primaryLabel="扫描合同数"
          primaryValues={batchSummary.contractSeries}
          primaryTone="brand"
          secondaryLabel="检出差异项"
          secondaryValues={batchSummary.diffSeries}
          secondaryTone="warning"
          labels={batchSummary.labels}
          emptyText="暂无批量任务记录，触发跑批或配置定时调度后将显示执行趋势。"
        />
        <StudioDistributionBars
          title="本页批次状态分布"
          headerBadge={
            live ? (
              <LiveStatusChip label="准实时轮询中" />
            ) : (
              <span className="wb-badge wb-num">共 {jobs.length} 批</span>
            )
          }
          items={[
            {
              label: '已完成',
              count: batchSummary.completed,
              pct: completedJobPct,
              tone: 'success',
            },
            {
              label: '已完成 (有异常)',
              count: batchSummary.withErrors,
              pct: jobs.length > 0 ? Math.round((batchSummary.withErrors / jobsDenominator) * 100) : 0,
              tone: 'warning',
            },
            {
              label: '失败 / 中断',
              count: batchSummary.failedOrInterrupted,
              pct: jobs.length > 0 ? Math.round((batchSummary.failedOrInterrupted / jobsDenominator) * 100) : 0,
              tone: 'danger',
            },
            {
              label: '执行中 / 等待',
              count: batchSummary.activeJobs,
              pct: jobs.length > 0 ? Math.round((batchSummary.activeJobs / jobsDenominator) * 100) : 0,
              tone: 'brand',
            },
          ]}
        />
      </div>

      {health && (
        <div className="space-y-3.5">
          <section
            aria-label="定时调度设置"
            className="wb-glass-well p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3.5"
          >
            <div className="flex flex-wrap items-center gap-3">
              <span className="wb-card-title text-ink-900">定时调度</span>
              <div className="wb-seg">
                <button
                  type="button"
                  className={scheduleEnabled ? 'wb-chip wb-chip-active' : 'wb-chip'}
                  onClick={() => setScheduleEnabled((v) => !v)}
                >
                  {scheduleEnabled ? '定时已开启' : '定时已关闭'}
                </button>
              </div>
              <label className="wb-meta flex items-center gap-2">
                <span>每天时刻</span>
                <input
                  type="time"
                  aria-label="定时调度每天时刻"
                  value={scheduleTime}
                  onChange={(e) => setScheduleTime(e.target.value)}
                  className="wb-input wb-num px-2.5"
                />
              </label>
              <input
                type="text"
                aria-label="青云扫描前缀"
                value={scanPrefix}
                onChange={(e) => setScanPrefix(e.target.value)}
                placeholder="青云扫描前缀（留空默认按当天日期扫描）"
                className="wb-input min-w-[260px]"
              />
            </div>
            <div className="flex items-center gap-2">
              {scheduleNote && <span className="wb-meta text-success font-medium">{scheduleNote}</span>}
              <button
                type="button"
                className="wb-btn-secondary"
                disabled={scheduleSaving}
                onClick={() => void saveSchedule()}
              >
                {scheduleSaving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
                保存定时设置
              </button>
            </div>
          </section>
        </div>
      )}

      {!batchReady && (
        <p className="wb-meta">
          青云对象存储未配置时，手动跑批保持禁用，点击不会创建空任务。
        </p>
      )}

      {/* 列表筛选、搜索与排序 */}
      <div className="wb-glass-well p-4 space-y-3">
        <div className="wb-seg flex-wrap">
          {JOB_FILTERS.map((value) => (
            <button
              key={value || 'all'}
              type="button"
              className={statusFilter === value ? 'wb-chip wb-chip-active' : 'wb-chip'}
              onClick={() => {
                setStatusFilter(value);
                setPage(0);
              }}
            >
              {value ? STATUS_LABEL[value] : '全部状态'}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          <div className="lg:col-span-2">
            <input
              className="wb-input w-full"
              value={query}
              placeholder="搜索任务 ID、名称、发起人、保单号"
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(0);
              }}
              aria-label="搜索批量任务"
            />
          </div>
          <select
            className="wb-input"
            aria-label="筛选触发方式"
            value={triggerFilter}
            onChange={(e) => {
              setTriggerFilter(e.target.value);
              setPage(0);
            }}
          >
            <option value="">全部方式</option>
            <option value="MANUAL">手动触发</option>
            <option value="SCHEDULE">定时调度</option>
          </select>
          <input
            type="date"
            className="wb-input"
            aria-label="开始日期"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(0);
            }}
          />
          <div className="flex items-center gap-1.5">
            <select
              className="wb-input flex-1 min-w-0"
              aria-label="任务排序字段"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            >
              <option value="createdAt">按创建时间</option>
              <option value="durationMs">按执行耗时</option>
              <option value="totalItems">按合同总数</option>
              <option value="diffCount">按差异数量</option>
              <option value="issueCount">按问题数量</option>
            </select>
            <button
              type="button"
              className="wb-btn-secondary px-2.5"
              title={sortOrder === 'desc' ? '当前降序，点击切换升序' : '当前升序，点击切换降序'}
              onClick={() => setSortOrder((prev) => (prev === 'desc' ? 'asc' : 'desc'))}
            >
              <ArrowDownUp className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
        {dateFrom && (
          <div className="flex items-center gap-2">
            <span className="wb-meta">结束日期</span>
            <input
              type="date"
              className="wb-input"
              aria-label="结束日期"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(0);
              }}
            />
            <button
              type="button"
              className="wb-btn-ghost"
              onClick={() => {
                setDateFrom('');
                setDateTo('');
                setPage(0);
              }}
            >
              清除日期
            </button>
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-md bg-danger-soft border border-danger-line text-[13px] font-medium text-danger flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* 任务列表 */}
      <div className="space-y-2">
        {jobs.length === 0 && !loading ? (
          <div className="wb-glass-well px-6 py-12 text-center space-y-2">
            <p className="wb-subtitle">还没有启动过批量任务</p>
            <p className="wb-body text-ink-600">任务一旦启动就会持久化留在这里，包括失败、部分成功、取消和中断。</p>
          </div>
        ) : (
          jobs.map((job) => {
            const active = selectedId === job.id;
            const progress = Math.max(0, Math.min(100, job.progress ?? 0));
            return (
              <div
                key={job.id}
                className={`wb-row wb-glass-card flex flex-wrap items-center gap-3 ${active ? 'ring-2 ring-brand-600/35 bg-surface-0/90' : ''}`}
              >
                <button
                  type="button"
                  className="min-w-0 flex-1 flex flex-wrap items-center gap-3 text-left"
                  onClick={() => {
                    setSelectedId(job.id);
                    setSelectedItemId(null);
                    setItemDetail(null);
                    setItemPage(0);
                  }}
                >
                  <div className="min-w-[200px] flex-1">
                    <span className={`block wb-card-title truncate ${active ? 'text-brand-700' : 'text-ink-900'}`}>
                      {job.name || job.id}
                    </span>
                    <span className="wb-meta block">
                      <span className="wb-data">{job.id}</span> · <span className="wb-num">{formatTime(job.createdAt)}</span> · 发起人 {job.actor || '—'} · {job.source || '—'}
                    </span>
                  </div>

                  {statusBadge(job.status)}

                  <div className="flex items-center gap-2 min-w-[110px]">
                    <div className="w-16 h-1.5 rounded-full bg-surface-3 overflow-hidden">
                      <div className="wb-bar-grow-x h-full bg-brand-600" style={{ width: `${progress}%` }} />
                    </div>
                    <span className="wb-data">{progress}%</span>
                  </div>

                  <span className="wb-data shrink-0 text-ink-600">
                    共 {job.totalItems} · 成 {job.successItems} · 败 {job.failedItems} · 跳 {job.skippedItems ?? 0}
                    {(job.interruptedItems ?? 0) > 0 ? ` · 断 ${job.interruptedItems}` : ''}
                  </span>
                  <span className="wb-data shrink-0">
                    差异 {job.diffCount ?? 0} · 问题 {job.issueCount ?? 0}
                  </span>
                  <span className="wb-meta shrink-0">{formatDuration(job.durationMs)}</span>
                </button>

                {(job.status === 'INTERRUPTED' ||
                  job.status === 'FAILED' ||
                  job.status === 'COMPLETED_WITH_ERRORS') && (
                  <button
                    type="button"
                    className="wb-btn-secondary"
                    disabled={resumingId === job.id || running}
                    onClick={() => void resumeBatch(job.id)}
                    title="跳过已成功合同，仅重跑中断或失败合同"
                  >
                    {resumingId === job.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="w-3.5 h-3.5" />
                    )}
                    {resumingId === job.id ? '续跑中' : '断点续跑'}
                  </button>
                )}
                {isOpen(job.status) && (
                  <button
                    type="button"
                    className="wb-btn-danger-ghost"
                    disabled={cancellingId === job.id}
                    onClick={() => void cancelBatch(job.id)}
                  >
                    <Square className="w-3.5 h-3.5" />
                    {cancellingId === job.id ? '取消中' : '取消'}
                  </button>
                )}
              </div>
            );
          })
        )}

        {total > pageSize && (
          <div className="flex items-center justify-between pt-2">
            <span className="wb-meta">
              第 {page + 1} / {totalPages} 页（共 {total} 条）
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="wb-btn-secondary"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                上一页
              </button>
              <button
                type="button"
                className="wb-btn-secondary"
                disabled={page + 1 >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                下一页
              </button>
            </div>
          </div>
        )}
      </div>

      {/* 批量任务详情（页内四大区域） */}
      {detail && selectedId === detail.id && (
        <div className="space-y-6 border-t border-border-strong pt-6" aria-label="批量任务详情">
          {/* 1. 任务概览 */}
          <section className="space-y-3" aria-label="任务概览">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="wb-subtitle">任务概览</h3>
                <span className="wb-data">{detail.name || detail.id}</span>
                {statusBadge(detail.status)}
                <span className="wb-badge wb-num">{detail.jobType || 'CONTRACT_COMPARE'}</span>
                <span className="wb-badge">{detail.trigger === 'SCHEDULE' ? '定时调度' : '手动触发'}</span>
                <span className="wb-badge">{detail.source || '—'}</span>
                <span className="wb-badge">发起人：{detail.actor || '—'}</span>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                {(detail.status === 'INTERRUPTED' ||
                  detail.status === 'FAILED' ||
                  detail.status === 'COMPLETED_WITH_ERRORS') && (
                  <button
                    type="button"
                    className="wb-btn-primary"
                    disabled={resumingId === detail.id || running}
                    onClick={() => void resumeBatch(detail.id)}
                  >
                    {resumingId === detail.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="w-3.5 h-3.5" />
                    )}
                    断点续跑 / 重试失败项
                  </button>
                )}
                {isOpen(detail.status) && (
                  <button
                    type="button"
                    className="wb-btn-danger-ghost"
                    disabled={cancellingId === detail.id}
                    onClick={() => void cancelBatch(detail.id)}
                  >
                    <Square className="w-3.5 h-3.5" />
                    取消任务
                  </button>
                )}
              </div>
            </div>

            <dl className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
              {[
                ['合同总数', detail.totalItems],
                ['成功', detail.successItems],
                ['失败', detail.failedItems],
                ['跳过', detail.skippedItems ?? 0],
                ['中断', detail.interruptedItems ?? 0],
                ['待处理', detail.pendingItems ?? 0],
                ['处理中', detail.runningItems ?? 0],
                ['差异总数', detail.diffCount ?? 0],
                ['问题总数', detail.issueCount ?? 0],
                ['总体进度', `${detail.progress ?? 0}%`],
              ].map(([label, val]) => (
                <div key={String(label)} className="wb-glass-well px-3 py-2.5">
                  <dt className="wb-meta">{label}</dt>
                  <dd className="wb-data font-semibold text-ink-900 mt-0.5">{val}</dd>
                </div>
              ))}
            </dl>

            <div className="flex flex-wrap gap-x-6 gap-y-1 wb-meta">
              <span>任务 ID：<span className="wb-mono text-ink-800">{detail.id}</span></span>
              <span>创建：{formatTime(detail.createdAt)}</span>
              <span>开始：{formatTime(detail.startedAt)}</span>
              <span>结束：{formatTime(detail.finishedAt)}</span>
              <span>耗时：{formatDuration(detail.durationMs)}</span>
              <span>规则版本：<span className="wb-mono text-ink-800">{detail.rulesVersion || '—'}</span></span>
              <span>执行版本：<span className="wb-mono text-ink-800">{detail.execVersion || '1.0.0'}</span></span>
              <span>扫描前缀：<span className="wb-mono text-ink-800">{detail.s3Prefix || '—'}</span></span>
            </div>

            {detail.errorSummary && (
              <div role="alert" className="rounded-md bg-danger-soft border border-danger-line px-3 py-2 text-[13px] font-medium text-danger">
                整体异常摘要：{detail.errorSummary}
              </div>
            )}
          </section>

          {/* 2. 合同处理明细 */}
          <section className="space-y-3 border-t border-border-strong pt-5" aria-label="合同处理明细">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <h3 className="wb-subtitle">
                  合同处理明细 (<span className="wb-num">{itemsTotal}</span>)
                </h3>
                <p className="wb-meta text-[12px]">
                  快速定位本批次中存在差异、执行失败或缺单跳过的合同；已归档合同可一键直达「验收台账」查看截图与终验矩阵
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  className={itemIssuesOnly ? 'wb-chip wb-chip-active' : 'wb-chip'}
                  onClick={() => setItemIssuesOnly((v) => !v)}
                  title="仅展示存在差异、失败、中断或缺单跳过的合同"
                >
                  仅看异常/差异
                </button>
                <div>
                  <input
                    className="wb-input"
                    value={itemQuery}
                    placeholder="搜索保单号 / 合同名 / 文件名"
                    aria-label="搜索合同"
                    onChange={(event) => {
                      setItemQuery(event.target.value);
                      setItemPage(0);
                    }}
                  />
                </div>
                <select
                  className="wb-input"
                  aria-label="筛选合同状态"
                  value={itemStatusFilter}
                  onChange={(e) => {
                    setItemStatusFilter(e.target.value);
                    setItemPage(0);
                  }}
                >
                  {ITEM_FILTERS.map((st) => (
                    <option key={st || 'all'} value={st}>
                      {st ? STATUS_LABEL[st] || st : '全部处理状态'}
                    </option>
                  ))}
                </select>
                <select
                  className="wb-input"
                  aria-label="筛选合同严重程度"
                  value={itemSeverityFilter}
                  onChange={(e) => {
                    setItemSeverityFilter(e.target.value);
                    setItemPage(0);
                  }}
                >
                  <option value="">全部严重程度</option>
                  <option value="blocker">致命</option>
                  <option value="major">严重</option>
                  <option value="minor">轻微</option>
                  <option value="none">无问题</option>
                </select>
                <select
                  className="wb-input"
                  aria-label="合同排序"
                  value={itemSortBy}
                  onChange={(e) => setItemSortBy(e.target.value as typeof itemSortBy)}
                >
                  <option value="policyNo">按保单号</option>
                  <option value="diffCount">按差异数</option>
                  <option value="issueCount">按问题数</option>
                  <option value="durationMs">按耗时</option>
                  <option value="status">按状态</option>
                </select>
                <button
                  type="button"
                  className="wb-btn-secondary px-2.5"
                  onClick={() => setItemSortOrder((o) => (o === 'asc' ? 'desc' : 'asc'))}
                  title="切换升降序"
                >
                  <ArrowDownUp className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {(() => {
              const displayedItems = itemIssuesOnly
                ? items.filter(
                    (it) =>
                      it.status !== 'SUCCESS' ||
                      it.outcome === 'FAIL' ||
                      (it.diffCount ?? 0) > 0 ||
                      (it.issueCount ?? 0) > 0 ||
                      it.pairingState === 'WAITING_PAIR'
                  )
                : items;

              if (displayedItems.length === 0) {
                return (
                  <p className="wb-meta">
                    {itemIssuesOnly
                      ? '本页合同均无异常或差异（可关闭「仅看异常/差异」查看全部合同）。'
                      : '本次扫描或筛选条件下没有合同明细。'}
                  </p>
                );
              }

              return (
                <div className="space-y-1.5">
                  {displayedItems.map((item) => {
                    const activeItem = selectedItemId === item.id;
                    const hasIssue =
                      item.status !== 'SUCCESS' ||
                      item.outcome === 'FAIL' ||
                      (item.diffCount ?? 0) > 0 ||
                      (item.issueCount ?? 0) > 0;
                    return (
                      <div
                        key={item.id}
                        className={`wb-row flex flex-wrap items-center gap-2 ${activeItem ? 'bg-surface-2' : ''}`}
                      >
                        <div className="min-w-[200px] flex-1">
                          <span className={`wb-data block ${activeItem ? 'text-brand-700' : 'text-ink-900'}`}>
                            {item.policyNo}
                            {item.contractName && item.contractName !== item.policyNo
                              ? ` · ${item.contractName}`
                              : ''}
                          </span>
                          <span className="wb-meta block">
                            旧：{item.oldPdfName || '—'} ({item.oldPageCount ?? 0}页) · 新：{item.newPdfName || '—'} ({item.newPageCount ?? 0}页)
                            {item.contractVersion ? ` · 版本 ${item.contractVersion}` : ''}
                          </span>
                        </div>

                        {statusBadge(item.status)}
                        {item.oldSourceKind === 'S3' && (
                          <span className="wb-badge wb-badge-brand">S3旧件</span>
                        )}
                        {item.pairingState === 'WAITING_PAIR' && (
                          <span className="wb-badge wb-badge-warning">待补齐配对</span>
                        )}
                        {item.pairingState === 'REPAIRED' && (
                          <span className="wb-badge wb-badge-success">
                            已重配{item.repairedByJobId ? ` (${item.repairedByJobId})` : ''}
                          </span>
                        )}
                        {outcomeBadge(item.outcome)}
                        {severityBadge(item.severity)}

                        <span className="wb-data shrink-0">
                          差异 {item.diffCount ?? 0} · 问题 {item.issueCount ?? 0}
                        </span>
                        <span className="wb-meta shrink-0">{formatDuration(item.durationMs)}</span>

                        {item.verificationRecordId && onOpenRecord && (
                          <button
                            type="button"
                            className={hasIssue ? 'wb-btn-primary' : 'wb-btn-secondary'}
                            onClick={() => onOpenRecord(item.verificationRecordId!)}
                            title="前往验收台账打开完整字段矩阵、局部缺陷截图、白名单豁免与导出"
                          >
                            <ExternalLink className="w-3.5 h-3.5" />
                            验收台账详情
                          </button>
                        )}

                        <button
                          type="button"
                          className={item.verificationRecordId && onOpenRecord ? 'wb-btn-ghost' : 'wb-btn-secondary'}
                          onClick={() => void openItemDetail(item.id)}
                          title="在当前页快速预览该合同检出问题、文件哈希与执行诊断"
                        >
                          <FileText className="w-3.5 h-3.5" />
                          问题速览 / 诊断
                        </button>

                        {(item.errorMessage || item.skipReason) && (
                          <span
                            className={`wb-meta w-full ${
                              item.status === 'FAILED' || item.status === 'INTERRUPTED'
                                ? 'text-danger'
                                : 'text-warning'
                            }`}
                          >
                            {item.skipReason ? `[${SKIP_REASON_LABEL[item.skipReason] || item.skipReason}] ` : ''}
                            {item.errorMessage}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              );
            })()}

            {itemsTotal > itemPageSize && (
              <div className="flex items-center justify-between">
                <span className="wb-meta">
                  第 {itemPage + 1} / {itemTotalPages} 页（共 {itemsTotal} 份合同）
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    className="wb-btn-secondary"
                    disabled={itemPage === 0}
                    onClick={() => setItemPage((p) => Math.max(0, p - 1))}
                  >
                    上一页
                  </button>
                  <button
                    type="button"
                    className="wb-btn-secondary"
                    disabled={itemPage + 1 >= itemTotalPages}
                    onClick={() => setItemPage((p) => p + 1)}
                  >
                    下一页
                  </button>
                </div>
              </div>
            )}
          </section>

          {/* 单份合同问题速览与执行诊断（轻量页内展开；完整字段矩阵、截图与裁定在验收台账） */}
          {(selectedItemId || itemDetailLoading) && (
            <section
              ref={itemDetailRef}
              className="wb-glass-panel space-y-4 p-4 sm:p-5"
              aria-label="单份合同问题速览与执行诊断"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="wb-subtitle">
                  单份合同问题速览与执行诊断
                  {itemDetail ? ` · ${itemDetail.item.policyNo}` : ''}
                </h3>
                <div className="flex flex-wrap items-center gap-2">
                  {itemDetail?.item.verificationRecordId && onOpenRecord && (
                    <button
                      type="button"
                      className="wb-btn-primary"
                      onClick={() => onOpenRecord(itemDetail.item.verificationRecordId!)}
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                      在验收台账打开完整详情
                    </button>
                  )}
                  {itemDetail && (
                    <button
                      type="button"
                      className="wb-btn-secondary"
                      onClick={() => downloadContractReport(itemDetail)}
                    >
                      <Download className="w-3.5 h-3.5" />
                      导出诊断 JSON
                    </button>
                  )}
                  <button
                    type="button"
                    className="wb-btn-ghost"
                    onClick={() => {
                      setSelectedItemId(null);
                      setItemDetail(null);
                      setHighlightedFindingId(null);
                    }}
                  >
                    <X className="w-4 h-4" />
                    收起
                  </button>
                </div>
              </div>

              {itemDetailLoading && !itemDetail ? (
                <p className="inline-flex items-center gap-2 wb-meta text-brand-700">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  正在加载合同问题与执行诊断...
                </p>
              ) : (
                itemDetail && (
                  <div className="space-y-4">
                    <div className="flex flex-wrap items-center gap-2">
                      {statusBadge(itemDetail.item.status)}
                      {outcomeBadge(itemDetail.item.outcome)}
                      {severityBadge(itemDetail.item.severity)}
                      <span className="wb-badge">合同名：{itemDetail.item.contractName || itemDetail.item.policyNo}</span>
                      {itemDetail.item.contractVersion && (
                        <span className="wb-badge">版本：{itemDetail.item.contractVersion}</span>
                      )}
                      <span className="wb-badge">耗时：{formatDuration(itemDetail.item.durationMs)}</span>
                    </div>

                    {itemDetail.item.verificationRecordId && onOpenRecord && (
                      <div className="wb-glass-well px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
                        <span className="wb-meta text-ink-800">
                          已归档至「验收台账」（<span className="wb-mono text-ink-900">{itemDetail.item.verificationRecordId}</span>）：完整 4 列核心字段矩阵、缺陷现场截图、白名单豁免、多轮复测对比及图文报告导出均在验收台账中统一处理。
                        </span>
                        <button
                          type="button"
                          className="wb-btn-ghost h-8 px-2.5 text-[12px] text-brand-700 shrink-0"
                          onClick={() => onOpenRecord(itemDetail.item.verificationRecordId!)}
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          前往验收台账
                        </button>
                      </div>
                    )}

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div className="wb-glass-well p-3.5 space-y-1">
                        <div className="wb-meta text-ink-900 font-medium">打印服务商合同文件</div>
                        <div className="wb-data">{itemDetail.item.oldPdfName || '—'}</div>
                        <div className="wb-meta">页数：<span className="wb-num">{itemDetail.item.oldPageCount ?? 0}</span> · 路径：<span className="wb-mono text-ink-700 break-all">{itemDetail.item.oldPdfKey || '—'}</span></div>
                        <div className="wb-meta break-all">SHA256：<span className="wb-mono text-ink-800">{itemDetail.item.oldSha256 || '—'}</span></div>
                      </div>
                      <div className="wb-glass-well p-3.5 space-y-1">
                        <div className="wb-meta text-ink-900 font-medium">打印平台合同文件</div>
                        <div className="wb-data">{itemDetail.item.newPdfName || '—'}</div>
                        <div className="wb-meta">页数：<span className="wb-num">{itemDetail.item.newPageCount ?? 0}</span> · 路径：<span className="wb-mono text-ink-700 break-all">{itemDetail.item.newPdfKey || '—'}</span></div>
                        <div className="wb-meta break-all">SHA256：<span className="wb-mono text-ink-800">{itemDetail.item.newSha256 || '—'}</span></div>
                      </div>
                    </div>

                    {itemDetail.item.errorMessage && (
                      <div role="alert" className="rounded-md bg-danger-soft border border-danger-line px-3 py-2 text-[13px] font-medium text-danger">
                        处理异常 / 原因：{itemDetail.item.errorMessage}
                      </div>
                    )}

                    {/* 本合同检出问题速览 */}
                    <div className="space-y-2">
                      <h4 className="wb-meta text-ink-900">
                        本合同检出差异与问题速览 ({itemDetail.findings.length})
                      </h4>
                      {itemDetail.findings.length === 0 ? (
                        <p className="wb-meta">该合同未检出字段或内容差异。</p>
                      ) : (
                        <div className="space-y-1.5 max-h-[340px] overflow-y-auto">
                          {itemDetail.findings.map((f) => {
                            const focused = highlightedFindingId === f.id;
                            return (
                              <div
                                key={f.id}
                                className={`wb-row space-y-1 bg-surface-0 ${focused ? 'bg-brand-50' : ''}`}
                              >
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className={`wb-data ${focused ? 'text-brand-700' : 'text-ink-900'}`}>
                                    {f.fieldLabel}
                                  </span>
                                  <span className="wb-badge">{f.section || '合同正文'}</span>
                                  <span className="wb-badge">{DIFF_TYPE_LABEL[f.diffType] || f.diffType}</span>
                                  {severityBadge(f.severity)}
                                  {f.isRuleException && <span className="wb-badge wb-badge-danger">规则异常</span>}
                                  {f.needsReview && <span className="wb-badge wb-badge-warning">待人工复核</span>}
                                  {(f.oldPage || f.newPage) && (
                                    <span className="wb-meta">
                                      页码：旧P.{f.oldPage ?? '—'} / 新P.{f.newPage ?? '—'}
                                    </span>
                                  )}
                                </div>
                                <p className="wb-meta text-ink-800 break-all">
                                  打印服务商：{f.oldValue || '（空）'} → 打印平台：{f.newValue || '（空）'}
                                </p>
                                <p className="wb-meta">判断依据：{f.basis || '—'}</p>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    {/* 原始 PDF 比对引擎报告摘要 */}
                    {itemDetail.compareTask && (
                      <div className="rounded-md bg-surface-0 p-3 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="wb-meta text-ink-900">
                            原始 PDF 比对引擎报告：<span className="wb-mono text-ink-800">{itemDetail.compareTask.id}</span> · 结论 <span className="wb-mono text-ink-800">{itemDetail.compareTask.verdict}</span>
                          </span>
                          <a
                            href={`/api/v1/pdf-compare/tasks/${itemDetail.compareTask.id}/report`}
                            target="_blank"
                            rel="noreferrer"
                            className="wb-btn-ghost"
                          >
                            <ExternalLink className="w-3.5 h-3.5" />
                            查看原始引擎 JSON 报告
                          </a>
                        </div>
                        <p className="wb-meta">{itemDetail.compareTask.statement}</p>
                        <p className="wb-meta">
                          旧版 {itemDetail.compareTask.summary.oldPageCount} 页 / 新版 {itemDetail.compareTask.summary.newPageCount} 页 · 确信配对 {itemDetail.compareTask.summary.matchedPages} 页 · 新增 {itemDetail.compareTask.summary.addedPages} 页 · 缺失 {itemDetail.compareTask.summary.missingPages} 页 · 覆盖(文本:{itemDetail.compareTask.summary.coverage.text}, 表格:{itemDetail.compareTask.summary.coverage.tables}, 视觉:{itemDetail.compareTask.summary.coverage.visual}, OCR:{itemDetail.compareTask.summary.coverage.ocr})
                        </p>
                      </div>
                    )}

                    {/* 单份合同执行事件 */}
                    {itemDetail.events.length > 0 && (
                      <div className="space-y-1.5">
                        <h4 className="wb-meta text-ink-900">该合同执行事件 ({itemDetail.events.length})</h4>
                        {itemDetail.events.map((ev) => (
                          <div key={ev.id} className="wb-row bg-surface-0 flex flex-wrap items-center gap-2">
                            <span className="wb-meta">{formatTime(ev.at)}</span>
                            <span className="wb-badge">{STAGE_LABEL[ev.stage] || ev.stage}</span>
                            <span className="wb-data flex-1 min-w-0">{ev.message}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )
              )}
            </section>
          )}

          {/* 3. 本批次执行异常与问题汇总 */}
          <section className="space-y-3 border-t border-border-strong pt-5" aria-label="本批次执行异常与问题汇总">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <h3 className="wb-subtitle">本批次执行异常与问题汇总 (<span className="wb-num">{findings.length}</span>)</h3>
                <p className="wb-meta text-[12px]">
                  汇总本批次全部执行报错与字段/内容差异；点击任意问题可定位合同诊断，或直接跳转「验收台账」复核裁定
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  className="wb-input"
                  value={findingPolicyFilter}
                  placeholder="按保单号筛选问题"
                  aria-label="按保单号筛选问题"
                  onChange={(e) => setFindingPolicyFilter(e.target.value)}
                />
                <select
                  className="wb-input"
                  aria-label="筛选问题类型"
                  value={findingTypeFilter}
                  onChange={(e) => setFindingTypeFilter(e.target.value)}
                >
                  <option value="">全部差异类型</option>
                  <option value="modified">修改</option>
                  <option value="added">新增</option>
                  <option value="deleted">删除</option>
                  <option value="missing">缺失</option>
                  <option value="format">格式变化</option>
                  <option value="structure">结构变化</option>
                </select>
                <select
                  className="wb-input"
                  aria-label="筛选问题严重程度"
                  value={findingSeverityFilter}
                  onChange={(e) => setFindingSeverityFilter(e.target.value)}
                >
                  <option value="">全部严重程度</option>
                  <option value="blocker">致命</option>
                  <option value="major">严重</option>
                  <option value="minor">轻微</option>
                </select>
                <button
                  type="button"
                  className={findingReviewOnly ? 'wb-chip wb-chip-active' : 'wb-chip'}
                  onClick={() => setFindingReviewOnly((v) => !v)}
                >
                  仅看需人工复核
                </button>
              </div>
            </div>

            {failedOrInterruptedItems.length > 0 && (
              <div className="space-y-1.5">
                {failedOrInterruptedItems.map((item) => (
                  <button
                    key={`err-${item.id}`}
                    type="button"
                    className="wb-row w-full flex flex-wrap items-center gap-2 text-left bg-danger-soft"
                    onClick={() => void openItemDetail(item.id)}
                  >
                    <span className="wb-data text-danger">{item.policyNo}</span>
                    {statusBadge(item.status)}
                    <span className="wb-meta text-danger flex-1 min-w-0">{item.errorMessage || '执行异常'}</span>
                    <span className="wb-meta text-brand-700">查看诊断</span>
                  </button>
                ))}
              </div>
            )}

            {findings.length === 0 ? (
              <p className="wb-meta">当前筛选条件下没有字段或内容差异问题。</p>
            ) : (
              <div className="space-y-1.5 max-h-[360px] overflow-y-auto">
                {findings.map((finding) => {
                  const matchedItem = items.find((it) => it.id === finding.itemId);
                  const linkedRecordId = matchedItem?.verificationRecordId;
                  return (
                    <div
                      key={finding.id}
                      className="wb-row w-full flex flex-wrap items-start gap-2"
                    >
                      <button
                        type="button"
                        className="flex-1 min-w-[240px] flex flex-wrap items-start gap-2 text-left outline-none"
                        onClick={() => void openItemDetail(finding.itemId, finding.id)}
                      >
                        {finding.policyNo && <span className="wb-data text-brand-700">{finding.policyNo}</span>}
                        <span className="wb-data text-ink-900">{finding.fieldLabel}</span>
                        <span className="wb-badge">{finding.section || '合同正文'}</span>
                        <span className="wb-badge">{DIFF_TYPE_LABEL[finding.diffType] || finding.diffType}</span>
                        {finding.status === 'exempted' ? (
                          <span className="wb-badge">已白名单豁免</span>
                        ) : (
                          severityBadge(finding.severity)
                        )}
                        {finding.status !== 'exempted' && finding.isRuleException && (
                          <span className="wb-badge wb-badge-danger">规则异常</span>
                        )}
                        {finding.status !== 'exempted' && finding.needsReview && (
                          <span className="wb-badge wb-badge-warning">待复核</span>
                        )}
                        {(finding.oldPage || finding.newPage) && (
                          <span className="wb-meta">
                            旧P.{finding.oldPage ?? '—'} / 新P.{finding.newPage ?? '—'}
                          </span>
                        )}
                        <span className="wb-meta w-full break-all">
                          旧：{finding.oldValue || '（空）'} · 新：{finding.newValue || '（空）'}
                        </span>
                        <span className="wb-meta w-full">{finding.basis}</span>
                      </button>

                      {linkedRecordId && onOpenRecord && (
                        <button
                          type="button"
                          className="wb-btn-ghost h-8 px-2.5 text-[12px] text-brand-700 shrink-0"
                          onClick={() => onOpenRecord(linkedRecordId)}
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          验收台账
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* 4. 执行日志 */}
          <section className="space-y-3 border-t border-border-strong pt-5" aria-label="执行日志">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="wb-subtitle">执行日志 (<span className="wb-num">{events.length}</span>)</h3>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  className="wb-input"
                  aria-label="筛选日志级别"
                  value={eventLevelFilter}
                  onChange={(e) => setEventLevelFilter(e.target.value)}
                >
                  <option value="">全部级别</option>
                  <option value="info">info</option>
                  <option value="warning">warning</option>
                  <option value="error">error</option>
                </select>
                <select
                  className="wb-input"
                  aria-label="筛选日志阶段"
                  value={eventStageFilter}
                  onChange={(e) => setEventStageFilter(e.target.value)}
                >
                  <option value="">全部阶段</option>
                  <option value="create">create（创建）</option>
                  <option value="scan">scan（扫描）</option>
                  <option value="item">item（合同）</option>
                  <option value="finish">finish（结束）</option>
                  <option value="recover">recover（恢复）</option>
                </select>
              </div>
            </div>

            {events.length === 0 ? (
              <p className="wb-meta">没有匹配的日志事件。</p>
            ) : (
              <div className="space-y-1.5 max-h-[360px] overflow-y-auto">
                {events.map((event) => {
                  const hasDetail = Boolean(event.detail && event.detail.trim());
                  const expanded = Boolean(expandedEventIds[event.id]);
                  return (
                    <div key={event.id} className="wb-row space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="wb-meta shrink-0">{formatTime(event.at)}</span>
                        <span className="wb-badge">{STAGE_LABEL[event.stage] || event.stage}</span>
                        <span
                          className={`wb-badge ${
                            event.level === 'error'
                              ? 'wb-badge-danger'
                              : event.level === 'warning'
                                ? 'wb-badge-warning'
                                : ''
                          }`}
                        >
                          {event.level}
                        </span>
                        <span className="wb-data min-w-0 flex-1">{event.message}</span>
                        {hasDetail && (
                          <button
                            type="button"
                            className="wb-btn-ghost"
                            onClick={() =>
                              setExpandedEventIds((prev) => ({
                                ...prev,
                                [event.id]: !prev[event.id],
                              }))
                            }
                          >
                            {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                            诊断堆栈
                          </button>
                        )}
                      </div>
                      {hasDetail && expanded && (
                        <div className="wb-code">
                          <pre className="p-3 text-[13px] overflow-x-auto whitespace-pre-wrap break-all">
                            {event.detail}
                          </pre>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
