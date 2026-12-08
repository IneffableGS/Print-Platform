import React, { useEffect, useMemo, useState } from 'react';
import {
  ChevronDown,
  Clock,
  Download,
  Eye,
  EyeOff,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AiTraceBundle,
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
import { AiTraceModal, AiTraceViewer } from './AiTraceViewer';
import { CtaArrowButton, GlassRadioGroup } from './DesignPrimitives';

// ============================================================================
// 1. VerificationRecordsPanel (/verification-records, /analytics, /contracts)
// ============================================================================
export function VerificationRecordsPanel({
  initialTab = 'ledger',
  expandAnalyticsDefault = false,
  onNavigate,
  onOpenAudit,
}: {
  initialTab?: 'ledger' | 'archive';
  expandAnalyticsDefault?: boolean;
  onNavigate: (path: string) => void;
  onOpenAudit: () => void;
}) {
  const [records, setRecords] = useState<VerificationRecordItem[]>([]);
  const [trashCount, setTrashCount] = useState(0);
  const [showTrash, setShowTrash] = useState(false);
  const [viewTab, setViewTab] = useState<'ledger' | 'archive'>(initialTab);
  const [dedupMode, setDedupMode] = useState<'latest' | 'all'>('latest');
  const [timeWindow, setTimeWindow] = useState<'7d' | '30d' | 'all'>('30d');
  const [deepOpen, setDeepOpen] = useState(expandAnalyticsDefault);
  const [query, setQuery] = useState('');
  const [sourceFilter, setSourceFilter] = useState('ALL');
  const [verdictFilter, setVerdictFilter] = useState('ALL');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [detailRecord, setDetailRecord] = useState<VerificationRecordItem | null>(null);
  const [detailTab, setDetailTab] = useState<'diffs' | 'ai'>('diffs');
  const [recordAiBundle, setRecordAiBundle] = useState<AiTraceBundle | null>(null);
  const [recordAiLoading, setRecordAiLoading] = useState(false);
  const [recordAiError, setRecordAiError] = useState('');
  const [loading, setLoading] = useState(false);

  const loadRecordAiTrace = async (recordId: string) => {
    setRecordAiLoading(true);
    setRecordAiError('');
    try {
      const data = await api.getRecordAiTrace(recordId);
      setRecordAiBundle(data);
    } catch (err) {
      setRecordAiError(err instanceof Error ? err.message : '加载 AI 基座返回失败');
    } finally {
      setRecordAiLoading(false);
    }
  };

  const openDetailRecord = (rec: VerificationRecordItem) => {
    setDetailRecord(rec);
    setDetailTab('diffs');
    setRecordAiBundle(null);
    setRecordAiError('');
  };

  const loadData = async () => {
    setLoading(true);
    try {
      const res = await api.listRecords(showTrash);
      setRecords(res.records || []);
      setTrashCount(res.trashCount || 0);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [showTrash]);

  const scopedRecords = useMemo(() => {
    const now = Date.now();
    const filtered = records.filter((r) => {
      if (timeWindow === '7d' && now - new Date(r.createdAt).getTime() > 7 * 86400_000) return false;
      if (timeWindow === '30d' && now - new Date(r.createdAt).getTime() > 30 * 86400_000) return false;
      if (sourceFilter !== 'ALL' && r.source !== sourceFilter) return false;
      if (verdictFilter !== 'ALL' && r.verdict !== verdictFilter) return false;
      if (query.trim()) {
        const q = query.trim().toLowerCase();
        return (
          r.docKey.toLowerCase().includes(q) ||
          r.oldFileName.toLowerCase().includes(q) ||
          r.newFileName.toLowerCase().includes(q) ||
          r.operator.toLowerCase().includes(q)
        );
      }
      return true;
    });

    if (dedupMode === 'latest') {
      const map = new Map<string, VerificationRecordItem>();
      for (const r of filtered) {
        if (!map.has(r.docKey)) map.set(r.docKey, r);
      }
      return Array.from(map.values());
    }
    return filtered;
  }, [records, dedupMode, timeWindow, sourceFilter, verdictFilter, query]);

  const stats = useMemo(() => {
    const total = scopedRecords.length;
    const passed = scopedRecords.filter((r) => r.verdict === 'PASS').length;
    const manual = scopedRecords.filter((r) => r.source === 'MANUAL');
    const batch = scopedRecords.filter((r) => r.source === 'BATCH_S3');
    const critical = scopedRecords.reduce((s, r) => s + r.criticalCount, 0);
    const major = scopedRecords.reduce((s, r) => s + r.majorCount, 0);
    const minor = scopedRecords.reduce((s, r) => s + r.minorCount, 0);
    return {
      total,
      passed,
      passRate: total > 0 ? Math.round((passed / total) * 1000) / 10 : 0,
      manualTotal: manual.length,
      manualRate:
        manual.length > 0
          ? Math.round((manual.filter((r) => r.verdict === 'PASS').length / manual.length) * 1000) / 10
          : 0,
      batchTotal: batch.length,
      batchRate:
        batch.length > 0
          ? Math.round((batch.filter((r) => r.verdict === 'PASS').length / batch.length) * 1000) / 10
          : 0,
      critical,
      major,
      minor,
    };
  }, [scopedRecords]);

  const exportOfflineHtml = (items: VerificationRecordItem[]) => {
    const rows = items
      .map(
        (r) =>
          `<tr><td>${r.docKey}</td><td>${r.oldFileName}</td><td>${r.newFileName}</td><td>${r.verdict}</td><td>${r.diffCount}</td><td>${r.operator}</td><td>${new Date(r.createdAt).toLocaleString('zh-CN')}</td></tr>`
      )
      .join('');
    const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>验收台账离线报告</title><style>body{font-family:sans-serif;padding:24px;color:#0b1220}table{border-collapse:collapse;width:100%}th,td{border:1px solid #d5e0ef;padding:8px 12px;text-align:left;font-size:13px}th{background:#f1f5fb}</style></head><body><h1>瑞智核芯 • 通用文档比对验收台账报告</h1><table><thead><tr><th>文档标识</th><th>基准文档</th><th>目标文档</th><th>裁定</th><th>差异数</th><th>复核人</th><th>归档时间</th></tr></thead><tbody>${rows}</tbody></table></body></html>`;
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `verification-report-${new Date().toISOString().slice(0, 10)}.html`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-8 sm:space-y-9">
      {/* Module 1: Header & Unified Scope Bar */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="wb-title m-0">验收台账</h2>
            <p className="wb-meta m-0 mt-1">手工上传与批量任务双轨归一核算、历史演化追踪与离线报告导出</p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <button type="button" onClick={onOpenAudit} className="wb-btn-secondary">
              <Clock className="w-4 h-4 text-brand-600" />
              <span>操作审计</span>
            </button>
            <button type="button" onClick={loadData} className="wb-btn-secondary">
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              <span>刷新</span>
            </button>
            <button type="button" onClick={() => onNavigate('/')} className="wb-btn-primary">
              <Plus className="w-4 h-4" />
              <span>前往双版比对</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <GlassRadioGroup
            ariaLabel="口径切换"
            value={dedupMode}
            onChange={setDedupMode}
            options={[
              { value: 'latest', label: '最新文档口径（去重）' },
              { value: 'all', label: '全部流水' },
            ]}
          />
          <GlassRadioGroup
            ariaLabel="时间窗口"
            value={timeWindow}
            onChange={setTimeWindow}
            options={[
              { value: '7d', label: '近 7 天' },
              { value: '30d', label: '近 30 天' },
              { value: 'all', label: '全部' },
            ]}
          />
        </div>
      </section>

      {/* Module 2: 4-cell KPI Band */}
      <section className="glass-panel">
        <div className="wb-hairline-grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">已归档文档总数</div>
            <div className="wb-kpi-value mt-1.5">{stats.total}</div>
            <div className="wb-meta text-[12.5px] mt-1">含手工与批量双轨归档</div>
          </div>

          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">整体一致通过率</div>
            <div className="wb-kpi-value mt-1.5 text-success">{stats.passRate}%</div>
            <div className="wb-meta text-[12.5px] mt-1">
              一致 {stats.passed} / {stats.total}
            </div>
          </div>

          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">致命差异累计</div>
            <div className={`wb-kpi-value mt-1.5 ${stats.critical > 0 ? 'text-danger' : ''}`}>
              {stats.critical}
            </div>
            <div className="wb-meta text-[12.5px] mt-1">关键数值 / 缺页 / 核心字段</div>
          </div>

          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">严重 / 轻微缺陷</div>
            <div className="mt-1.5 flex items-baseline gap-4">
              <div>
                <span className={`wb-kpi-value ${stats.major > 0 ? 'text-danger' : ''}`}>{stats.major}</span>
                <span className="wb-meta text-[12.5px] ml-1.5">严重</span>
              </div>
              <span className="h-5 w-px bg-border-strong" />
              <div>
                <span className="wb-kpi-value">{stats.minor}</span>
                <span className="wb-meta text-[12.5px] ml-1.5">轻微</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Module 3: Dual-Track Health Bar + Collapsible Deep Analytics */}
      <section className="glass-panel p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 flex-1 min-w-[260px]">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[13.5px]">
                <span className="font-medium text-ink-900">手工上传轨道（MANUAL）</span>
                <span className="wb-num">
                  {stats.manualRate}%（{stats.manualTotal} 份）
                </span>
              </div>
              <div className="h-2 bg-surface-3 w-full">
                <div
                  className="h-full bg-brand-600 transition-all"
                  style={{ width: stats.manualTotal > 0 ? `${stats.manualRate}%` : '0%' }}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[13.5px]">
                <span className="font-medium text-ink-900">批量任务轨道（BATCH_S3）</span>
                <span className="wb-num">
                  {stats.batchRate}%（{stats.batchTotal} 份）
                </span>
              </div>
              <div className="h-2 bg-surface-3 w-full">
                <div
                  className="h-full bg-brand-600 transition-all"
                  style={{ width: stats.batchTotal > 0 ? `${stats.batchRate}%` : '0%' }}
                />
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <button type="button" onClick={() => onNavigate('/batch-jobs')} className="wb-btn-secondary">
              前往批量任务
            </button>
            <button
              type="button"
              onClick={() => setDeepOpen((o) => !o)}
              className={`wb-btn-secondary ${deepOpen ? 'is-active' : ''}`}
            >
              <span>{deepOpen ? '收起深度分析' : '展开深度分析'}</span>
              <ChevronDown className={`w-4 h-4 transition-transform ${deepOpen ? 'rotate-180' : ''}`} />
            </button>
          </div>
        </div>

        {deepOpen && (
          <div className="pt-4 border-t border-border-subtle grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="wb-glass-well p-4 space-y-1.5">
              <div className="wb-card-title text-[14.5px]">终验引擎覆盖分布</div>
              <p className="wb-meta m-0 text-[13px]">
                当前窗口全部记录均由 Engine v3.0 确定性核验引擎产出（Fail-Closed 策略已启用）。
              </p>
            </div>
            <div className="wb-glass-well p-4 space-y-1.5">
              <div className="wb-card-title text-[14.5px]">复核追踪建议</div>
              <p className="wb-meta m-0 text-[13px]">
                点击下方任意台账行可查看差异快照、导出离线 HTML 报告或移入/恢复回收站。
              </p>
            </div>
          </div>
        )}
      </section>

      {/* Module 4: Main Ledger / Archive Workspace */}
      <section className="glass-panel">
        <div className="px-6 py-4 border-b border-border-subtle flex flex-wrap items-center justify-between gap-3">
          <GlassRadioGroup
            ariaLabel="主工作区视图"
            value={viewTab}
            onChange={setViewTab}
            options={[
              { value: 'ledger', label: '核验明细' },
              { value: 'archive', label: '归档文件' },
            ]}
          />

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowTrash(false)}
              className={`wb-btn-secondary h-8 px-3 text-[13px] ${!showTrash ? 'is-active' : ''}`}
            >
              正常台账
            </button>
            <button
              type="button"
              onClick={() => setShowTrash(true)}
              className={`wb-btn-secondary h-8 px-3 text-[13px] ${showTrash ? 'is-active' : ''}`}
            >
              回收站 ({trashCount})
            </button>
          </div>
        </div>

        <div className="px-6 py-3.5 border-b border-border-subtle flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5 flex-1">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜索文档标识、文件名或复核人"
              className="wb-input h-9 w-60"
            />
            <select
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="wb-input h-9 text-[13px]"
            >
              <option value="ALL">来源：全部</option>
              <option value="MANUAL">来源：手工上传</option>
              <option value="BATCH_S3">来源：批量任务</option>
            </select>
            <select
              value={verdictFilter}
              onChange={(e) => setVerdictFilter(e.target.value)}
              className="wb-input h-9 text-[13px]"
            >
              <option value="ALL">裁定：全部</option>
              <option value="PASS">裁定：一致</option>
              <option value="FAIL">裁定：不一致</option>
              <option value="REVIEW_REQUIRED">裁定：需复核</option>
            </select>
          </div>

          <button
            type="button"
            disabled={selectedIds.length === 0}
            onClick={() => exportOfflineHtml(scopedRecords.filter((r) => selectedIds.includes(r.id)))}
            className="wb-btn-secondary h-9"
          >
            <Download className="w-4 h-4" />
            <span>导出清单 ({selectedIds.length})</span>
          </button>
        </div>

        <div className="overflow-x-auto">
          {scopedRecords.length === 0 ? (
            <div className="py-14 text-center wb-meta">
              {showTrash
                ? '回收站暂无软删除记录'
                : '当前口径下暂无验收记录，可在「对比验证」页完成双版核对后归档。'}
            </div>
          ) : (
            <table className="w-full border-collapse text-left text-[14px]">
              <thead>
                <tr className="bg-surface-2/80 border-b border-border-strong text-[13px] text-ink-600">
                  <th className="py-3 px-4 w-10">
                    <input
                      type="checkbox"
                      checked={selectedIds.length > 0 && selectedIds.length === scopedRecords.length}
                      onChange={(e) =>
                        setSelectedIds(e.target.checked ? scopedRecords.map((r) => r.id) : [])
                      }
                      className="accent-brand-600"
                    />
                  </th>
                  <th className="py-3 px-4 font-semibold">文档标识</th>
                  <th className="py-3 px-4 font-semibold">
                    {viewTab === 'archive' ? '基准文档 / 目标文档文件' : '基准与目标摘要'}
                  </th>
                  <th className="py-3 px-4 font-semibold">裁定</th>
                  <th className="py-3 px-4 font-semibold">差异数</th>
                  <th className="py-3 px-4 font-semibold">复核人 / 时间</th>
                  <th className="py-3 px-4 font-semibold text-right">操作</th>
                </tr>
              </thead>
              <tbody>
                {scopedRecords.map((rec) => (
                  <tr
                    key={rec.id}
                    onClick={() => openDetailRecord(rec)}
                    className="border-b border-border-subtle hover:bg-brand-50/35 cursor-pointer"
                  >
                    <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(rec.id)}
                        onChange={(e) =>
                          setSelectedIds((prev) =>
                            e.target.checked ? [...prev, rec.id] : prev.filter((id) => id !== rec.id)
                          )
                        }
                        className="accent-brand-600"
                      />
                    </td>
                    <td className="py-3.5 px-4">
                      <div className="font-medium text-ink-900 wb-data">{rec.docKey}</div>
                      <div className="wb-mono text-[12px] text-ink-400">
                        {rec.source} · 第 {rec.round} 轮
                      </div>
                    </td>
                    <td className="py-3.5 px-4 text-[13px]">
                      <div className="text-ink-800 truncate max-w-[300px]">基准：{rec.oldFileName}</div>
                      <div className="text-ink-600 truncate max-w-[300px]">目标：{rec.newFileName}</div>
                    </td>
                    <td className="py-3.5 px-4">
                      <span
                        className={`wb-badge ${
                          rec.verdict === 'PASS' ? 'wb-badge-success' : 'wb-badge-danger'
                        }`}
                      >
                        {rec.verdict === 'PASS'
                          ? '一致'
                          : rec.verdict === 'FAIL'
                            ? '不一致'
                            : rec.verdict === 'REVIEW_REQUIRED'
                              ? '需复核'
                              : '无法判定'}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 wb-num">{rec.diffCount}</td>
                    <td className="py-3.5 px-4 text-[13px]">
                      <div className="text-ink-900">{rec.operator}</div>
                      <div className="wb-mono text-[12px] text-ink-400">
                        {new Date(rec.createdAt).toLocaleString('zh-CN')}
                      </div>
                    </td>
                    <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      {showTrash ? (
                        <button
                          type="button"
                          onClick={async () => {
                            await api.restoreRecord(rec.id);
                            loadData();
                          }}
                          className="wb-btn-secondary h-8 px-2.5 text-[12.5px]"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          <span>恢复</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={async () => {
                            await api.deleteRecord(rec.id);
                            loadData();
                          }}
                          className="wb-btn-secondary h-8 px-2.5 text-[12.5px] text-danger"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>删除</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {/* Record Detail Modal */}
      {detailRecord && (
        <div className="fixed inset-0 z-50 wb-glass-backdrop flex items-center justify-center p-4">
          <div className="wb-glass-modal w-full max-w-3xl max-h-[86vh] flex flex-col">
            <div className="px-6 py-4 border-b border-border-subtle flex items-center justify-between gap-4">
              <div className="min-w-0">
                <h3 className="wb-subtitle m-0 truncate">{detailRecord.docKey}</h3>
                <p className="wb-meta m-0 text-[13px] truncate">
                  {detailRecord.oldFileName} vs {detailRecord.newFileName}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetailRecord(null)}
                className="wb-btn-secondary h-8 w-8 p-0 shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="px-6 py-3 border-b border-border-subtle flex items-center justify-between gap-3">
              <GlassRadioGroup
                ariaLabel="台账详情视图"
                value={detailTab}
                onChange={(next) => {
                  setDetailTab(next);
                  if (next === 'ai' && !recordAiBundle && !recordAiLoading) {
                    loadRecordAiTrace(detailRecord.id);
                  }
                }}
                options={[
                  { value: 'diffs', label: '差异明细快照' },
                  { value: 'ai', label: 'AI 基座返回结果' },
                ]}
              />
              <span className="wb-mono text-[12px] text-ink-400">
                {detailRecord.source} · 第 {detailRecord.round} 轮
              </span>
            </div>

            <div className="flex-1 overflow-y-auto p-6 space-y-4">
              {detailTab === 'diffs' ? (
                <>
                  <div className="grid grid-cols-3 gap-3">
                    <div className="wb-glass-well p-3">
                      <div className="wb-meta text-[12px]">裁定</div>
                      <div className="font-semibold text-ink-900 mt-0.5">{detailRecord.verdict}</div>
                    </div>
                    <div className="wb-glass-well p-3">
                      <div className="wb-meta text-[12px]">差异条数</div>
                      <div className="wb-num text-ink-900 mt-0.5">{detailRecord.diffCount} 处</div>
                    </div>
                    <div className="wb-glass-well p-3">
                      <div className="wb-meta text-[12px]">核心一致率</div>
                      <div className="wb-num text-ink-900 mt-0.5">{detailRecord.coreConsistencyRate}%</div>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="wb-card-title text-[14.5px]">差异明细快照</div>
                    {detailRecord.diffs.length === 0 ? (
                      <div className="wb-meta text-[13.5px]">无差异记录</div>
                    ) : (
                      detailRecord.diffs.map((d) => (
                        <div key={d.id} className="wb-glass-well p-3 text-[13px] space-y-1">
                          <div className="font-medium text-ink-900">{d.title}</div>
                          <div className="text-ink-700">基准：{d.oldText}</div>
                          <div className="text-ink-700">目标：{d.newText}</div>
                        </div>
                      ))
                    )}
                  </div>
                </>
              ) : (
                <AiTraceViewer
                  bundle={recordAiBundle}
                  loading={recordAiLoading}
                  error={recordAiError}
                  onRefresh={() => loadRecordAiTrace(detailRecord.id)}
                />
              )}
            </div>

            <div className="px-6 py-4 border-t border-border-subtle flex items-center justify-between">
              <CtaArrowButton
                label="导出离线报告"
                onClick={() => exportOfflineHtml([detailRecord])}
              />
              <button
                type="button"
                onClick={() => setDetailRecord(null)}
                className="wb-btn-secondary"
              >
                关闭
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// 2. BatchJobsPanel (/batch-jobs)
// ============================================================================
function formatDurationZh(ms: number | null | undefined): string {
  if (ms == null || !Number.isFinite(ms)) return '—';
  const totalSec = Math.max(0, Math.round(ms / 1000));
  if (totalSec < 60) return `${totalSec} 秒`;
  const m = Math.floor(totalSec / 60);
  const s = totalSec % 60;
  return `${m} 分 ${s} 秒`;
}

function batchStatusMeta(status: BatchJob['status']): { label: string; cls: string } {
  switch (status) {
    case 'COMPLETED':
      return { label: '已完成', cls: 'wb-badge-success' };
    case 'RUNNING':
      return { label: '执行中', cls: 'wb-badge-brand' };
    case 'QUEUED':
      return { label: '排队中', cls: 'wb-badge-brand' };
    case 'PARTIAL_FAILED':
      return { label: '部分失败', cls: 'wb-badge-danger' };
    case 'FAILED':
      return { label: '失败', cls: 'wb-badge-danger' };
    case 'INTERRUPTED':
      return { label: '中断', cls: 'wb-badge-danger' };
    case 'CANCELLED':
      return { label: '已取消', cls: 'wb-badge-neutral' };
    default:
      return { label: status, cls: 'wb-badge-neutral' };
  }
}

function itemStatusMeta(status: BatchJobItem['status']): { label: string; cls: string } {
  switch (status) {
    case 'DONE':
      return { label: '已完成', cls: 'wb-badge-success' };
    case 'RUNNING':
      return { label: '处理中', cls: 'wb-badge-brand' };
    case 'QUEUED':
      return { label: '排队中', cls: 'wb-badge-neutral' };
    case 'WAITING_PAIR':
      return { label: '待配对', cls: 'wb-badge-danger' };
    case 'FAILED':
      return { label: '失败', cls: 'wb-badge-danger' };
    case 'INTERRUPTED':
      return { label: '中断', cls: 'wb-badge-danger' };
    case 'SKIPPED':
      return { label: '已跳过', cls: 'wb-badge-neutral' };
    default:
      return { label: status, cls: 'wb-badge-neutral' };
  }
}

export function BatchJobsPanel({ onNavigate }: { onNavigate: (path: string) => void }) {
  const [jobs, setJobs] = useState<BatchJob[]>([]);
  const [health, setHealth] = useState<BatchHealthData | null>(null);
  const [schedule, setSchedule] = useState<WorkbenchSettingsData['batchSchedule'] | null>(null);
  const [connCheck, setConnCheck] = useState<BatchConnectionsCheck | null>(null);
  const [checkingConn, setCheckingConn] = useState(false);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionJobId, setActionJobId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'RUNNING' | 'COMPLETED' | 'FAILED'>('ALL');
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [items, setItems] = useState<BatchJobItem[]>([]);
  const [findings, setFindings] = useState<BatchJobFinding[]>([]);
  const [events, setEvents] = useState<BatchJobEvent[]>([]);
  const [report, setReport] = useState<BatchReportData | null>(null);
  const [reportOpen, setReportOpen] = useState(false);
  const [itemSearch, setItemSearch] = useState('');
  const [itemStatusFilter, setItemStatusFilter] = useState<string>('ALL');
  const [onlyAnomalies, setOnlyAnomalies] = useState(false);
  const [prefixInput, setPrefixInput] = useState('');
  const [notice, setNotice] = useState<{ kind: 'error' | 'info'; text: string } | null>(null);
  const [aiModalItem, setAiModalItem] = useState<BatchJobItem | null>(null);
  const [aiModalBundle, setAiModalBundle] = useState<AiTraceBundle | null>(null);
  const [aiModalLoading, setAiModalLoading] = useState(false);
  const [aiModalError, setAiModalError] = useState('');

  const openBatchItemAiTrace = async (jobId: string, item: BatchJobItem) => {
    setAiModalItem(item);
    setAiModalBundle(null);
    setAiModalError('');
    setAiModalLoading(true);
    try {
      const bundle = await api.getBatchItemAiTrace(jobId, item.id);
      setAiModalBundle(bundle);
    } catch (err) {
      setAiModalError(err instanceof Error ? err.message : '加载该文档 AI 返回结果失败');
    } finally {
      setAiModalLoading(false);
    }
  };

  const loadJobs = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const [jobsRes, healthRes] = await Promise.all([
        api.listBatchJobs(50),
        api.getBatchHealth().catch(() => null),
      ]);
      const list = jobsRes.jobs || [];
      setJobs(list);
      setSchedule(jobsRes.schedule || null);
      setHealth(healthRes || jobsRes.health || null);
      setSelectedJobId((prev) => {
        if (prev && list.some((j) => j.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch (err) {
      if (!silent) {
        setNotice({ kind: 'error', text: err instanceof Error ? err.message : '加载批量任务失败' });
      }
    } finally {
      if (!silent) setLoading(false);
    }
  };

  const loadJobDetail = async (jobId: string) => {
    try {
      const [itemsRes, findingsRes, eventsRes] = await Promise.all([
        api.getBatchJobItems(jobId),
        api.getBatchJobFindings(jobId),
        api.getBatchJobEvents(jobId),
      ]);
      setItems(itemsRes.items || []);
      setFindings(findingsRes.findings || []);
      setEvents(eventsRes.events || []);
    } catch {
      // keep existing detail on transient refresh error
    }
  };

  useEffect(() => {
    loadJobs();
  }, []);

  useEffect(() => {
    if (!selectedJobId) {
      setItems([]);
      setFindings([]);
      setEvents([]);
      setReport(null);
      setReportOpen(false);
      return;
    }
    loadJobDetail(selectedJobId);
  }, [selectedJobId]);

  const hasActiveJob = useMemo(
    () => jobs.some((j) => j.status === 'QUEUED' || j.status === 'RUNNING'),
    [jobs]
  );

  useEffect(() => {
    if (!hasActiveJob) return;
    const timer = window.setInterval(() => {
      loadJobs(true);
      if (selectedJobId) {
        loadJobDetail(selectedJobId);
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [hasActiveJob, selectedJobId]);

  const handleCheckConnections = async () => {
    setCheckingConn(true);
    setNotice(null);
    try {
      const res = await api.checkBatchConnections(prefixInput.trim() || undefined);
      setConnCheck(res);
    } catch (err) {
      setNotice({ kind: 'error', text: err instanceof Error ? err.message : '连接自检失败' });
    } finally {
      setCheckingConn(false);
    }
  };

  const handleRunBatch = async () => {
    setNotice(null);
    setSubmitting(true);
    try {
      const res = await api.triggerBatchJob({
        prefix: prefixInput.trim() || undefined,
        async: true,
      });
      setSelectedJobId(res.job.id);
      setNotice({ kind: 'info', text: `已提交批量任务 ${res.job.id}（前缀：${res.job.s3Prefix}）` });
      await loadJobs(true);
      await loadJobDetail(res.job.id);
    } catch (err) {
      setNotice({ kind: 'error', text: err instanceof Error ? err.message : '无法创建批量任务' });
    } finally {
      setSubmitting(false);
    }
  };

  const handleResumeJob = async (jobId: string) => {
    setNotice(null);
    setActionJobId(jobId);
    try {
      const res = await api.resumeBatchJob(jobId, { async: true });
      setSelectedJobId(res.job.id);
      setNotice({ kind: 'info', text: `已对任务 ${jobId} 发起断点续跑` });
      await loadJobs(true);
      await loadJobDetail(jobId);
    } catch (err) {
      setNotice({ kind: 'error', text: err instanceof Error ? err.message : '断点续跑失败' });
    } finally {
      setActionJobId(null);
    }
  };

  const handleCancelJob = async (jobId: string) => {
    setNotice(null);
    setActionJobId(jobId);
    try {
      await api.cancelBatchJob(jobId);
      setNotice({ kind: 'info', text: `已向任务 ${jobId} 发送取消信号` });
      await loadJobs(true);
      await loadJobDetail(jobId);
    } catch (err) {
      setNotice({ kind: 'error', text: err instanceof Error ? err.message : '取消任务失败' });
    } finally {
      setActionJobId(null);
    }
  };

  const handleToggleReport = async (jobId: string) => {
    if (reportOpen && report?.jobId === jobId) {
      setReportOpen(false);
      return;
    }
    try {
      const res = await api.getBatchJobReport(jobId);
      setReport(res.report);
      setReportOpen(true);
    } catch (err) {
      setNotice({ kind: 'error', text: err instanceof Error ? err.message : '加载批量报告失败' });
    }
  };

  const exportReportJson = (rep: BatchReportData) => {
    const blob = new Blob([JSON.stringify(rep, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `batch-report-${rep.jobId}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const filteredJobs = useMemo(() => {
    return jobs.filter((job) => {
      if (statusFilter === 'RUNNING') return job.status === 'QUEUED' || job.status === 'RUNNING';
      if (statusFilter === 'COMPLETED') return job.status === 'COMPLETED';
      if (statusFilter === 'FAILED') {
        return ['FAILED', 'PARTIAL_FAILED', 'INTERRUPTED', 'CANCELLED'].includes(job.status);
      }
      return true;
    });
  }, [jobs, statusFilter]);

  const selectedJob = useMemo(
    () => jobs.find((j) => j.id === selectedJobId) || filteredJobs[0] || null,
    [jobs, filteredJobs, selectedJobId]
  );

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      if (onlyAnomalies && item.status === 'DONE' && item.verdict === 'PASS' && item.diffCount === 0) {
        return false;
      }
      if (itemStatusFilter !== 'ALL' && item.status !== itemStatusFilter) return false;
      if (itemSearch.trim()) {
        const q = itemSearch.trim().toLowerCase();
        return (
          item.policyNo.toLowerCase().includes(q) ||
          (item.oldSourceKey || '').toLowerCase().includes(q) ||
          (item.errorMessage || '').toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [items, onlyAnomalies, itemStatusFilter, itemSearch]);

  const canResumeJob = (job: BatchJob) =>
    ['FAILED', 'PARTIAL_FAILED', 'INTERRUPTED', 'CANCELLED'].includes(job.status);

  const canCancelJob = (job: BatchJob) => job.status === 'QUEUED' || job.status === 'RUNNING';

  const batchReady = Boolean(health?.batchReady);
  const runningJobsCount = jobs.filter((j) => j.status === 'QUEUED' || j.status === 'RUNNING').length;
  const waitingPairTotal = health?.waitingPairCount ?? jobs.reduce((s, j) => s + (j.waitingPairCount || 0), 0);

  return (
    <div className="space-y-8 sm:space-y-9">
      {/* Module 1: Header & Primary Actions */}
      <section className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="wb-title m-0">批量任务</h2>
          <p className="wb-meta m-0 mt-1">
            服务端独立子进程池隔离跑批，对青云对象存储及源 PDF 严格保持只读与有界超时保护
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleCheckConnections}
            disabled={checkingConn}
            className="wb-btn-secondary"
          >
            <span>{checkingConn ? '连接自检中…' : '连接自检'}</span>
          </button>
          <button type="button" onClick={() => loadJobs()} className="wb-btn-secondary">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            <span>刷新</span>
          </button>
          <button
            type="button"
            disabled={!batchReady || submitting}
            onClick={handleRunBatch}
            className="wb-btn-primary"
            title={batchReady ? '手动触发批量核验任务' : '数据源未就绪，请先完成服务端 S3 / 数据库配置'}
          >
            {submitting ? '正在提交…' : '立即执行跑批'}
          </button>
        </div>
      </section>

      {/* Module 2: 4-cell Hairline KPI Band */}
      <section className="glass-panel">
        <div className="wb-hairline-grid grid-cols-2 lg:grid-cols-4">
          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">累计批次</div>
            <div className="wb-kpi-value mt-1.5">{jobs.length}</div>
            <div className="wb-meta text-[12.5px] mt-1">
              模式：{(health?.pipelineMode || 'qingcloud_mysql').toUpperCase()}
            </div>
          </div>
          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">执行中批次</div>
            <div className="wb-kpi-value mt-1.5 text-brand-700">{runningJobsCount}</div>
            <div className="wb-meta text-[12.5px] mt-1">
              {hasActiveJob ? '3 秒自动轮询中' : '当前无活跃队列'}
            </div>
          </div>
          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">待补齐配对</div>
            <div className={`wb-kpi-value mt-1.5 ${waitingPairTotal > 0 ? 'text-danger' : ''}`}>
              {waitingPairTotal}
            </div>
            <div className="wb-meta text-[12.5px] mt-1">跨批次自动回补配对</div>
          </div>
          <div className="wb-hairline-cell">
            <div className="wb-meta text-[13px]">数据源就绪状态</div>
            <div className={`wb-kpi-value mt-1.5 text-[20px] ${batchReady ? 'text-success' : 'text-danger'}`}>
              {batchReady ? '已就绪' : '未就绪'}
            </div>
            <div className="wb-meta text-[12.5px] mt-1">
              S3 {health?.s3Configured ? '已接入' : '未配置'} · 连接超时 {health?.s3ConnectTimeoutSeconds ?? 10}s
            </div>
          </div>
        </div>
      </section>

      {/* Module 3: Schedule, Transport Guardrails & Connection Probe Well */}
      <section className="glass-panel p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="wb-card-title">定时调度与执行底座</span>
              <span className={`wb-badge ${schedule?.enabled ? 'wb-badge-success' : 'wb-badge-neutral'}`}>
                {schedule?.enabled ? `已启用 · 每日 ${schedule.dailyTime}` : '定时调度已暂停'}
              </span>
              <span className="wb-badge wb-badge-brand">
                S3 超时 {health?.s3ConnectTimeoutSeconds ?? 10}s / 读取 {health?.s3ReadTimeoutSeconds ?? 30}s · 重试{' '}
                {health?.s3MaxAttempts ?? 3} 次
              </span>
              {health?.s3BypassProxy && <span className="wb-badge wb-badge-neutral">已绕过系统代理</span>}
            </div>
            <p className="wb-meta m-0 text-[13.5px]">
              扫描根目录 <span className="wb-mono text-ink-800">{health?.s3QingcloudScanRoot || 'ppf/new/'}</span>
              {' · '}
              按槽位独立单 Worker 子进程池隔离运行，支持 0 明细扫描失败任务的断点续跑与青云本地缓存复用。
            </p>
          </div>
          <CtaArrowButton label="配置调度策略" onClick={() => onNavigate('/settings')} />
        </div>

        <div className="wb-glass-well p-4 flex flex-wrap items-center gap-3">
          <label htmlFor="batch-prefix-input" className="text-[13.5px] font-medium text-ink-800">
            自定义扫描前缀（可选）
          </label>
          <input
            id="batch-prefix-input"
            type="text"
            value={prefixInput}
            onChange={(e) => setPrefixInput(e.target.value)}
            placeholder={health?.s3QingcloudScanRoot || 'ppf/new/12/08/'}
            className="wb-input h-9 w-64 wb-mono"
          />
          <span className="wb-meta text-[12.5px]">留空时按当日日期自动拼接前缀</span>
        </div>

        {connCheck && (
          <div className="wb-glass-well p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[13.5px] font-semibold text-ink-900">连接自检结果</span>
                <span className={`wb-badge ${connCheck.ready ? 'wb-badge-success' : 'wb-badge-danger'}`}>
                  {connCheck.ready ? '全部连通' : '存在连接异常'}
                </span>
              </div>
              <span className="wb-mono text-[12px] text-ink-400">
                {new Date(connCheck.checkedAt).toLocaleString('zh-CN')}
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[13px]">
              <div className="border border-border-subtle bg-surface-0/70 p-3 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-ink-900">青云对象存储（S3）</span>
                  <span className={`wb-badge ${connCheck.s3.ok ? 'wb-badge-success' : 'wb-badge-danger'}`}>
                    {connCheck.s3.ok ? `正常 · ${connCheck.s3.latencyMs ?? 0}ms` : connCheck.s3.errorCode || '异常'}
                  </span>
                </div>
                {connCheck.s3.error && <div className="text-danger text-[12.5px] break-all">{connCheck.s3.error}</div>}
              </div>
              {connCheck.pubEmail && (
                <div className="border border-border-subtle bg-surface-0/70 p-3 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-ink-900">目标文档库（PUB_EMAIL_SEND）</span>
                    <span className={`wb-badge ${connCheck.pubEmail.ok ? 'wb-badge-success' : 'wb-badge-danger'}`}>
                      {connCheck.pubEmail.ok
                        ? `正常 · ${connCheck.pubEmail.latencyMs ?? 0}ms`
                        : connCheck.pubEmail.errorCode || '异常'}
                    </span>
                  </div>
                  {connCheck.pubEmail.error && (
                    <div className="text-danger text-[12.5px] break-all">{connCheck.pubEmail.error}</div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </section>

      {notice && (
        <div
          className={`glass-panel px-5 py-3 text-[13.5px] flex items-center justify-between gap-3 ${
            notice.kind === 'error' ? 'text-danger' : 'text-ink-900'
          }`}
        >
          <span className="break-all">{notice.text}</span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="wb-btn-secondary h-7 px-2 text-[12px]"
          >
            关闭
          </button>
        </div>
      )}

      {/* Module 4: Job Queue, Job Overview, Report & Item Details */}
      <section className="glass-panel p-6 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <GlassRadioGroup
            ariaLabel="批次状态筛选"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { value: 'ALL', label: '全部任务' },
              { value: 'RUNNING', label: '执行中' },
              { value: 'COMPLETED', label: '已完成' },
              { value: 'FAILED', label: '中断/失败' },
            ]}
          />
          <CtaArrowButton label="下钻验收台账" onClick={() => onNavigate('/verification-records')} />
        </div>

        {filteredJobs.length === 0 ? (
          <div className="wb-glass-well py-12 px-6 text-center space-y-1.5">
            <div className="text-[15px] font-medium text-ink-900">当前筛选条件下暂无批量跑批任务</div>
            <p className="wb-meta m-0">
              在服务端配置青云 S3 与目标文档数据源后，可通过定时调度或「立即执行跑批」触发任务。
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {filteredJobs.map((job) => {
              const meta = batchStatusMeta(job.status);
              const active = selectedJob?.id === job.id;
              return (
                <div
                  key={job.id}
                  onClick={() => setSelectedJobId(job.id)}
                  className={`wb-glass-well px-5 py-4 cursor-pointer transition-colors ${
                    active ? 'border-brand-600/50 bg-brand-50/40' : ''
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <span className="font-semibold text-ink-900 text-[15px]">{job.name}</span>
                        <span className={`wb-badge ${meta.cls}`}>{meta.label}</span>
                      </div>
                      <div className="wb-mono text-[12.5px] text-ink-600">
                        {job.id} · {new Date(job.createdAt).toLocaleString('zh-CN')} · 发起人 {job.actor} ·{' '}
                        {job.sourceType}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-4">
                      <div className="text-[13px] wb-num text-ink-700">
                        {job.progress}% · 共 {job.totalCount} · 成 {job.successCount} · 败 {job.failedCount} · 跳{' '}
                        {job.skippedCount} · 差 {job.diffTotal} · 耗时 {formatDurationZh(job.durationMs)}
                      </div>

                      <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                        {canCancelJob(job) && (
                          <button
                            type="button"
                            disabled={actionJobId === job.id}
                            onClick={() => handleCancelJob(job.id)}
                            className="wb-btn-secondary h-8 px-3 text-[12.5px] text-danger"
                          >
                            取消任务
                          </button>
                        )}
                        {canResumeJob(job) && (
                          <button
                            type="button"
                            disabled={actionJobId === job.id}
                            onClick={() => handleResumeJob(job.id)}
                            className="wb-btn-secondary h-8 px-3 text-[12.5px]"
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                            <span>断点续跑</span>
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Selected Job Overview */}
        {selectedJob && (
          <div className="pt-6 border-t border-border-strong space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h3 className="wb-subtitle m-0">任务概览</h3>
                <span className="font-semibold text-ink-900 text-[15px]">{selectedJob.name}</span>
                <span className={`wb-badge ${batchStatusMeta(selectedJob.status).cls}`}>
                  {batchStatusMeta(selectedJob.status).label}
                </span>
                <span className="wb-badge wb-badge-neutral">{selectedJob.sourceType}</span>
                <span className="wb-meta text-[13px]">发起人：{selectedJob.actor}</span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleToggleReport(selectedJob.id)}
                  className={`wb-btn-secondary h-9 text-[13px] ${reportOpen && report?.jobId === selectedJob.id ? 'is-active' : ''}`}
                >
                  批量报告 JSON
                </button>
                {canCancelJob(selectedJob) && (
                  <button
                    type="button"
                    disabled={actionJobId === selectedJob.id}
                    onClick={() => handleCancelJob(selectedJob.id)}
                    className="wb-btn-secondary h-9 text-[13px] text-danger"
                  >
                    取消任务
                  </button>
                )}
                {canResumeJob(selectedJob) && (
                  <button
                    type="button"
                    disabled={actionJobId === selectedJob.id}
                    onClick={() => handleResumeJob(selectedJob.id)}
                    className="wb-btn-primary h-9 text-[13px]"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>断点续跑</span>
                  </button>
                )}
              </div>
            </div>

            {/* 10-cell Hairline Metrics Grid */}
            <div className="wb-hairline-grid grid-cols-2 sm:grid-cols-5 border border-border-subtle">
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">合同总数</div>
                <div className="wb-kpi-value text-[20px] mt-1">{selectedJob.totalCount}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">成功</div>
                <div className="wb-kpi-value text-[20px] mt-1 text-success">{selectedJob.successCount}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">失败</div>
                <div className={`wb-kpi-value text-[20px] mt-1 ${selectedJob.failedCount > 0 ? 'text-danger' : ''}`}>
                  {selectedJob.failedCount}
                </div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">跳过</div>
                <div className="wb-kpi-value text-[20px] mt-1">{selectedJob.skippedCount}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">中断</div>
                <div className="wb-kpi-value text-[20px] mt-1">{selectedJob.interruptedCount}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">排队中</div>
                <div className="wb-kpi-value text-[20px] mt-1">{selectedJob.queuedCount}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">处理中</div>
                <div className="wb-kpi-value text-[20px] mt-1 text-brand-700">{selectedJob.runningCount}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">差异总数</div>
                <div className={`wb-kpi-value text-[20px] mt-1 ${selectedJob.diffTotal > 0 ? 'text-danger' : ''}`}>
                  {selectedJob.diffTotal}
                </div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">问题总数</div>
                <div className="wb-kpi-value text-[20px] mt-1">{selectedJob.findingTotal}</div>
              </div>
              <div className="wb-hairline-cell py-3.5 px-4">
                <div className="wb-meta text-[12.5px]">总体进度</div>
                <div className="wb-kpi-value text-[20px] mt-1">{selectedJob.progress}%</div>
              </div>
            </div>

            <div className="wb-mono text-[12.5px] text-ink-600 flex flex-wrap gap-x-5 gap-y-1">
              <span>任务 ID：{selectedJob.id}</span>
              <span>创建：{new Date(selectedJob.createdAt).toLocaleString('zh-CN')}</span>
              <span>开始：{selectedJob.startedAt ? new Date(selectedJob.startedAt).toLocaleString('zh-CN') : '—'}</span>
              <span>结束：{selectedJob.finishedAt ? new Date(selectedJob.finishedAt).toLocaleString('zh-CN') : '—'}</span>
              <span>耗时：{formatDurationZh(selectedJob.durationMs)}</span>
              <span>规则版本：{selectedJob.rulesVersion}</span>
              <span>扫描前缀：{selectedJob.s3Prefix}</span>
            </div>

            {selectedJob.errorSummary && (
              <div className="border border-danger-border bg-danger-soft px-4 py-3 text-[13.5px] text-danger break-all">
                <span className="font-semibold">
                  整体异常摘要{selectedJob.errorCode ? ` [${selectedJob.errorCode}]` : ''}：
                </span>
                {selectedJob.errorSummary}
              </div>
            )}

            {/* Collapsible Batch Report JSON Panel */}
            {reportOpen && report && report.jobId === selectedJob.id && (
              <div className="wb-glass-panel p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5 flex-wrap">
                    <span className="wb-card-title text-[15px]">批量处理报告（JSON）</span>
                    <span className="wb-badge wb-badge-brand">{report.coreOnlyPolicy}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => exportReportJson(report)}
                    className="wb-btn-secondary h-8 px-3 text-[12.5px]"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>导出报告 JSON</span>
                  </button>
                </div>

                <div className="wb-hairline-grid grid-cols-2 sm:grid-cols-4 border border-border-subtle">
                  <div className="wb-hairline-cell py-3 px-4">
                    <div className="wb-meta text-[12px]">核心一致率</div>
                    <div className="wb-kpi-value text-[20px] text-success mt-0.5">
                      {report.summary.coreConsistencyRate}%
                    </div>
                  </div>
                  <div className="wb-hairline-cell py-3 px-4">
                    <div className="wb-meta text-[12px]">一致保单</div>
                    <div className="wb-kpi-value text-[20px] mt-0.5">{report.summary.consistentCount}</div>
                  </div>
                  <div className="wb-hairline-cell py-3 px-4">
                    <div className="wb-meta text-[12px]">不一致 / 需复核</div>
                    <div className="wb-kpi-value text-[20px] text-danger mt-0.5">
                      {report.summary.inconsistentCount + report.summary.needsReviewCount}
                    </div>
                  </div>
                  <div className="wb-hairline-cell py-3 px-4">
                    <div className="wb-meta text-[12px]">失败 / 待配对</div>
                    <div className="wb-kpi-value text-[20px] mt-0.5">
                      {report.summary.failedCount + report.summary.waitingPairCount}
                    </div>
                  </div>
                </div>

                <pre className="wb-mono bg-surface-2 border border-border-subtle p-4 max-h-72 overflow-auto text-[12.5px] m-0">
                  {JSON.stringify(report, null, 2)}
                </pre>
              </div>
            )}

            {/* Document Processing Items */}
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h4 className="wb-card-title m-0">文档处理明细 ({filteredItems.length})</h4>
                  <p className="wb-meta m-0 text-[13px]">
                    快速定位本批次存在差异、执行失败或待配对的文档；已归档记录可直达「验收台账」复核
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setOnlyAnomalies((v) => !v)}
                    className={`wb-btn-secondary h-9 px-3 text-[13px] ${onlyAnomalies ? 'is-active' : ''}`}
                  >
                    仅看异常/差异
                  </button>
                  <input
                    type="text"
                    value={itemSearch}
                    onChange={(e) => setItemSearch(e.target.value)}
                    placeholder="搜索保单号 / 路径 / 错误信息"
                    className="wb-input h-9 w-56"
                  />
                  <select
                    value={itemStatusFilter}
                    onChange={(e) => setItemStatusFilter(e.target.value)}
                    className="wb-input h-9 text-[13px]"
                  >
                    <option value="ALL">全部处理状态</option>
                    <option value="DONE">已完成</option>
                    <option value="FAILED">失败</option>
                    <option value="WAITING_PAIR">待配对</option>
                    <option value="QUEUED">排队中</option>
                    <option value="SKIPPED">已跳过</option>
                    <option value="INTERRUPTED">中断</option>
                  </select>
                </div>
              </div>

              {filteredItems.length === 0 ? (
                <div className="wb-glass-well py-8 px-4 text-center wb-meta">
                  本次扫描或筛选条件下没有文档明细。
                </div>
              ) : (
                <div className="overflow-x-auto border border-border-subtle">
                  <table className="w-full border-collapse text-left text-[13.5px]">
                    <thead>
                      <tr className="bg-surface-2/80 border-b border-border-strong text-[12.5px] text-ink-600">
                        <th className="py-2.5 px-3.5 font-semibold">保单号 / 文档标识</th>
                        <th className="py-2.5 px-3.5 font-semibold">处理状态</th>
                        <th className="py-2.5 px-3.5 font-semibold">一致性裁定</th>
                        <th className="py-2.5 px-3.5 font-semibold">差异数</th>
                        <th className="py-2.5 px-3.5 font-semibold">缓存与配对</th>
                        <th className="py-2.5 px-3.5 font-semibold">诊断说明</th>
                        <th className="py-2.5 px-3.5 font-semibold text-right">AI 基座返回</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredItems.map((item) => {
                        const im = itemStatusMeta(item.status);
                        return (
                          <tr key={item.id} className="border-b border-border-subtle bg-surface-0/50">
                            <td className="py-3 px-3.5">
                              <div className="font-medium text-ink-900 wb-data">{item.policyNo}</div>
                              {item.oldSourceKey && (
                                <div className="wb-mono text-[12px] text-ink-400 truncate max-w-[260px]">
                                  {item.oldSourceKey}
                                </div>
                              )}
                            </td>
                            <td className="py-3 px-3.5">
                              <span className={`wb-badge ${im.cls}`}>{im.label}</span>
                            </td>
                            <td className="py-3 px-3.5">
                              {item.verdict ? (
                                <span
                                  className={`wb-badge ${
                                    item.verdict === 'PASS' ? 'wb-badge-success' : 'wb-badge-danger'
                                  }`}
                                >
                                  {item.verdict === 'PASS'
                                    ? '一致'
                                    : item.verdict === 'FAIL'
                                      ? '不一致'
                                      : item.verdict === 'REVIEW_REQUIRED'
                                        ? '需复核'
                                        : '无法判定'}
                                </span>
                              ) : (
                                <span className="wb-meta">—</span>
                              )}
                            </td>
                            <td className="py-3 px-3.5 wb-num">{item.diffCount}</td>
                            <td className="py-3 px-3.5">
                              <div className="flex flex-wrap gap-1.5">
                                {item.qingcloudReused && (
                                  <span className="wb-badge wb-badge-brand">缓存复用</span>
                                )}
                                {item.repairedFromWaiting && (
                                  <span className="wb-badge wb-badge-success">补齐配对</span>
                                )}
                                {!item.qingcloudReused && !item.repairedFromWaiting && (
                                  <span className="wb-meta text-[12px]">标准处理</span>
                                )}
                              </div>
                            </td>
                            <td className="py-3 px-3.5 text-[12.5px] max-w-[300px]">
                              {item.errorMessage ? (
                                <span className="text-danger break-all">{item.errorMessage}</span>
                              ) : (
                                <span className="wb-meta">耗时 {formatDurationZh(item.durationMs)}</span>
                              )}
                            </td>
                            <td className="py-3 px-3.5 text-right whitespace-nowrap">
                              <button
                                type="button"
                                disabled={item.status === 'QUEUED' || item.status === 'RUNNING'}
                                onClick={() => openBatchItemAiTrace(selectedJob.id, item)}
                                className="wb-btn-secondary h-7 px-2.5 text-[12px]"
                              >
                                查看 AI 返回
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Findings & Events Summary */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="wb-glass-well p-4 space-y-2.5">
                <div className="wb-card-title text-[14.5px]">本批次执行异常与问题汇总 ({findings.length})</div>
                {findings.length === 0 ? (
                  <div className="wb-meta text-[13px]">当前批次暂无字段或内容差异问题。</div>
                ) : (
                  <div className="space-y-2 max-h-60 overflow-y-auto">
                    {findings.map((f) => (
                      <div key={f.id} className="bg-surface-0/70 border border-border-subtle p-3 text-[13px] space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ink-900">
                            {f.policyNo} · {f.title}
                          </span>
                          <span
                            className={`wb-badge ${
                              f.severity === 'critical' || f.severity === 'major'
                                ? 'wb-badge-danger'
                                : 'wb-badge-neutral'
                            }`}
                          >
                            {f.severity}
                          </span>
                        </div>
                        <div className="wb-meta text-[12.5px]">
                          基准：{f.oldValue || '—'} → 目标：{f.newValue || '—'}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="wb-glass-well p-4 space-y-2.5">
                <div className="wb-card-title text-[14.5px]">执行事件时间线 ({events.length})</div>
                {events.length === 0 ? (
                  <div className="wb-meta text-[13px]">暂无事件日志。</div>
                ) : (
                  <div className="space-y-2 max-h-60 overflow-y-auto">
                    {events.map((ev) => (
                      <div key={ev.id} className="bg-surface-0/70 border border-border-subtle px-3 py-2 text-[12.5px]">
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className={`wb-mono font-medium ${
                              ev.level === 'ERROR'
                                ? 'text-danger'
                                : ev.level === 'WARN'
                                  ? 'text-ink-900'
                                  : 'text-brand-700'
                            }`}
                          >
                            {ev.eventType}
                          </span>
                          <span className="wb-mono text-[12px] text-ink-400">
                            {new Date(ev.createdAt).toLocaleTimeString('zh-CN')}
                          </span>
                        </div>
                        <div className="text-ink-700 mt-0.5 break-all">{ev.message}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </section>

      <AiTraceModal
        open={Boolean(aiModalItem)}
        title={aiModalItem ? `AI 基座返回结果 · ${aiModalItem.policyNo}` : 'AI 基座返回结果'}
        subtitle={
          aiModalItem
            ? `批次 ${selectedJob?.id || aiModalItem.jobId} · 明细 ${aiModalItem.id}`
            : undefined
        }
        bundle={aiModalBundle}
        loading={aiModalLoading}
        error={aiModalError}
        onRefresh={
          aiModalItem && selectedJob
            ? () => openBatchItemAiTrace(selectedJob.id, aiModalItem)
            : undefined
        }
        onClose={() => {
          setAiModalItem(null);
          setAiModalBundle(null);
          setAiModalError('');
        }}
      />
    </div>
  );
}

// ============================================================================
// 3. WorkbenchSettingsPanel (/settings)
// ============================================================================
const FIELD_GROUPS: Array<{ title: string; fields: string[] }> = [
  { title: '基础单证', fields: ['保单号', '合同生效日', '投保日期', '保险期间'] },
  { title: '人名与证件', fields: ['投保人姓名', '投保人证件号', '被保险人姓名', '被保险人证件号'] },
  { title: '险种与保费', fields: ['主险名称', '保险金额', '保险费合计', '交费期间'] },
  { title: '银行与受益人', fields: ['受益人姓名', '受益比例', '开户银行', '银行账号'] },
];

export function WorkbenchSettingsPanel({ onOpenAudit }: { onOpenAudit: () => void }) {
  const [settings, setSettings] = useState<WorkbenchSettingsData | null>(null);
  const [savedSnapshot, setSavedSnapshot] = useState<string>('');
  const [rules, setRules] = useState<IgnoreRuleItem[]>([]);
  const [fieldSearch, setFieldSearch] = useState('');
  const [addRuleOpen, setAddRuleOpen] = useState(false);
  const [ruleScope, setRuleScope] = useState<'field' | 'region'>('field');
  const [ruleField, setRuleField] = useState('');
  const [ruleReason, setRuleReason] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [showSmtpPwd, setShowSmtpPwd] = useState(false);
  const [recipientDraft, setRecipientDraft] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.getSettings().then((res) => {
      setSettings(res.settings);
      setSavedSnapshot(JSON.stringify(res.settings));
    }).catch(() => undefined);
    api.listIgnoreRules().then((res) => setRules(res.rules || [])).catch(() => undefined);
  }, []);

  const isDirty = useMemo(() => {
    if (!settings) return false;
    return JSON.stringify(settings) !== savedSnapshot;
  }, [settings, savedSnapshot]);

  const handleSave = async () => {
    if (!settings) return;
    setSaving(true);
    try {
      const res = await api.saveSettings(settings);
      setSettings(res.settings);
      setSavedSnapshot(JSON.stringify(res.settings));
    } finally {
      setSaving(false);
    }
  };

  if (!settings) {
    return <div className="wb-meta py-12 text-center">正在加载系统设置…</div>;
  }

  const toggleFocusField = (field: string) => {
    const exists = settings.focusFields.includes(field);
    if (exists && settings.focusFields.length <= 1) return;
    setSettings({
      ...settings,
      focusFields: exists
        ? settings.focusFields.filter((f) => f !== field)
        : [...settings.focusFields, field],
    });
  };

  const addRecipient = () => {
    const email = recipientDraft.trim();
    if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return;
    if (!settings.alerts.recipients.includes(email)) {
      setSettings({
        ...settings,
        alerts: {
          ...settings.alerts,
          recipients: [...settings.alerts.recipients, email],
        },
      });
    }
    setRecipientDraft('');
  };

  return (
    <div className="space-y-8 sm:space-y-9 pb-20">
      <section className="flex flex-wrap items-center justify-between gap-4">
        <h2 className="wb-title m-0">系统设置</h2>
        <CtaArrowButton label="查看操作审计日志" onClick={onOpenAudit} />
      </section>

      {/* Section 1: Default Focus Fields */}
      <section className="glass-panel">
        <div className="px-6 py-4 border-b border-border-subtle flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h3 className="wb-subtitle m-0">默认关注字段</h3>
            <span className="wb-badge wb-badge-brand">已选 {settings.focusFields.length} 项</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={fieldSearch}
              onChange={(e) => setFieldSearch(e.target.value)}
              placeholder="筛选字段名称"
              className="wb-input h-9 w-44"
            />
            <button
              type="button"
              onClick={() =>
                setSettings({
                  ...settings,
                  focusFields: FIELD_GROUPS.flatMap((g) => g.fields),
                })
              }
              className="wb-btn-secondary h-9 px-3 text-[13px]"
            >
              全选
            </button>
            <button
              type="button"
              onClick={() =>
                setSettings({
                  ...settings,
                  focusFields: ['保单号', '投保人姓名', '被保险人姓名', '保险金额', '保险费合计', '合同生效日'],
                })
              }
              className="wb-btn-secondary h-9 px-3 text-[13px]"
            >
              仅选核心 (6)
            </button>
          </div>
        </div>

        <div className="wb-hairline-grid grid-cols-1 md:grid-cols-2">
          {FIELD_GROUPS.map((group) => {
            const visible = group.fields.filter(
              (f) => !fieldSearch.trim() || f.includes(fieldSearch.trim())
            );
            return (
              <div key={group.title} className="wb-hairline-cell space-y-3">
                <div className="wb-card-title text-[14.5px]">{group.title}</div>
                <div className="flex flex-wrap gap-2">
                  {visible.map((field) => {
                    const selected = settings.focusFields.includes(field);
                    return (
                      <button
                        key={field}
                        type="button"
                        onClick={() => toggleFocusField(field)}
                        className={`wb-field-chip ${selected ? 'is-selected' : ''}`}
                      >
                        {field}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Section 2: Batch Schedule */}
      <section className="glass-panel p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="wb-subtitle m-0">批量任务</h3>
          <GlassRadioGroup
            ariaLabel="定时调度开关"
            value={settings.batchSchedule.enabled ? 'on' : 'off'}
            onChange={(v) =>
              setSettings({
                ...settings,
                batchSchedule: { ...settings.batchSchedule, enabled: v === 'on' },
              })
            }
            options={[
              { value: 'off', label: '暂停自动触发' },
              { value: 'on', label: '开启每日定时' },
            ]}
          />
        </div>

        <div className="wb-glass-well p-4 flex flex-wrap items-center gap-4">
          <label className="text-[13.5px] text-ink-800 font-medium" htmlFor="daily-time-input">
            每日触发时刻
          </label>
          <input
            id="daily-time-input"
            type="time"
            disabled={!settings.batchSchedule.enabled}
            value={settings.batchSchedule.dailyTime}
            onChange={(e) =>
              setSettings({
                ...settings,
                batchSchedule: { ...settings.batchSchedule, dailyTime: e.target.value },
              })
            }
            className="wb-input h-9 w-36 disabled:opacity-50"
          />
          <span className={`wb-badge ${settings.batchSchedule.enabled ? 'wb-badge-brand' : 'wb-badge-neutral'}`}>
            {settings.batchSchedule.enabled
              ? `下次自动触发 · 每日 ${settings.batchSchedule.dailyTime}`
              : '已暂停自动触发'}
          </span>
        </div>
      </section>

      {/* Section 3: Ignore Rules Whitelist */}
      <section className="glass-panel p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="wb-subtitle m-0">容差与忽略白名单</h3>
          <button
            type="button"
            onClick={() => setAddRuleOpen((o) => !o)}
            className="wb-btn-secondary h-9"
          >
            {addRuleOpen ? '收起表单' : '新增白名单规则'}
          </button>
        </div>

        {addRuleOpen && (
          <div className="wb-glass-well p-4 space-y-3">
            <GlassRadioGroup
              ariaLabel="白名单类型"
              value={ruleScope}
              onChange={setRuleScope}
              options={[
                { value: 'field', label: '字段级忽略' },
                { value: 'region', label: '页码坐标容差' },
              ]}
            />
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <input
                type="text"
                value={ruleField}
                onChange={(e) => setRuleField(e.target.value)}
                placeholder={ruleScope === 'field' ? '输入字段名或关键字' : '输入页码说明（如 P1 页脚时间戳）'}
                className="wb-input"
              />
              <input
                type="text"
                value={ruleReason}
                onChange={(e) => setRuleReason(e.target.value)}
                placeholder="输入豁免业务依据"
                className="wb-input"
              />
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={async () => {
                  if (!ruleField.trim()) return;
                  const res = await api.createIgnoreRule({
                    scope: ruleScope,
                    fieldName: ruleField.trim(),
                    reason: ruleReason.trim() || '人工确认豁免',
                  });
                  setRules((prev) => [res.rule, ...prev]);
                  setRuleField('');
                  setRuleReason('');
                  setAddRuleOpen(false);
                }}
                className="wb-btn-primary h-9"
              >
                提交规则
              </button>
            </div>
          </div>
        )}

        <div className="space-y-2">
          {rules.length === 0 ? (
            <div className="wb-meta py-4">暂无已生效的白名单规则</div>
          ) : (
            rules.map((r) => (
              <div
                key={r.id}
                className="wb-glass-well px-4 py-3 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="wb-badge wb-badge-brand">
                      {r.scope === 'field' ? '字段级' : '区域容差'}
                    </span>
                    <span className="font-medium text-ink-900 text-[14px]">
                      {r.fieldName || `第 ${r.page || 1} 页`}
                    </span>
                  </div>
                  <div className="wb-meta text-[13px]">{r.reason}</div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      const updated = await api.toggleIgnoreRule(r.id, !r.enabled);
                      setRules((prev) => prev.map((x) => (x.id === r.id ? updated.rule : x)));
                    }}
                    className={`wb-btn-secondary h-8 px-3 text-[12.5px] ${r.enabled ? 'is-active' : ''}`}
                  >
                    {r.enabled ? '已启用' : '已停用'}
                  </button>

                  {confirmDeleteId === r.id ? (
                    <button
                      type="button"
                      onClick={async () => {
                        await api.deleteIgnoreRule(r.id);
                        setRules((prev) => prev.filter((x) => x.id !== r.id));
                        setConfirmDeleteId(null);
                      }}
                      className="wb-btn-secondary h-8 px-3 text-[12.5px] text-danger border-danger"
                    >
                      确认删除?
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(r.id)}
                      className="wb-btn-secondary h-8 px-3 text-[12.5px]"
                    >
                      删除
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Section 4: Alerts & SMTP */}
      <section className="glass-panel p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="wb-subtitle m-0">告警与推送</h3>
          <GlassRadioGroup
            ariaLabel="自动告警开关"
            value={settings.alerts.enabled ? 'on' : 'off'}
            onChange={(v) =>
              setSettings({
                ...settings,
                alerts: { ...settings.alerts, enabled: v === 'on' },
              })
            }
            options={[
              { value: 'off', label: '关闭告警' },
              { value: 'on', label: '开启自动告警' },
            ]}
          />
        </div>

        {!settings.alerts.enabled && (
          <div className="wb-meta text-[13px]">自动告警已关闭，仍可预先配置 SMTP 参数</div>
        )}

        <div className={`space-y-4 ${settings.alerts.enabled ? '' : 'opacity-80'}`}>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input
              type="text"
              value={settings.alerts.smtpHost}
              onChange={(e) =>
                setSettings({ ...settings, alerts: { ...settings.alerts, smtpHost: e.target.value } })
              }
              placeholder="SMTP 服务器地址"
              className="wb-input"
            />
            <input
              type="text"
              value={settings.alerts.smtpUser}
              onChange={(e) =>
                setSettings({ ...settings, alerts: { ...settings.alerts, smtpUser: e.target.value } })
              }
              placeholder="发件人账号"
              className="wb-input"
            />
            <div className="relative">
              <input
                type={showSmtpPwd ? 'text' : 'password'}
                value={settings.alerts.smtpPassword}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    alerts: { ...settings.alerts, smtpPassword: e.target.value },
                  })
                }
                placeholder="SMTP 密码 / 授权码"
                className="wb-input w-full pr-10"
              />
              <button
                type="button"
                onClick={() => setShowSmtpPwd((s) => !s)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-ink-600 bg-transparent border-0 cursor-pointer"
                aria-label="切换密码明文显示"
              >
                {showSmtpPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-[240px_minmax(0,1fr)] gap-4 items-start">
            <div>
              <label className="block wb-meta text-[12.5px] mb-1">待配对积压阈值</label>
              <input
                type="number"
                min={1}
                value={settings.alerts.waitingPairThreshold}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    alerts: { ...settings.alerts, waitingPairThreshold: Number(e.target.value) || 20 },
                  })
                }
                className="wb-input w-full"
              />
            </div>

            <div>
              <label className="block wb-meta text-[12.5px] mb-1">值班收件人（回车添加）</label>
              <div className="flex gap-2">
                <input
                  type="email"
                  value={recipientDraft}
                  onChange={(e) => setRecipientDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      addRecipient();
                    }
                  }}
                  placeholder="name@example.com"
                  className="wb-input flex-1"
                />
                <button type="button" onClick={addRecipient} className="wb-btn-secondary">
                  添加
                </button>
              </div>
              {settings.alerts.recipients.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {settings.alerts.recipients.map((email) => (
                    <span key={email} className="wb-badge wb-badge-brand">
                      {email}
                      <button
                        type="button"
                        onClick={() =>
                          setSettings({
                            ...settings,
                            alerts: {
                              ...settings.alerts,
                              recipients: settings.alerts.recipients.filter((x) => x !== email),
                            },
                          })
                        }
                        className="bg-transparent border-0 p-0 ml-1 cursor-pointer text-brand-700"
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="pt-2 flex justify-end">
          <CtaArrowButton label="查看投递审计" onClick={onOpenAudit} />
        </div>
      </section>

      {/* Section 5: Batch LLM Assist */}
      <section className="glass-panel p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="wb-subtitle m-0">Batch LLM 辅助分析</h3>
            <p className="wb-meta m-0 text-[13px]">
              仅提供只读辅助摘要与归类建议，不改写确定性差异条目与一致性裁定
            </p>
          </div>
          <label className="inline-flex items-center gap-2 text-[14px] text-ink-900 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.llmAssist.enabled}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  llmAssist: { ...settings.llmAssist, enabled: e.target.checked },
                })
              }
              className="accent-brand-600 w-4 h-4"
            />
            <span>默认启用</span>
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block wb-meta text-[12.5px] mb-1">单次调用超时（1–60 秒）</label>
            <input
              type="number"
              min={1}
              max={60}
              value={settings.llmAssist.timeoutSeconds}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  llmAssist: {
                    ...settings.llmAssist,
                    timeoutSeconds: Math.max(1, Math.min(60, Number(e.target.value) || 20)),
                  },
                })
              }
              className="wb-input w-full"
            />
          </div>
          <div>
            <label className="block wb-meta text-[12.5px] mb-1">每任务最大入参差异条数（1–50）</label>
            <input
              type="number"
              min={1}
              max={50}
              value={settings.llmAssist.maxBatchSize}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  llmAssist: {
                    ...settings.llmAssist,
                    maxBatchSize: Math.max(1, Math.min(50, Number(e.target.value) || 15)),
                  },
                })
              }
              className="wb-input w-full"
            />
          </div>
          <div className="flex items-end pb-2">
            <label className="inline-flex items-center gap-2 text-[13.5px] text-ink-800 cursor-pointer">
              <input
                type="checkbox"
                checked={settings.llmAssist.allowFallbackExtract}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    llmAssist: { ...settings.llmAssist, allowFallbackExtract: e.target.checked },
                  })
                }
                className="accent-brand-600 w-4 h-4"
              />
              <span>允许低置信字段兜底抽取</span>
            </label>
          </div>
        </div>
      </section>

      {/* Sticky Savebar */}
      <div className="fixed bottom-4 left-1/2 -translate-x-1/2 w-[calc(100%-2rem)] max-w-[1280px] z-30">
        <div className="glass-panel px-5 py-3 flex items-center justify-between gap-4">
          <div className="text-[13.5px] text-ink-800">
            {isDirty ? (
              <span className="font-medium text-brand-700">检测到未保存的配置变更</span>
            ) : (
              <span className="wb-meta">当前配置已同步</span>
            )}
          </div>
          <div className="flex items-center gap-2.5">
            {isDirty && (
              <button
                type="button"
                onClick={() => setSettings(JSON.parse(savedSnapshot))}
                className="wb-btn-secondary h-9"
              >
                放弃更改
              </button>
            )}
            <button
              type="button"
              disabled={!isDirty || saving}
              onClick={handleSave}
              className="wb-btn-primary h-9"
            >
              {saving ? '正在保存…' : '保存设置'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// 4. RoadmapPanel (/roadmap) — pure transparent directory tree per DESIGN.md
// ============================================================================
export function RoadmapPanel() {
  const [entries, setEntries] = useState<RoadmapEntryItem[]>([]);
  const [category, setCategory] = useState<'all' | 'architecture' | 'ui' | 'engine' | 'fix'>('all');

  useEffect(() => {
    api.listRoadmap().then((res) => setEntries(res.entries || [])).catch(() => undefined);
  }, []);

  const filtered = entries.filter((e) => category === 'all' || e.category === category);

  const categoryColor = (c: RoadmapEntryItem['category']) => {
    if (c === 'architecture') return 'text-[#f97316]';
    if (c === 'ui') return 'text-[#0d9488]';
    if (c === 'engine') return 'text-[#0ea5e9]';
    return 'text-[#ef4444]';
  };

  const categoryLabel = (c: RoadmapEntryItem['category']) => {
    if (c === 'architecture') return '架构调整';
    if (c === 'ui') return '界面与交互';
    if (c === 'engine') return '比对引擎';
    return 'Bug 修复';
  };

  return (
    <div className="space-y-8">
      <section className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="wb-title m-0">更新日志</h2>
          <p className="wb-meta m-0 mt-1">按时间轴记录通用文档比对引擎与工作台演进轨迹</p>
        </div>
        <GlassRadioGroup
          ariaLabel="更新分类筛选"
          value={category}
          onChange={setCategory}
          options={[
            { value: 'all', label: '全部' },
            { value: 'architecture', label: '架构调整' },
            { value: 'engine', label: '比对引擎' },
            { value: 'ui', label: '界面与交互' },
            { value: 'fix', label: 'Bug 修复' },
          ]}
        />
      </section>

      <section className="space-y-6 pl-4 border-l border-border-strong">
        {filtered.map((entry) => (
          <article key={entry.id} className="space-y-1.5">
            <div className="flex flex-wrap items-baseline gap-3">
              <span className="wb-serif-en text-[15px] text-ink-900">{entry.date}</span>
              <span className={`font-serif text-[14.5px] font-semibold ${categoryColor(entry.category)}`}>
                {categoryLabel(entry.category)}
              </span>
              <span className="wb-mono text-[12px] text-ink-400">{entry.version}</span>
            </div>
            <h3 className="wb-card-title m-0">{entry.title}</h3>
            <p className="wb-meta m-0 max-w-3xl">{entry.summary}</p>
          </article>
        ))}
      </section>
    </div>
  );
}

// ============================================================================
// 5. MethodologyGuide (/guides)
// ============================================================================
export function MethodologyGuide({ onNavigate }: { onNavigate: (path: string) => void }) {
  return (
    <div className="space-y-8">
      <section className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="wb-title m-0">实施指南</h2>
          <p className="wb-meta m-0 mt-1">瑞智核芯 • 通用文档比对五层确定性架构与 Fail-Closed 核验规程</p>
        </div>
        <button type="button" onClick={() => onNavigate('/')} className="wb-btn-primary">
          返回双版对比
        </button>
      </section>

      <section className="glass-panel p-6 space-y-5">
        <h3 className="wb-subtitle m-0">三阶段标准复核流程</h3>
        <div className="wb-hairline-grid grid-cols-1 md:grid-cols-3">
          <div className="wb-hairline-cell space-y-2">
            <span className="wb-badge wb-badge-brand">阶段 01</span>
            <div className="wb-card-title">载入基准与目标文档</div>
            <p className="wb-meta m-0 text-[13.5px]">
              区分「单边预核对」与「双版本比对」状态，选择「自动识别 / 通用文档 / 电子保单 / 产品说明书」策略插件。
            </p>
          </div>
          <div className="wb-hairline-cell space-y-2">
            <span className="wb-badge wb-badge-brand">阶段 02</span>
            <div className="wb-card-title">坐标定位与核心互核</div>
            <p className="wb-meta m-0 text-[13.5px]">
              点击右侧差异卡片自动跳转对应页码并高亮 BBox；核查核心结构化字段矩阵并对合规偏差应用白名单豁免。
            </p>
          </div>
          <div className="wb-hairline-cell space-y-2">
            <span className="wb-badge wb-badge-brand">阶段 03</span>
            <div className="wb-card-title">台账归档与审计追踪</div>
            <p className="wb-meta m-0 text-[13.5px]">
              将双版比对结果归档至验收台账，支持按文档去重统计、软删除恢复、离线 HTML 报告导出与全链路操作审计。
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
