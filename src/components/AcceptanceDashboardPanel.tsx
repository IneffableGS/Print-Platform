import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  Clock,
  Cpu,
  FolderSync,
  Layers,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Upload,
  XCircle,
} from 'lucide-react';
import {
  AnalyticsOverviewPayload,
  AnalyticsTrackSummary,
  LedgerDrillFilter,
  RecordSeverityTier,
  VerificationSource,
  VerifyEngineSource,
} from '../types/contract';
import { apiJson } from '../utils/api';
import { StudioDualTrendChart } from './StudioAnalytics';

interface AcceptanceDashboardPanelProps {
  onDrillToLedger: (filter: Omit<LedgerDrillFilter, 'token'>) => void;
  onGoToBatchJobs?: () => void;
}

const EMPTY_TRACK: AnalyticsTrackSummary = {
  totalCount: 0,
  passCount: 0,
  passRate: 0,
  blockerCount: 0,
  majorCount: 0,
  minorCount: 0,
  pendingRetestCount: 0,
  defectItems: { blocker: 0, major: 0, minor: 0 },
  engineBreakdown: {
    aiFinalCount: 0,
    aiFinalRate: 0,
    ruleFallbackCount: 0,
    ruleFallbackRate: 0,
    localOcrCount: 0,
    localOcrRate: 0,
  },
  recentRecords: [],
};

function formatRate(total: number, rate: number): string {
  if (total <= 0) return '—';
  return `${Number.isInteger(rate) ? rate : rate.toFixed(1)}%`;
}

function getTierBadge(tier: RecordSeverityTier) {
  switch (tier) {
    case 'PASS':
      return <span className="wb-badge wb-badge-success">通过</span>;
    case 'BLOCKER':
      return <span className="wb-badge wb-badge-danger">严禁上线</span>;
    case 'MAJOR':
      return <span className="wb-badge wb-badge-warning">严重</span>;
    default:
      return <span className="wb-badge">轻微</span>;
  }
}

export const AcceptanceDashboardPanel: React.FC<AcceptanceDashboardPanelProps> = ({
  onDrillToLedger,
  onGoToBatchJobs,
}) => {
  const [days, setDays] = useState<number | null>(null);
  const [dedupByContract, setDedupByContract] = useState<boolean>(true);
  const [overview, setOverview] = useState<AnalyticsOverviewPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      params.set('dedup_by_contract', dedupByContract ? 'true' : 'false');
      if (days !== null && days > 0) {
        params.set('days', String(days));
      }
      const { response, data } = await apiJson<{
        data?: AnalyticsOverviewPayload;
        error?: { message?: string };
      }>(`/api/v1/analytics/overview?${params.toString()}`);
      if (!response.ok || !data?.data) {
        throw new Error(data?.error?.message || '获取验收看板统计数据失败');
      }
      setOverview(data.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载验收看板失败');
    } finally {
      setLoading(false);
    }
  }, [days, dedupByContract]);

  useEffect(() => {
    void fetchOverview();
  }, [fetchOverview]);

  const overall = overview?.overall ?? EMPTY_TRACK;
  const manualTrack = overview?.by_source?.manual ?? EMPTY_TRACK;
  const batchTrack = overview?.by_source?.batch ?? EMPTY_TRACK;
  const topDefects = overview?.top_defect_fields ?? [];
  const trends = overview?.trends ?? [];
  const batchSummary = overview?.batch_summary ?? {
    totalJobs: 0,
    completedJobs: 0,
    interruptedJobs: 0,
    failedJobs: 0,
    runningJobs: 0,
    pairedSuccessItems: 0,
    skippedUnpairedItems: 0,
    waitingPairItems: 0,
    repairedItems: 0,
    failedItems: 0,
  };

  const scopeUnit = dedupByContract ? '份' : '次';
  const showAllRoundsFlag = !dedupByContract;

  const triggerDrill = (partial: Omit<LedgerDrillFilter, 'token' | 'showAllRounds'>) => {
    onDrillToLedger({
      source: 'ALL',
      severityTier: 'ALL',
      verdict: 'ALL',
      verifyEngine: 'ALL',
      fieldLabel: null,
      searchQuery: '',
      recordId: null,
      ...partial,
      showAllRounds: showAllRoundsFlag,
    });
  };

  const renderTrackCard = (
    source: VerificationSource,
    title: string,
    subtitle: string,
    icon: React.ReactNode,
    track: AnalyticsTrackSummary
  ) => {
    const engine = track.engineBreakdown ?? EMPTY_TRACK.engineBreakdown!;
    const recent = track.recentRecords ?? [];
    const hasData = track.totalCount > 0;

    const buckets: Array<{
      tier: RecordSeverityTier;
      label: string;
      sublabel: string;
      count: number;
      itemCount?: number;
      toneCls: string;
      valueCls: string;
      dotCls: string;
    }> = [
      {
        tier: 'PASS',
        label: '验收通过',
        sublabel: '零未豁免阻断',
        count: track.passCount,
        toneCls: 'hover:border-success-line hover:bg-success-soft/45',
        valueCls: 'text-success',
        dotCls: 'bg-success',
      },
      {
        tier: 'BLOCKER',
        label: '严禁上线 (致命)',
        sublabel: `${track.defectItems?.blocker ?? 0} 项致命差异`,
        count: track.blockerCount,
        itemCount: track.defectItems?.blocker ?? 0,
        toneCls: 'hover:border-danger-line hover:bg-danger-soft/45',
        valueCls: track.blockerCount > 0 ? 'text-danger' : 'text-ink-900',
        dotCls: 'bg-danger',
      },
      {
        tier: 'MAJOR',
        label: '严重缺陷',
        sublabel: `${track.defectItems?.major ?? 0} 项严重差异`,
        count: track.majorCount,
        itemCount: track.defectItems?.major ?? 0,
        toneCls: 'hover:border-warning-line hover:bg-warning-soft/45',
        valueCls: track.majorCount > 0 ? 'text-warning' : 'text-ink-900',
        dotCls: 'bg-warning',
      },
      {
        tier: 'MINOR',
        label: '轻微缺陷',
        sublabel: `${track.defectItems?.minor ?? 0} 项轻微/待复核`,
        count: track.minorCount,
        itemCount: track.defectItems?.minor ?? 0,
        toneCls: 'hover:border-brand-200 hover:bg-brand-50/55',
        valueCls: 'text-ink-900',
        dotCls: 'bg-brand-600',
      },
    ];

    const engines: Array<{
      key: VerifyEngineSource;
      label: string;
      count: number;
      rate: number;
      badgeCls: string;
    }> = [
      {
        key: 'ai_final',
        label: 'AI 终验',
        count: engine.aiFinalCount,
        rate: engine.aiFinalRate,
        badgeCls: 'wb-badge-brand',
      },
      {
        key: 'rule_fallback',
        label: '规则降级终验',
        count: engine.ruleFallbackCount,
        rate: engine.ruleFallbackRate,
        badgeCls: '',
      },
      {
        key: 'local_ocr_preview',
        label: '本地 OCR 预览',
        count: engine.localOcrCount,
        rate: engine.localOcrRate,
        badgeCls: 'wb-badge-warning',
      },
    ];

    return (
      <section
        aria-label={title}
        className="wb-glass-card p-4 sm:p-5 flex flex-col justify-between gap-4"
      >
        <div className="space-y-3.5">
          {/* Track Header */}
          <div className="flex flex-wrap items-start justify-between gap-2.5">
            <div className="space-y-0.5">
              <div className="flex items-center gap-2">
                {icon}
                <h3 className="wb-subtitle text-ink-900">{title}</h3>
                <span className="wb-badge wb-num">
                  {track.totalCount} {scopeUnit}
                </span>
              </div>
              <p className="wb-meta">{subtitle}</p>
            </div>

            <button
              type="button"
              onClick={() => triggerDrill({ source })}
              className="wb-btn-ghost h-7 px-2.5 text-[12px] text-brand-700 inline-flex items-center gap-1"
              title={`查看全部${title}记录`}
            >
              <span>查看轨道台账</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Pass Rate Progress Strip */}
          <div className="wb-glass-well p-3 space-y-2">
            <div className="flex items-baseline justify-between gap-2">
              <span className="wb-meta font-medium text-ink-700">轨道验收通过率</span>
              <div className="flex items-baseline gap-2">
                <span className="wb-meta wb-num">
                  通过 {track.passCount} / {track.totalCount} {scopeUnit}
                </span>
                <span
                  className={`wb-data text-[16px] font-semibold ${
                    !hasData
                      ? 'text-ink-500'
                      : track.passRate >= 90
                        ? 'text-success'
                        : track.blockerCount > 0
                          ? 'text-danger'
                          : 'text-brand-700'
                  }`}
                >
                  {formatRate(track.totalCount, track.passRate)}
                </span>
              </div>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-surface-3/90">
              <div
                className="wb-bar-fill h-full rounded-full"
                style={{
                  width: hasData ? `${Math.max(3, Math.min(100, track.passRate))}%` : '0%',
                  background:
                    track.passRate >= 90
                      ? 'linear-gradient(90deg, var(--color-success), color-mix(in srgb, var(--color-success) 72%, #ffffff))'
                      : 'linear-gradient(90deg, var(--color-brand-600), var(--color-brand-400))',
                }}
              />
            </div>
          </div>

          {/* 4-Cell Clickable Conclusion & Severity Distribution */}
          <div className="grid grid-cols-2 gap-2.5">
            {buckets.map((b) => (
              <button
                key={b.tier}
                type="button"
                onClick={() =>
                  triggerDrill({
                    source,
                    severityTier: b.tier,
                  })
                }
                aria-label={`${title} - ${b.label} ${b.count} ${scopeUnit}`}
                className={`group text-left rounded-lg border border-border-subtle/90 bg-surface-0/65 px-3 py-2.5 transition-all duration-150 ${b.toneCls} focus-visible:shadow-[var(--wb-focus)] outline-none`}
              >
                <div className="flex items-center justify-between gap-1.5">
                  <span className="inline-flex items-center gap-1.5 wb-meta font-medium text-ink-700">
                    <span className={`size-2 rounded-full ${b.dotCls}`} />
                    <span>{b.label}</span>
                  </span>
                  <ArrowUpRight className="w-3.5 h-3.5 text-ink-400 opacity-70 group-hover:text-brand-600 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform" />
                </div>
                <div className="mt-1 flex items-baseline justify-between gap-2">
                  <span className={`wb-kpi-value text-[20px] ${b.valueCls}`}>
                    {b.count}
                    <span className="wb-meta font-normal ml-1">{scopeUnit}</span>
                  </span>
                  <span className="wb-meta text-[11px] truncate">{b.sublabel}</span>
                </div>
              </button>
            ))}
          </div>

          {/* Verify Engine Breakdown */}
          <div className="space-y-1.5 pt-1 border-t border-border-subtle/75">
            <div className="flex items-center justify-between text-[12px] text-ink-600">
              <span className="inline-flex items-center gap-1 font-medium">
                <Cpu className="w-3.5 h-3.5 text-brand-600" />
                <span>终验引擎构成（点击按引擎过滤）</span>
              </span>
              <span className="wb-meta">
                AI 占比 {formatRate(track.totalCount, engine.aiFinalRate)}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {engines.map((eng) => (
                <button
                  key={eng.key}
                  type="button"
                  onClick={() =>
                    triggerDrill({
                      source,
                      verifyEngine: eng.key,
                    })
                  }
                  className={`wb-chip wb-num text-[12px] h-7 px-2.5 ${
                    eng.count > 0 ? 'text-ink-900' : 'text-ink-500'
                  }`}
                  title={`筛选 ${title} · ${eng.label}`}
                >
                  <span>{eng.label}</span>
                  <span className="font-semibold">{eng.count}</span>
                  <span className="text-ink-500">
                    ({hasData ? `${eng.rate}%` : '0%'})
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Recent Records Feed */}
        <div className="space-y-2 pt-2 border-t border-border-subtle/75">
          <div className="flex items-center justify-between">
            <span className="wb-meta font-semibold text-ink-700">最近验证动态</span>
            <span className="wb-meta text-[11px]">点击直达合同详情</span>
          </div>
          {recent.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border-strong bg-surface-1/45 px-3 py-3 text-center wb-meta">
              当前时间窗口暂无{title}记录（0 {scopeUnit}）
            </div>
          ) : (
            <div className="divide-y divide-border-subtle/65 rounded-lg border border-border-subtle/80 bg-surface-0/55 overflow-hidden">
              {recent.map((rec) => (
                <button
                  key={rec.id}
                  type="button"
                  onClick={() =>
                    triggerDrill({
                      source,
                      recordId: rec.id,
                    })
                  }
                  className="w-full px-3 py-2 text-left flex items-center justify-between gap-2 hover:bg-brand-50/55 transition-colors text-[12px]"
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="wb-data font-semibold text-ink-900 truncate">
                      {rec.policyNo}
                    </span>
                    {rec.roundNo > 1 && (
                      <span className="wb-badge wb-badge-brand wb-num text-[11px]">
                        R{rec.roundNo}
                      </span>
                    )}
                    {rec.productName && (
                      <span className="wb-meta truncate max-w-[130px] hidden sm:inline">
                        {rec.productName}
                      </span>
                    )}
                  </div>
                  <div className="shrink-0 flex items-center gap-2">
                    {getTierBadge(rec.severityTier)}
                    <span className="wb-data text-[11px] text-ink-500">
                      {rec.createdAt
                        ? new Date(rec.createdAt).toLocaleDateString('zh-CN', {
                            month: '2-digit',
                            day: '2-digit',
                          })
                        : '—'}
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </section>
    );
  };

  const maxDefectCount = Math.max(1, ...topDefects.map((d) => d.totalCount));

  return (
    <div className="space-y-5">
      {/* Header & Filter Control Bar */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5">
          <h2 className="wb-title flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-brand-600" strokeWidth={1.6} />
            <span>验收看板 · 手工与批量双轨质量核算</span>
          </h2>
          <p className="wb-body text-ink-600">
            入口双轨、台账归一：分别核算手工上传与青云 S3 批量验证通过率及缺陷分布；点击任意指标或缺陷字段直接下钻至「偏差清单」。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="wb-seg" role="group" aria-label="统计去重口径切换">
            <button
              type="button"
              onClick={() => setDedupByContract(true)}
              className={dedupByContract ? 'wb-chip wb-chip-active' : 'wb-chip'}
            >
              最新合同口径（去重）
            </button>
            <button
              type="button"
              onClick={() => setDedupByContract(false)}
              className={!dedupByContract ? 'wb-chip wb-chip-active' : 'wb-chip'}
            >
              全部流水口径
            </button>
          </div>

          <div className="wb-seg" role="group" aria-label="统计时间范围切换">
            {[
              { value: 7, label: '近 7 天' },
              { value: 30, label: '近 30 天' },
              { value: null, label: '全部' },
            ].map((opt) => {
              const active = days === opt.value;
              return (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => setDays(opt.value)}
                  className={active ? 'wb-chip wb-chip-active wb-num' : 'wb-chip wb-num'}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => void fetchOverview()}
            disabled={loading}
            className="wb-btn-secondary h-9"
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
            <span>刷新看板</span>
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-md bg-danger-soft border border-danger-line text-xs text-danger flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 text-danger shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Row 1: Overall Compact KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-3.5">
        <button
          type="button"
          onClick={() => triggerDrill({})}
          className="wb-glass-kpi wb-glass-kpi-brand text-left flex flex-col justify-between gap-2 group outline-none focus-visible:shadow-[var(--wb-focus)]"
        >
          <div className="flex items-center justify-between gap-2 w-full">
            <span className="wb-meta">
              {dedupByContract ? '已验证总合同' : '总验证流水'}
            </span>
            <span className="wb-badge wb-badge-brand wb-num inline-flex items-center gap-0.5">
              <span>下钻全部</span>
              <ArrowUpRight className="w-3 h-3" />
            </span>
          </div>
          <div className="wb-kpi-value">
            {overall.totalCount}
            <span className="wb-meta font-normal ml-1">{scopeUnit}</span>
          </div>
          <div className="wb-meta text-[12px] flex items-center justify-between">
            <span>手工 {manualTrack.totalCount}</span>
            <span>·</span>
            <span>批量 {batchTrack.totalCount}</span>
          </div>
        </button>

        <button
          type="button"
          onClick={() => triggerDrill({ severityTier: 'PASS' })}
          className="wb-glass-kpi wb-glass-kpi-success text-left flex flex-col justify-between gap-2 group outline-none focus-visible:shadow-[var(--wb-focus)]"
        >
          <div className="flex items-center justify-between gap-2 w-full">
            <span className="wb-meta">综合验收通过率</span>
            <span className="wb-badge wb-badge-success wb-num inline-flex items-center gap-0.5">
              <CheckCircle2 className="w-3 h-3" />
              <span>通过 {overall.passCount}</span>
            </span>
          </div>
          <div className="wb-kpi-value text-success">
            {formatRate(overall.totalCount, overall.passRate)}
          </div>
          <div className="wb-meta text-[12px] flex items-center justify-between">
            <span>手工 {formatRate(manualTrack.totalCount, manualTrack.passRate)}</span>
            <span>·</span>
            <span>批量 {formatRate(batchTrack.totalCount, batchTrack.passRate)}</span>
          </div>
        </button>

        <button
          type="button"
          onClick={() => triggerDrill({ severityTier: 'BLOCKER' })}
          className="wb-glass-kpi wb-glass-kpi-danger text-left flex flex-col justify-between gap-2 group outline-none focus-visible:shadow-[var(--wb-focus)]"
        >
          <div className="flex items-center justify-between gap-2 w-full">
            <span className="wb-meta">严禁上线 (致命)</span>
            <span className="wb-badge wb-badge-danger wb-num inline-flex items-center gap-0.5">
              <XCircle className="w-3 h-3" />
              <span>{overall.defectItems?.blocker ?? 0} 项阻断</span>
            </span>
          </div>
          <div className="wb-kpi-value text-danger">
            {overall.blockerCount}
            <span className="wb-meta font-normal ml-1">{scopeUnit}</span>
          </div>
          <div className="wb-meta text-[12px] flex items-center justify-between">
            <span>手工 {manualTrack.blockerCount}</span>
            <span>·</span>
            <span>批量 {batchTrack.blockerCount}</span>
          </div>
        </button>

        <div className="wb-glass-kpi wb-glass-kpi-warning flex flex-col justify-between gap-2">
          <div className="flex items-center justify-between gap-2 w-full">
            <span className="wb-meta">严重 / 轻微缺陷</span>
            <span className="wb-badge wb-badge-warning wb-num">
              待复测 {overall.pendingRetestCount}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 pt-0.5">
            <button
              type="button"
              onClick={() => triggerDrill({ severityTier: 'MAJOR' })}
              className="text-left rounded-md bg-surface-0/70 hover:bg-warning-soft/70 border border-border-subtle px-2.5 py-1.5 transition-colors outline-none focus-visible:shadow-[var(--wb-focus)]"
              title="点击下钻严重缺陷合同"
            >
              <span className="wb-meta block text-[11px]">严重</span>
              <span className="wb-data text-[16px] font-semibold text-warning">
                {overall.majorCount} {scopeUnit}
              </span>
            </button>
            <button
              type="button"
              onClick={() => triggerDrill({ severityTier: 'MINOR' })}
              className="text-left rounded-md bg-surface-0/70 hover:bg-brand-50/70 border border-border-subtle px-2.5 py-1.5 transition-colors outline-none focus-visible:shadow-[var(--wb-focus)]"
              title="点击下钻轻微缺陷合同"
            >
              <span className="wb-meta block text-[11px]">轻微</span>
              <span className="wb-data text-[16px] font-semibold text-ink-900">
                {overall.minorCount} {scopeUnit}
              </span>
            </button>
          </div>
          <div className="wb-meta text-[12px]">
            点击「严重」或「轻微」分别下钻清单
          </div>
        </div>
      </div>

      {/* Row 2: Left Manual Track vs Right Batch S3 Track */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        {renderTrackCard(
          'MANUAL',
          '手工上传轨道',
          '工作台双屏比对确认后归档记录（source = MANUAL）',
          <Upload className="w-4 h-4 text-brand-600 shrink-0" />,
          manualTrack
        )}
        {renderTrackCard(
          'BATCH_S3',
          '批量 S3 轨道',
          '青云对象存储 / 本地旧件自动配对跑批记录（source = BATCH_S3）',
          <FolderSync className="w-4 h-4 text-brand-600 shrink-0" />,
          batchTrack
        )}
      </div>

      {/* Row 3: Top 8 Defect Fields (Left) + Daily Trends & Batch Job Summary (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-[1.15fr_1fr] gap-4 items-stretch">
        {/* Top 8 Defect Fields Ranking */}
        <section
          aria-label="高频缺陷字段排行 Top 8"
          className="wb-glass-card p-4 sm:p-5 flex flex-col justify-between gap-3.5"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="wb-card-title text-ink-900 flex items-center gap-1.5">
                <ShieldAlert className="w-4 h-4 text-brand-600" />
                <span>高频缺陷字段排行（Top 8 · 分轨分布）</span>
              </h3>
              <p className="wb-meta mt-0.5">
                统计未豁免差异命中频次最高的 8 个字段；点击字段或轨道计数直接筛选「偏差清单」。
              </p>
            </div>
            <div className="flex items-center gap-3 text-[12px] text-ink-600">
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2 rounded-[2px] bg-brand-600" />
                <span>手工轨道</span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2 rounded-[2px] bg-warning" />
                <span>批量 S3</span>
              </span>
            </div>
          </div>

          {topDefects.length === 0 ? (
            <div className="flex-1 min-h-[190px] flex flex-col items-center justify-center rounded-lg border border-dashed border-border-strong bg-surface-1/50 px-4 py-8 text-center gap-1.5">
              <Layers className="w-5 h-5 text-ink-400" />
              <span className="wb-meta font-medium text-ink-700">
                当前统计范围暂无未豁免缺陷字段记录（0 项）
              </span>
              <span className="wb-meta text-[12px]">
                当归档记录检出核心字段或版式差异后，此处自动生成手工与批量分轨排行。
              </span>
            </div>
          ) : (
            <div className="space-y-2.5">
              {topDefects.map((item, idx) => {
                const manualWidth = Math.round((item.manualCount / maxDefectCount) * 100);
                const batchWidth = Math.round((item.batchCount / maxDefectCount) * 100);
                return (
                  <div
                    key={item.fieldLabel}
                    className="rounded-lg border border-border-subtle/85 bg-surface-0/65 px-3 py-2.5 space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          triggerDrill({
                            fieldLabel: item.fieldLabel,
                          })
                        }
                        className="group inline-flex items-center gap-2 text-left outline-none focus-visible:shadow-[var(--wb-focus)] rounded"
                        title={`点击在偏差清单中筛选字段：${item.fieldLabel}`}
                      >
                        <span className="wb-eyebrow text-ink-400">
                          {String(idx + 1).padStart(2, '0')}
                        </span>
                        <span className="text-[13px] font-semibold text-ink-900 group-hover:text-brand-600 transition-colors">
                          {item.fieldLabel}
                        </span>
                        {item.fieldKey && item.fieldKey !== item.fieldLabel && (
                          <span className="wb-code text-[11px] text-ink-500">
                            {item.fieldKey}
                          </span>
                        )}
                        <span
                          className={`wb-badge text-[11px] ${
                            item.severity === 'blocker'
                              ? 'wb-badge-danger'
                              : item.severity === 'major'
                                ? 'wb-badge-warning'
                                : ''
                          }`}
                        >
                          {item.severity === 'blocker'
                            ? '致命'
                            : item.severity === 'major'
                              ? '严重'
                              : '轻微'}
                        </span>
                      </button>

                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            triggerDrill({
                              source: 'MANUAL',
                              fieldLabel: item.fieldLabel,
                            })
                          }
                          className="wb-chip wb-num h-6 px-2 text-[11px]"
                          title={`筛选手工轨道中的「${item.fieldLabel}」缺陷`}
                        >
                          <span>手工</span>
                          <strong className="text-brand-700">{item.manualCount}</strong>
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            triggerDrill({
                              source: 'BATCH_S3',
                              fieldLabel: item.fieldLabel,
                            })
                          }
                          className="wb-chip wb-num h-6 px-2 text-[11px]"
                          title={`筛选批量 S3 轨道中的「${item.fieldLabel}」缺陷`}
                        >
                          <span>批量</span>
                          <strong className="text-warning">{item.batchCount}</strong>
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            triggerDrill({
                              fieldLabel: item.fieldLabel,
                            })
                          }
                          className="wb-badge wb-badge-brand wb-num cursor-pointer"
                          title={`筛选全部「${item.fieldLabel}」缺陷`}
                        >
                          共 {item.totalCount} {scopeUnit}
                        </button>
                      </div>
                    </div>

                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-3/90 flex">
                      {item.manualCount > 0 && (
                        <div
                          className="h-full bg-brand-600 transition-all duration-300"
                          style={{ width: `${Math.max(4, manualWidth)}%` }}
                        />
                      )}
                      {item.batchCount > 0 && (
                        <div
                          className="h-full bg-warning transition-all duration-300"
                          style={{ width: `${Math.max(4, batchWidth)}%` }}
                        />
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Right Column: Daily Trends + Batch Jobs & Pairing Summary */}
        <div className="flex flex-col justify-between gap-4">
          <div className="space-y-2">
            <StudioDualTrendChart
              title="每日手工 vs 批量验收通过率趋势 (%)"
              subtitle="按日期对比双轨道每日通过率变化，底部标注每日新增致命阻断合同数"
              primaryLabel="手工通过率%"
              primaryValues={trends.map((t) => t.manualPassRate)}
              primaryTone="brand"
              secondaryLabel="批量通过率%"
              secondaryValues={trends.map((t) => t.batchPassRate)}
              secondaryTone="success"
              labels={trends.map((t) => t.date)}
              emptyText="当前时间范围暂无按日验收趋势数据（0 条记录）。"
            />
            {trends.length > 0 && (
              <div className="wb-glass-well px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[12px]">
                <span className="wb-meta font-medium text-ink-700">
                  每日新增致命缺陷分布：
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {trends.slice(-6).map((pt) => (
                    <button
                      key={pt.date}
                      type="button"
                      onClick={() =>
                        triggerDrill({
                          severityTier: 'BLOCKER',
                        })
                      }
                      className={`wb-chip wb-num h-6 px-2 text-[11px] ${
                        pt.newBlockerCount > 0 ? 'text-danger font-semibold' : 'text-ink-500'
                      }`}
                      title={`${pt.date}：手工 ${pt.manualPass}/${pt.manualTotal} (${pt.manualPassRate}%)，批量 ${pt.batchPass}/${pt.batchTotal} (${pt.batchPassRate}%)，新增致命 ${pt.newBlockerCount}`}
                    >
                      <span>{pt.date.slice(5)}</span>
                      <span>致命 {pt.newBlockerCount}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Batch Jobs & Pairing Self-Healing Summary */}
          <section
            aria-label="批次任务与合同配对汇总"
            className="wb-glass-card p-4 sm:p-5 space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="wb-card-title text-ink-900 flex items-center gap-1.5">
                  <Clock className="w-4 h-4 text-brand-600" />
                  <span>批量任务与新旧配对汇总（batch_jobs）</span>
                </h3>
                <p className="wb-meta mt-0.5">
                  统计服务端跑批任务状态、合同配对成功数与缺单跳过待补齐状态
                </p>
              </div>
              {onGoToBatchJobs && (
                <button
                  type="button"
                  onClick={onGoToBatchJobs}
                  className="wb-btn-ghost h-7 px-2.5 text-[12px] text-brand-700 inline-flex items-center gap-1"
                >
                  <span>管理批量任务</span>
                  <ArrowUpRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <div className="wb-glass-well px-3 py-2">
                <span className="wb-meta block text-[11px]">任务总数</span>
                <span className="wb-data text-[16px] font-semibold text-ink-900">
                  {batchSummary.totalJobs}
                </span>
              </div>
              <div className="wb-glass-well px-3 py-2">
                <span className="wb-meta block text-[11px]">已完成任务</span>
                <span className="wb-data text-[16px] font-semibold text-success">
                  {batchSummary.completedJobs}
                </span>
              </div>
              <div className="wb-glass-well px-3 py-2">
                <span className="wb-meta block text-[11px]">中断待续跑</span>
                <span
                  className={`wb-data text-[16px] font-semibold ${
                    batchSummary.interruptedJobs > 0 ? 'text-warning' : 'text-ink-900'
                  }`}
                >
                  {batchSummary.interruptedJobs}
                </span>
              </div>
              <div className="wb-glass-well px-3 py-2">
                <span className="wb-meta block text-[11px]">失败任务</span>
                <span
                  className={`wb-data text-[16px] font-semibold ${
                    batchSummary.failedJobs > 0 ? 'text-danger' : 'text-ink-900'
                  }`}
                >
                  {batchSummary.failedJobs}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => triggerDrill({ source: 'BATCH_S3' })}
                className="wb-glass-well px-3.5 py-2.5 text-left flex items-center justify-between gap-2 hover:bg-brand-50/60 transition-colors outline-none focus-visible:shadow-[var(--wb-focus)]"
              >
                <div>
                  <span className="wb-meta block text-[11px]">合同配对并验证成功</span>
                  <span className="wb-data text-[17px] font-semibold text-success">
                    {batchSummary.pairedSuccessItems} 份
                  </span>
                </div>
                <span className="wb-badge wb-badge-success wb-num">
                  已重配 {batchSummary.repairedItems}
                </span>
              </button>

              <div className="wb-glass-well px-3.5 py-2.5 flex items-center justify-between gap-2">
                <div>
                  <span className="wb-meta block text-[11px]">缺单跳过 (SKIPPED)</span>
                  <span
                    className={`wb-data text-[17px] font-semibold ${
                      batchSummary.skippedUnpairedItems > 0 ? 'text-warning' : 'text-ink-900'
                    }`}
                  >
                    {batchSummary.skippedUnpairedItems} 份
                  </span>
                </div>
                <span className="wb-badge wb-badge-warning wb-num">
                  待配对 {batchSummary.waitingPairItems}
                </span>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
