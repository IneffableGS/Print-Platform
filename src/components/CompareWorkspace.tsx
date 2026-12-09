import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Layers,
  Minus,
  Plus,
  RotateCcw,
  Save,
  ShieldAlert,
  Terminal,
  Upload,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AiCallTraceItem,
  AiTraceBundle,
  CompareResult,
  ConsistencyVerdict,
  CoreCheckItem,
  DiffItem,
  DocumentType,
  FinalVerifyResult,
  IgnoreRuleItem,
  LlmAssistResult,
  LoadedPdfFile,
} from '../types';
import {
  filterVisibleDiffs,
  formatDuration,
  formatFileSize,
  loadPdfDocument,
  pdfjsLib,
  runLocalDualPdfCompare,
  shouldShowSidebarDiffPanel,
} from '../utils/localPdfCompare';
import { AiTraceViewer } from './AiTraceViewer';
import { CtaArrowButton, GlassRadioGroup } from './DesignPrimitives';

const DOC_TYPE_OPTIONS: Array<{ value: DocumentType; label: string }> = [
  { value: 'auto', label: '自动识别' },
  { value: 'generic_doc', label: '通用文档' },
  { value: 'policy_contract', label: '电子保单' },
  { value: 'product_manual', label: '产品说明书' },
];

const DOC_TYPE_LABELS: Record<DocumentType, string> = {
  auto: '自动识别',
  generic_doc: '通用文档',
  policy_contract: '电子保单',
  product_manual: '产品说明书',
};

function PdfPageCanvas({
  pdf,
  pageNumber,
  zoom,
  diffs,
  side,
  selectedDiffId,
  onSelectDiff,
  scrollRef,
  onScrollSync,
}: {
  pdf: LoadedPdfFile | null;
  pageNumber: number;
  zoom: number;
  diffs: DiffItem[];
  side: 'old' | 'new';
  selectedDiffId: string | null;
  onSelectDiff: (id: string) => void;
  scrollRef: React.RefObject<HTMLDivElement | null>;
  onScrollSync?: (scrollTop: number, scrollLeft: number) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [canvasSize, setCanvasSize] = useState({ width: 0, height: 0 });
  const [renderError, setRenderError] = useState('');

  useEffect(() => {
    let cancelled = false;
    let docInstance: pdfjsLib.PDFDocumentProxy | null = null;

    async function render() {
      if (!pdf || pageNumber < 1 || pageNumber > pdf.pageCount) {
        setCanvasSize({ width: 0, height: 0 });
        return;
      }
      setRenderError('');
      try {
        docInstance = await pdfjsLib.getDocument({ data: pdf.arrayBuffer.slice(0) }).promise;
        if (cancelled) return;
        const page = await docInstance.getPage(pageNumber);
        if (cancelled) return;

        const baseViewport = page.getViewport({ scale: 1 });
        const containerW = Math.max(320, (scrollRef.current?.clientWidth || 440) - 32);
        const containerH = 560;
        const containScale = Math.min(containerW / baseViewport.width, containerH / baseViewport.height);
        const finalScale = Math.max(0.35, containScale * (zoom / 100));
        const viewport = page.getViewport({ scale: finalScale });
        const dpr = Math.min(window.devicePixelRatio || 1, 2);

        const canvas = canvasRef.current;
        if (!canvas || cancelled) return;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;
        setCanvasSize({ width: Math.floor(viewport.width), height: Math.floor(viewport.height) });

        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        await page.render({ canvasContext: ctx, viewport }).promise;
      } catch (err) {
        if (!cancelled) {
          setRenderError(err instanceof Error ? err.message : 'PDF 渲染失败');
        }
      } finally {
        if (docInstance) {
          await docInstance.destroy().catch(() => undefined);
        }
      }
    }

    render();
    return () => {
      cancelled = true;
    };
  }, [pdf, pageNumber, zoom]);

  const pageDiffs = useMemo(() => {
    return diffs.filter((d) => {
      if (d.exempted) return false;
      const p = side === 'old' ? d.pageOld : d.pageNew;
      const bbox = side === 'old' ? d.oldBBox : d.newBBox;
      return p === pageNumber && bbox !== null;
    });
  }, [diffs, pageNumber, side]);

  return (
    <div
      ref={scrollRef}
      onScroll={(e) => {
        if (onScrollSync) {
          onScrollSync(e.currentTarget.scrollTop, e.currentTarget.scrollLeft);
        }
      }}
      className="h-[600px] overflow-auto bg-surface-2/60 border border-border-subtle flex items-start justify-center p-4"
    >
      {!pdf ? (
        <div className="my-auto text-center wb-meta">暂未上传{side === 'old' ? '基准文档' : '目标文档'}</div>
      ) : pageNumber > pdf.pageCount ? (
        <div className="my-auto text-center wb-meta">
          当前页码（第 {pageNumber} 页）超出{side === 'old' ? '基准文档' : '目标文档'}总页数（{pdf.pageCount} 页）
        </div>
      ) : renderError ? (
        <div className="my-auto text-center text-danger text-sm">{renderError}</div>
      ) : (
        <div
          className="relative bg-white shadow-sm shrink-0"
          style={canvasSize.width ? { width: canvasSize.width, height: canvasSize.height } : undefined}
        >
          <canvas ref={canvasRef} className="block" />
          {canvasSize.width > 0 &&
            pageDiffs.map((d) => {
              const bbox = side === 'old' ? d.oldBBox : d.newBBox;
              if (!bbox) return null;
              const area = bbox.w * bbox.h;
              const isSelected = selectedDiffId === d.id;
              // Large >50% area diff: never render red wash by default; outline only when selected
              if (area > 0.5 && !isSelected) {
                return null;
              }
              const boxClass =
                area > 0.5
                  ? 'wb-diff-box-large-outline'
                  : d.noiseTier === 'critical'
                    ? 'wb-diff-box-critical'
                    : d.noiseTier === 'substantive'
                      ? 'wb-diff-box-substantive'
                      : d.noiseTier === 'review'
                        ? 'wb-diff-box-review'
                        : 'wb-diff-box-informational';

              return (
                <button
                  key={`${side}-${d.id}`}
                  type="button"
                  title={d.title}
                  onClick={() => onSelectDiff(d.id)}
                  className={`absolute cursor-pointer p-0 ${boxClass} ${isSelected ? 'ring-2 ring-brand-600/60' : ''}`}
                  style={{
                    left: `${bbox.x * 100}%`,
                    top: `${bbox.y * 100}%`,
                    width: `${bbox.w * 100}%`,
                    height: `${bbox.h * 100}%`,
                  }}
                />
              );
            })}
        </div>
      )}
    </div>
  );
}

export function CompareWorkspace({
  onNavigate,
  onOpenAudit,
}: {
  onNavigate: (path: string) => void;
  onOpenAudit: () => void;
}) {
  const [oldPdf, setOldPdf] = useState<LoadedPdfFile | null>(null);
  const [newPdf, setNewPdf] = useState<LoadedPdfFile | null>(null);
  const [uploadExpanded, setUploadExpanded] = useState(true);
  const [docType, setDocType] = useState<DocumentType>('auto');
  const [llmEnabled, setLlmEnabled] = useState(true);
  const [llmDrawerOpen, setLlmDrawerOpen] = useState(false);

  const [compareStatus, setCompareStatus] = useState<'idle' | 'running' | 'done' | 'error'>('idle');
  const [compareResult, setCompareResult] = useState<CompareResult | null>(null);
  const [compareError, setCompareError] = useState('');

  const [viewMode, setViewMode] = useState<'dual' | 'reflow' | 'heatmap'>('dual');
  const [currentPage, setCurrentPage] = useState(1);
  const [oldZoom, setOldZoom] = useState(100);
  const [newZoom, setNewZoom] = useState(100);
  const [syncZoom, setSyncZoom] = useState(false);
  const [syncScroll, setSyncScroll] = useState(true);
  const [selectedDiffId, setSelectedDiffId] = useState<string | null>(null);

  const [coreChecks, setCoreChecks] = useState<CoreCheckItem[]>([]);
  const [matrixFilter, setMatrixFilter] = useState<'all' | 'diff' | 'exempted'>('all');
  const [matrixQuery, setMatrixQuery] = useState('');
  const [ignoreRules, setIgnoreRules] = useState<IgnoreRuleItem[]>([]);
  const [focusFields, setFocusFields] = useState<string[]>([]);
  const [archiving, setArchiving] = useState(false);
  const [archivedToast, setArchivedToast] = useState('');
  const [lastLogLine, setLastLogLine] = useState('就绪 · 等待上传基准文档与目标文档');
  const [aiTraceLoading, setAiTraceLoading] = useState(false);
  const [aiTraceError, setAiTraceError] = useState('');

  const viewerRef = useRef<HTMLElement>(null);
  const matrixRef = useRef<HTMLElement>(null);
  const oldScrollRef = useRef<HTMLDivElement>(null);
  const newScrollRef = useRef<HTMLDivElement>(null);
  const syncingScrollRef = useRef(false);
  const aiPollTimerRef = useRef<number | null>(null);

  const stopAiPoll = () => {
    if (aiPollTimerRef.current !== null) {
      window.clearInterval(aiPollTimerRef.current);
      aiPollTimerRef.current = null;
    }
  };

  useEffect(() => {
    api.getSettings().then((res) => {
      setFocusFields(res.settings.focusFields || []);
      setLlmEnabled(Boolean(res.settings.llmAssist?.enabled));
    }).catch(() => undefined);
    api.listIgnoreRules().then((res) => setIgnoreRules(res.rules || [])).catch(() => undefined);
    return () => stopAiPoll();
  }, []);

  const maxPages = Math.max(oldPdf?.pageCount || 0, newPdf?.pageCount || 0, 1);

  const handleFileUpload = async (side: 'old' | 'new', file: File | undefined) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') {
      setCompareError('仅支持上传 PDF 格式文档');
      return;
    }
    setCompareError('');
    try {
      const loaded = await loadPdfDocument(file);
      if (side === 'old') {
        setOldPdf(loaded);
        if (newPdf) setUploadExpanded(false);
      } else {
        setNewPdf(loaded);
        if (oldPdf) setUploadExpanded(false);
      }
      setCompareStatus('idle');
      setCompareResult(null);
      setCoreChecks([]);
      setSelectedDiffId(null);
      setCurrentPage(1);
      setArchivedToast('');
      setLastLogLine(`已载入${side === 'old' ? '基准文档' : '目标文档'}：${loaded.name}（${loaded.pageCount} 页）`);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : 'PDF 文件解析失败');
    }
  };

  const handleClearFiles = () => {
    setOldPdf(null);
    setNewPdf(null);
    setUploadExpanded(true);
    setCompareStatus('idle');
    setCompareResult(null);
    setCoreChecks([]);
    setSelectedDiffId(null);
    setCompareError('');
    setArchivedToast('');
    setCurrentPage(1);
    setLastLogLine('已清空当前双版文档');
  };

  const refreshAiTrace = async (taskId: string) => {
    if (!taskId || taskId.startsWith('cmp_local_')) return;
    setAiTraceLoading(true);
    setAiTraceError('');
    try {
      const traceBundle = await api.getCompareTaskAiTrace(taskId);
      setCompareResult((prev) =>
        prev && prev.taskId === taskId
          ? {
              ...prev,
              llmAssist: traceBundle.llmAssist ?? prev.llmAssist ?? null,
              finalVerify: traceBundle.finalVerify ?? prev.finalVerify ?? null,
              aiTrace: Array.isArray(traceBundle.aiTrace) ? traceBundle.aiTrace : prev.aiTrace || [],
            }
          : prev
      );
    } catch (err) {
      setAiTraceError(err instanceof Error ? err.message : '加载 AI 基座返回失败');
    } finally {
      setAiTraceLoading(false);
    }
  };

  const executeCompare = async (pageScope: number | null) => {
    if (!oldPdf || !newPdf) return;
    stopAiPoll();
    setCompareStatus('running');
    setCompareError('');
    setAiTraceError('');
    setArchivedToast('');
    setSelectedDiffId(null);
    setLastLogLine(pageScope ? `正在执行第 ${pageScope} 页核对…` : '正在执行双版文档全部页确定性比对…');

    try {
      let taskId = `cmp_local_${Date.now()}`;
      let serverTask: Record<string, unknown> | null = null;
      try {
        const serverRes = await api.submitCompareTask(oldPdf.file, newPdf.file, docType, llmEnabled);
        if (serverRes.task && typeof serverRes.task === 'object') {
          serverTask = serverRes.task;
          if (typeof serverRes.task.id === 'string') {
            taskId = serverRes.task.id;
          }
        }
      } catch {
        // Proceed with local deterministic comparison if server upload fails
      }

      const result = await runLocalDualPdfCompare({
        oldPdf,
        newPdf,
        documentType: docType,
        pageScope,
        taskId,
        focusFields,
        ignoreRules,
      });

      const enrichedResult: CompareResult = {
        ...result,
        llmAssist:
          (serverTask?.llmAssist as LlmAssistResult | null | undefined) ?? null,
        finalVerify:
          (serverTask?.finalVerify as FinalVerifyResult | null | undefined) ?? null,
        aiTrace: Array.isArray(serverTask?.aiTrace)
          ? (serverTask.aiTrace as AiCallTraceItem[])
          : [],
      };

      setCompareResult(enrichedResult);
      setCoreChecks(enrichedResult.coreChecks);
      setCompareStatus('done');
      setLastLogLine(
        `比对完成 · 任务 ${enrichedResult.taskId} · 结论：${verdictToText(enrichedResult.verdict)} · 共 ${enrichedResult.diffs.length} 处差异（${formatDuration(enrichedResult.durationMs)}）`
      );

      // If real FastAPI backend task is running asynchronously, poll until AI result is persisted
      const serverStatus = String(serverTask?.status || '').toLowerCase();
      if (
        !taskId.startsWith('cmp_local_') &&
        (serverStatus === 'queued' || serverStatus === 'running')
      ) {
        let attempts = 0;
        aiPollTimerRef.current = window.setInterval(async () => {
          attempts += 1;
          try {
            const polled = await api.getCompareTask(taskId);
            const t = polled.task || {};
            const st = String(t.status || '').toLowerCase();
            if (st === 'succeeded' || st === 'completed' || st === 'failed' || st === 'cancelled' || attempts >= 20) {
              stopAiPoll();
              setCompareResult((prev) =>
                prev && prev.taskId === taskId
                  ? {
                      ...prev,
                      llmAssist: (t.llmAssist as LlmAssistResult | null | undefined) ?? prev.llmAssist ?? null,
                      finalVerify: (t.finalVerify as FinalVerifyResult | null | undefined) ?? prev.finalVerify ?? null,
                      aiTrace: Array.isArray(t.aiTrace) ? (t.aiTrace as AiCallTraceItem[]) : prev.aiTrace || [],
                    }
                  : prev
              );
            }
          } catch {
            if (attempts >= 6) stopAiPoll();
          }
        }, 2500);
      }
    } catch (err) {
      setCompareStatus('error');
      setCompareError(err instanceof Error ? err.message : '文档比对执行失败');
      setLastLogLine('比对执行异常，已按 Fail-Closed 中止输出一致结论');
    }
  };

  const handleQuickExemptDiff = async (diff: DiffItem) => {
    if (!compareResult) return;
    const reason = `复核人快捷豁免：${diff.title}`;
    try {
      const created = await api.createIgnoreRule({
        scope: 'field',
        fieldName: diff.title,
        reason,
      });
      setIgnoreRules((prev) => [created.rule, ...prev]);
    } catch {
      // local fallback
    }
    const updatedDiffs = compareResult.diffs.map((d) =>
      d.id === diff.id ? { ...d, exempted: true, exemptReason: reason } : d
    );
    const active = updatedDiffs.filter((d) => !d.exempted);
    const hasSubstantive = active.some((d) => d.noiseTier === 'critical' || d.noiseTier === 'substantive');
    const hasReview = active.some((d) => d.noiseTier === 'review');
    const nextVerdict: CompareResult['verdict'] =
      hasSubstantive || compareResult.oldPageCount !== compareResult.newPageCount
        ? 'FAIL'
        : hasReview
          ? 'REVIEW_REQUIRED'
          : 'PASS';
    setCompareResult({ ...compareResult, diffs: updatedDiffs, verdict: nextVerdict });
    setLastLogLine(`已将差异「${diff.title}」加入白名单豁免`);
  };

  const handleQuickExemptCore = async (item: CoreCheckItem) => {
    try {
      const created = await api.createIgnoreRule({
        scope: 'field',
        fieldName: item.fieldName,
        reason: `核心字段核对人工豁免（${item.fieldName}）`,
      });
      setIgnoreRules((prev) => [created.rule, ...prev]);
    } catch {
      // local fallback
    }
    setCoreChecks((prev) =>
      prev.map((c) => (c.id === item.id ? { ...c, status: 'EXEMPTED' } : c))
    );
    setLastLogLine(`已豁免核心字段「${item.fieldName}」差异`);
  };

  const handleArchiveRecord = async () => {
    if (!compareResult || !oldPdf || !newPdf) return;
    setArchiving(true);
    try {
      const activeDiffs = compareResult.diffs.filter((d) => !d.exempted);
      const criticalCount = activeDiffs.filter((d) => d.severity === 'critical').length;
      const majorCount = activeDiffs.filter((d) => d.severity === 'major').length;
      const minorCount = activeDiffs.filter((d) => d.severity === 'minor' || d.severity === 'info').length;
      const exemptedCount = compareResult.diffs.filter((d) => d.exempted).length;
      const checkedCore = coreChecks.filter((c) => c.status !== 'MISSING');
      const matchedCore = checkedCore.filter((c) => c.status === 'MATCH' || c.status === 'EXEMPTED');
      const coreRate = checkedCore.length > 0 ? Math.round((matchedCore.length / checkedCore.length) * 100) : 100;

      const docKey =
        coreChecks.find((c) => c.fieldName === '保单号' && c.oldValue !== '—')?.oldValue ||
        oldPdf.name.replace(/\.pdf$/i, '');

      await api.createRecord({
        docKey,
        documentType: compareResult.documentType,
        source: 'MANUAL',
        verdict: compareResult.verdict,
        riskLevel: criticalCount > 0 ? 'HIGH' : majorCount > 0 ? 'MEDIUM' : minorCount > 0 ? 'LOW' : 'NONE',
        engineLabel: compareResult.engineLabel,
        oldFileName: oldPdf.name,
        newFileName: newPdf.name,
        oldPageCount: oldPdf.pageCount,
        newPageCount: newPdf.pageCount,
        diffCount: activeDiffs.length,
        criticalCount,
        majorCount,
        minorCount,
        exemptedCount,
        coreConsistencyRate: coreRate,
        diffs: compareResult.diffs,
        coreChecks,
        compareTaskId: compareResult.taskId.startsWith('cmp_local_') ? null : compareResult.taskId,
      });
      setArchivedToast('已成功归档至验收台账');
      setLastLogLine(`已归档验证记录：${docKey}（${verdictToText(compareResult.verdict)}）`);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : '归档失败');
    } finally {
      setArchiving(false);
    }
  };

  const currentVerdict: ConsistencyVerdict = useMemo(() => {
    if (!oldPdf && !newPdf) return 'IDLE';
    if (!oldPdf || !newPdf) return 'SINGLE_SIDE';
    if (compareStatus === 'running') return 'RUNNING';
    if (compareStatus === 'done' && compareResult) return compareResult.verdict;
    return 'READY';
  }, [oldPdf, newPdf, compareStatus, compareResult]);

  const showSidebarDiffs = shouldShowSidebarDiffPanel(compareStatus, compareResult);
  const visibleDiffs = useMemo(() => {
    if (!showSidebarDiffs || !compareResult) return [];
    return filterVisibleDiffs(compareResult.diffs, compareResult.documentType);
  }, [showSidebarDiffs, compareResult]);

  const diffStats = useMemo(() => {
    const critical = visibleDiffs.filter((d) => !d.exempted && d.severity === 'critical').length;
    const major = visibleDiffs.filter((d) => !d.exempted && d.severity === 'major').length;
    const minor = visibleDiffs.filter((d) => !d.exempted && (d.severity === 'minor' || d.severity === 'info')).length;
    const exempted = visibleDiffs.filter((d) => d.exempted).length;
    return { critical, major, minor, exempted };
  }, [visibleDiffs]);

  const coreConsistencyStats = useMemo(() => {
    const valid = coreChecks.filter((c) => c.status !== 'MISSING');
    const matched = valid.filter((c) => c.status === 'MATCH' || c.status === 'EXEMPTED');
    const rate = valid.length > 0 ? Math.round((matched.length / valid.length) * 100) : null;
    return { total: valid.length, matched: matched.length, rate };
  }, [coreChecks]);

  const filteredCoreChecks = useMemo(() => {
    return coreChecks.filter((c) => {
      if (matrixFilter === 'diff' && c.status !== 'DIFF') return false;
      if (matrixFilter === 'exempted' && c.status !== 'EXEMPTED') return false;
      if (matrixQuery.trim()) {
        const q = matrixQuery.trim().toLowerCase();
        return (
          c.fieldName.toLowerCase().includes(q) ||
          c.oldValue.toLowerCase().includes(q) ||
          c.newValue.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [coreChecks, matrixFilter, matrixQuery]);

  const adjustZoom = (side: 'old' | 'new', delta: number) => {
    const clamp = (v: number) => Math.max(60, Math.min(220, v + delta));
    if (syncZoom) {
      const next = clamp(side === 'old' ? oldZoom : newZoom);
      setOldZoom(next);
      setNewZoom(next);
    } else if (side === 'old') {
      setOldZoom((z) => clamp(z));
    } else {
      setNewZoom((z) => clamp(z));
    }
  };

  const handleSyncScroll = (source: 'old' | 'new', top: number, left: number) => {
    if (!syncScroll || syncingScrollRef.current) return;
    syncingScrollRef.current = true;
    const target = source === 'old' ? newScrollRef.current : oldScrollRef.current;
    if (target) {
      target.scrollTop = top;
      target.scrollLeft = left;
    }
    requestAnimationFrame(() => {
      syncingScrollRef.current = false;
    });
  };

  const bothReady = Boolean(oldPdf && newPdf);
  const anyUploaded = Boolean(oldPdf || newPdf);

  return (
    <div className="space-y-8 sm:space-y-9">
      {/* Module 1: Header (Frameless on optical canvas) */}
      <section className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="flex items-baseline gap-3">
          <h2 className="wb-title m-0">双版文档对比</h2>
          {oldPdf && (
            <span className="wb-mono text-ink-600 text-[13px]">
              {oldPdf.name.replace(/\.pdf$/i, '')}
            </span>
          )}
        </div>
        {archivedToast && (
          <div className="wb-badge wb-badge-success">
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>{archivedToast}</span>
          </div>
        )}
      </section>

      {/* Module 2: Dual Document Upload Panel */}
      <section className="glass-panel">
        <div className="px-6 py-4 border-b border-border-subtle flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <span className="wb-card-title">双版数据源</span>
            <GlassRadioGroup
              ariaLabel="文档类型策略"
              value={docType}
              onChange={setDocType}
              options={DOC_TYPE_OPTIONS}
            />
          </div>

          <div className="flex items-center gap-4">
            <label className="inline-flex items-center gap-2 text-[13.5px] text-ink-700 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={llmEnabled}
                onChange={(e) => setLlmEnabled(e.target.checked)}
                className="accent-brand-600 w-4 h-4"
              />
              <span>AI 辅助</span>
            </label>
            {bothReady && (
              <>
                <button
                  type="button"
                  onClick={() => setUploadExpanded((e) => !e)}
                  className="wb-btn-secondary h-8 px-3 text-[13px]"
                >
                  {uploadExpanded ? '收起上传区' : '更换 / 展开上传区'}
                </button>
                <button
                  type="button"
                  onClick={handleClearFiles}
                  className="wb-btn-secondary h-8 px-3 text-[13px]"
                >
                  清空
                </button>
              </>
            )}
          </div>
        </div>

        {/* Compact File Bar when both ready and collapsed */}
        {bothReady && !uploadExpanded && oldPdf && newPdf ? (
          <div className="px-6 py-4 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3 min-w-0">
              <span className="wb-badge wb-badge-neutral">基准文档</span>
              <span className="text-ink-900 font-medium text-[14px] truncate max-w-[260px]" title={oldPdf.name}>
                {oldPdf.name}
              </span>
              <span className="wb-num text-ink-600 text-[13px]">
                {oldPdf.pageCount} 页 · {formatFileSize(oldPdf.size)}
              </span>
            </div>

            {oldPdf.pageCount !== newPdf.pageCount && (
              <div className="wb-badge wb-badge-danger">
                {oldPdf.pageCount} 页 vs {newPdf.pageCount} 页 · 页数差{' '}
                {newPdf.pageCount - oldPdf.pageCount > 0
                  ? `+${newPdf.pageCount - oldPdf.pageCount}`
                  : newPdf.pageCount - oldPdf.pageCount}
              </div>
            )}

            <div className="flex items-center gap-3 min-w-0">
              <span className="wb-badge wb-badge-neutral">目标文档</span>
              <span className="text-ink-900 font-medium text-[14px] truncate max-w-[260px]" title={newPdf.name}>
                {newPdf.name}
              </span>
              <span className="wb-num text-ink-600 text-[13px]">
                {newPdf.pageCount} 页 · {formatFileSize(newPdf.size)}
              </span>
            </div>
          </div>
        ) : (
          <div className="wb-hairline-grid grid-cols-1 md:grid-cols-2">
            {/* Baseline PDF Slot */}
            <div className="wb-hairline-cell relative">
              <div className="flex items-center justify-between mb-3">
                <span className="wb-card-title text-ink-900">基准文档</span>
                {oldPdf && (
                  <span className="wb-num text-ink-600 text-[13px]">
                    {oldPdf.pageCount} 页 · {formatFileSize(oldPdf.size)}
                  </span>
                )}
              </div>
              <label className="relative block border border-dashed border-border-strong hover:border-brand-600 bg-white/40 hover:bg-brand-50/40 transition-colors p-6 text-center cursor-pointer">
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="absolute inset-0 opacity-0 cursor-pointer"
                  onChange={(e) => handleFileUpload('old', e.target.files?.[0])}
                />
                <Upload className="w-5 h-5 text-brand-600 mx-auto mb-2" />
                {oldPdf ? (
                  <div className="space-y-1">
                    <div className="text-ink-900 font-medium text-[14px] break-all">{oldPdf.name}</div>
                    <div className="wb-meta text-[12.5px]">点击或拖拽新的 PDF 替换基准文档</div>
                  </div>
                ) : (
                  <div className="space-y-1">
                    <div className="text-ink-900 font-medium text-[14px]">点击或拖拽上传基准文档 PDF</div>
                    <div className="wb-meta text-[12.5px]">原件仅在当次比对会话中使用，不修改源文件</div>
                  </div>
                )}
              </label>
            </div>

            {/* Target PDF Slot */}
            <div className="wb-hairline-cell relative">
              <div className="flex items-center justify-between mb-3">
                <span className="wb-card-title text-ink-900">目标文档</span>
                {newPdf && (
                  <span className="wb-num text-ink-600 text-[13px]">
                    {newPdf.pageCount} 页 · {formatFileSize(newPdf.size)}
                  </span>
                )}
              </div>
              <label className="relative block border border-dashed border-border-strong hover:border-brand-600 bg-white/40 hover:bg-brand-50/40 transition-colors p-6 text-center cursor-pointer">
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="absolute inset-0 opacity-0 cursor-pointer"
                  onChange={(e) => handleFileUpload('new', e.target.files?.[0])}
                />
                <Upload className="w-5 h-5 text-brand-600 mx-auto mb-2" />
                {newPdf ? (
                  <div className="space-y-1">
                    <div className="text-ink-900 font-medium text-[14px] break-all">{newPdf.name}</div>
                    <div className="wb-meta text-[12.5px]">点击或拖拽新的 PDF 替换目标文档</div>
                  </div>
                ) : (
                  <div className="space-y-1">
                    <div className="text-ink-900 font-medium text-[14px]">点击或拖拽上传目标文档 PDF</div>
                    <div className="wb-meta text-[12.5px]">双侧文档就绪后自动收起并进入双版比对工作区</div>
                  </div>
                )}
              </label>
            </div>
          </div>
        )}

        {anyUploaded && !bothReady && (
          <div className="px-6 py-3 border-t border-border-subtle flex items-center gap-2.5 text-[13.5px] text-ink-700">
            <span className="wb-badge wb-badge-danger">单边预核对</span>
            <span>当前仅载入一侧文档，请补充对侧 PDF 后再执行双版本一致性比对。</span>
          </div>
        )}

        {compareError && (
          <div className="px-6 py-3 border-t border-danger-border bg-danger-soft text-danger text-[13.5px]">
            {compareError}
          </div>
        )}
      </section>

      {/* Empty State when no files uploaded */}
      {!anyUploaded && (
        <section className="glass-panel px-6 py-12 text-center space-y-4">
          <FileText className="w-8 h-8 text-brand-600 mx-auto" />
          <div className="space-y-1.5">
            <h3 className="wb-subtitle m-0">上传基准文档与目标文档开始双版比对</h3>
            <p className="wb-meta max-w-xl mx-auto m-0">
              工作台默认保持空态，不预置样例文件。上传双侧 PDF 后将启用三栏双屏比对、坐标高亮定位、核心字段互核与验收归档。
            </p>
          </div>
          <div className="pt-2">
            <CtaArrowButton label="前往批量任务" onClick={() => onNavigate('/batch-jobs')} />
          </div>
        </section>
      )}

      {/* Module 3: 4-cell KPI Telemetry Band (only after upload) */}
      {anyUploaded && (
        <section className="glass-panel">
          <div className="wb-hairline-grid grid-cols-2 lg:grid-cols-4">
            {/* Cell 1: Pure Consistency Verdict */}
            <div className="wb-hairline-cell px-5 sm:px-6 py-5 text-left">
              <div className="wb-meta text-[13px]">最终裁定</div>
              <div className={`wb-kpi-value mt-1.5 ${verdictColorClass(currentVerdict)}`}>
                {verdictToText(currentVerdict)}
              </div>
              <div className="wb-meta text-[12.5px] mt-1">双版 PDF 一致性裁定</div>
            </div>

            {/* Cell 2: Full-page diff stats */}
            <button
              type="button"
              onClick={() => viewerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              className="wb-hairline-cell px-5 sm:px-6 py-5 text-left border-0 cursor-pointer hover:bg-brand-50/40 transition-colors"
            >
              <div className="wb-meta text-[13px]">全页差异统计</div>
              <div className="wb-kpi-value mt-1.5">
                {showSidebarDiffs ? diffStats.critical + diffStats.major + diffStats.minor : '—'}
              </div>
              <div className="wb-meta text-[12.5px] mt-1 flex flex-wrap gap-2">
                <span>致命 {showSidebarDiffs ? diffStats.critical : 0}</span>
                <span>严重 {showSidebarDiffs ? diffStats.major : 0}</span>
                <span>轻微 {showSidebarDiffs ? diffStats.minor : 0}</span>
                <span>豁免 {showSidebarDiffs ? diffStats.exempted : 0}</span>
              </div>
            </button>

            {/* Cell 3: Core structured field match rate */}
            <button
              type="button"
              onClick={() => matrixRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              className="wb-hairline-cell px-5 sm:px-6 py-5 text-left border-0 cursor-pointer hover:bg-brand-50/40 transition-colors"
            >
              <div className="wb-meta text-[13px]">核心结构化字段一致率</div>
              <div className="wb-kpi-value mt-1.5">
                {coreConsistencyStats.rate !== null ? `${coreConsistencyStats.rate}%` : '—'}
              </div>
              <div className="wb-meta text-[12.5px] mt-1">
                核心字段口径
                {coreConsistencyStats.total > 0
                  ? ` · ${coreConsistencyStats.matched}/${coreConsistencyStats.total}`
                  : ''}
              </div>
            </button>

            {/* Cell 4: Engine & duration (no model names) */}
            <div className="wb-hairline-cell px-5 sm:px-6 py-5 text-left">
              <div className="wb-meta text-[13px]">终验引擎与核对耗时</div>
              <div className="wb-kpi-value mt-1.5 text-[20px] sm:text-[22px] leading-snug">
                {compareResult ? compareResult.engineLabel : '规则确定性引擎'}
              </div>
              <div className="wb-meta text-[12.5px] mt-1">
                {compareResult ? `核对耗时 ${formatDuration(compareResult.durationMs)}` : '等待触发双版核对'}
              </div>
            </div>
          </div>
        </section>
      )}

      {/* Module 4: 3-Pane Semantic Comparison Workbench */}
      {anyUploaded && (
        <section ref={viewerRef} className="dir-sheet">
          {/* Top toolbar */}
          <div className="px-5 py-3.5 border-b border-border-subtle flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <GlassRadioGroup
                ariaLabel="视图模式"
                value={viewMode}
                onChange={setViewMode}
                options={[
                  { value: 'dual', label: '双栏页对照' },
                  { value: 'reflow', label: '跨页重排流' },
                  { value: 'heatmap', label: '视觉热力图' },
                ]}
              />

              <select
                aria-label="选择当前页码"
                className="wb-input h-9 text-[13.5px]"
                value={currentPage}
                onChange={(e) => setCurrentPage(Number(e.target.value))}
              >
                {Array.from({ length: maxPages }, (_, idx) => idx + 1).map((p) => (
                  <option key={p} value={p}>
                    第 {p} 页 / 共 {maxPages} 页
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={!bothReady || compareStatus === 'running'}
                onClick={() => executeCompare(currentPage)}
                className="wb-btn-secondary h-9"
              >
                本页核对
              </button>

              <button
                type="button"
                disabled={!bothReady || compareStatus === 'running'}
                onClick={() => executeCompare(null)}
                className={compareStatus === 'done' ? 'wb-btn-secondary h-9' : 'wb-btn-primary h-9'}
              >
                {compareStatus === 'running' ? '正在核对…' : '全部页核对'}
              </button>

              <button
                type="button"
                disabled={compareStatus !== 'done' || archiving}
                onClick={handleArchiveRecord}
                className={compareStatus === 'done' ? 'wb-btn-primary h-9' : 'wb-btn-secondary h-9'}
              >
                <Save className="w-4 h-4" />
                <span>{archiving ? '正在归档…' : '归档至验收台账'}</span>
              </button>

              <div className="h-5 w-px bg-border-strong mx-1 hidden sm:block" />

              <label className="inline-flex items-center gap-1.5 text-[13px] text-ink-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={syncZoom}
                  onChange={(e) => setSyncZoom(e.target.checked)}
                  className="accent-brand-600"
                />
                <span>同步缩放</span>
              </label>

              <label className="inline-flex items-center gap-1.5 text-[13px] text-ink-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={syncScroll}
                  onChange={(e) => setSyncScroll(e.target.checked)}
                  className="accent-brand-600"
                />
                <span>同步滚动</span>
              </label>
            </div>
          </div>

          {/* Coverage & Read-Only AI Assist Strip */}
          {compareResult && (
            <div className="px-5 py-2.5 border-b border-border-subtle bg-surface-1/60 flex flex-wrap items-center justify-between gap-2 text-[12.5px]">
              <div className="flex flex-wrap items-center gap-2">
                <span className="wb-badge wb-badge-brand">
                  文档类型：{DOC_TYPE_LABELS[compareResult.documentType]}
                </span>
                <span className="wb-badge wb-badge-neutral">文本层：{compareResult.coverage.text}</span>
                <span className="wb-badge wb-badge-neutral">表格通道：{compareResult.coverage.tables}</span>
                <span className="wb-badge wb-badge-neutral">视觉模式：{compareResult.coverage.visual}</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  const nextOpen = !llmDrawerOpen;
                  setLlmDrawerOpen(nextOpen);
                  if (nextOpen && !compareResult.taskId.startsWith('cmp_local_')) {
                    refreshAiTrace(compareResult.taskId);
                  }
                }}
                className="inline-flex items-center gap-1.5 text-brand-700 bg-transparent border-0 cursor-pointer text-[13px] font-medium"
              >
                <span>AI 基座返回与原始报文</span>
                {compareResult.aiTrace && compareResult.aiTrace.length > 0 ? (
                  <span className="wb-badge wb-badge-brand">调用 {compareResult.aiTrace.length} 次</span>
                ) : compareResult.llmAssist?.status === 'completed' ? (
                  <span className="wb-badge wb-badge-success">已完成</span>
                ) : !llmEnabled || compareResult.llmAssist?.status === 'disabled_by_task' ? (
                  <span className="wb-badge wb-badge-neutral">未启用</span>
                ) : null}
                {llmDrawerOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>
            </div>
          )}

          {llmDrawerOpen && compareResult && (
            <div className="mx-5 mt-4 p-4 border border-border-subtle bg-surface-0/75">
              <AiTraceViewer
                bundle={
                  {
                    taskId: compareResult.taskId,
                    documentType: compareResult.documentType,
                    verdict: compareResult.verdict,
                    llmAssist: compareResult.llmAssist ?? null,
                    finalVerify: compareResult.finalVerify ?? null,
                    aiTrace: compareResult.aiTrace ?? [],
                  } as AiTraceBundle
                }
                loading={aiTraceLoading}
                error={aiTraceError}
                statementFallback={compareResult.statement}
                onRefresh={
                  compareResult.taskId.startsWith('cmp_local_')
                    ? undefined
                    : () => refreshAiTrace(compareResult.taskId)
                }
              />
            </div>
          )}

          {/* Main 3-Pane Body */}
          <div className="p-5">
            {viewMode === 'dual' ? (
              <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_340px] gap-4">
                {/* Left Pane: Baseline PDF */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between px-1">
                    <span className="text-[13.5px] font-medium text-ink-900">基准文档</span>
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => adjustZoom('old', -15)}
                        className="wb-btn-secondary h-7 w-7 p-0"
                        aria-label="缩小基准文档"
                      >
                        <Minus className="w-3.5 h-3.5" />
                      </button>
                      <span className="wb-num text-[12.5px] w-11 text-center">{oldZoom}%</span>
                      <button
                        type="button"
                        onClick={() => adjustZoom('old', 15)}
                        className="wb-btn-secondary h-7 w-7 p-0"
                        aria-label="放大基准文档"
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <PdfPageCanvas
                    pdf={oldPdf}
                    pageNumber={currentPage}
                    zoom={oldZoom}
                    diffs={visibleDiffs}
                    side="old"
                    selectedDiffId={selectedDiffId}
                    onSelectDiff={setSelectedDiffId}
                    scrollRef={oldScrollRef}
                    onScrollSync={(t, l) => handleSyncScroll('old', t, l)}
                  />
                </div>

                {/* Center Pane: Target PDF */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between px-1">
                    <span className="text-[13.5px] font-medium text-ink-900">目标文档</span>
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => adjustZoom('new', -15)}
                        className="wb-btn-secondary h-7 w-7 p-0"
                        aria-label="缩小目标文档"
                      >
                        <Minus className="w-3.5 h-3.5" />
                      </button>
                      <span className="wb-num text-[12.5px] w-11 text-center">{newZoom}%</span>
                      <button
                        type="button"
                        onClick={() => adjustZoom('new', 15)}
                        className="wb-btn-secondary h-7 w-7 p-0"
                        aria-label="放大目标文档"
                      >
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <PdfPageCanvas
                    pdf={newPdf}
                    pageNumber={currentPage}
                    zoom={newZoom}
                    diffs={visibleDiffs}
                    side="new"
                    selectedDiffId={selectedDiffId}
                    onSelectDiff={setSelectedDiffId}
                    scrollRef={newScrollRef}
                    onScrollSync={(t, l) => handleSyncScroll('new', t, l)}
                  />
                </div>

                {/* Right Pane: Diff List (STRICTLY EMPTY before comparison finishes) */}
                <aside className="border border-border-subtle bg-white/45 flex flex-col h-[638px]">
                  <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between">
                    <span className="text-[14px] font-semibold text-ink-900">差异定位清单</span>
                    {showSidebarDiffs && (
                      <span className="wb-num text-[12.5px] text-ink-600">{visibleDiffs.length} 条</span>
                    )}
                  </div>

                  <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
                    {!showSidebarDiffs ? null : visibleDiffs.length === 0 ? (
                      <div className="py-12 text-center space-y-2">
                        <CheckCircle2 className="w-6 h-6 text-success mx-auto" />
                        <div className="text-[14px] font-medium text-ink-900">未发现实质性差异</div>
                        <div className="wb-meta text-[12.5px]">当前比对范围内双版文档内容一致</div>
                      </div>
                    ) : (
                      visibleDiffs.map((diff) => {
                        const selected = selectedDiffId === diff.id;
                        return (
                          <div
                            key={diff.id}
                            onClick={() => {
                              setSelectedDiffId(diff.id);
                              const targetPage = diff.pageOld || diff.pageNew;
                              if (targetPage) setCurrentPage(targetPage);
                            }}
                            className={`p-3 border cursor-pointer transition-colors space-y-2 ${
                              selected
                                ? 'border-brand-600 bg-brand-50/50'
                                : 'border-border-subtle bg-white/70 hover:border-brand-400'
                            }`}
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="text-[13.5px] font-medium text-ink-900 leading-snug">
                                {diff.title}
                              </div>
                              <span
                                className={`wb-badge shrink-0 ${
                                  diff.exempted
                                    ? 'wb-badge-neutral'
                                    : diff.noiseTier === 'critical' || diff.noiseTier === 'substantive'
                                      ? 'wb-badge-danger'
                                      : diff.noiseTier === 'review'
                                        ? 'wb-badge-brand'
                                        : 'wb-badge-neutral'
                                }`}
                              >
                                {diff.exempted
                                  ? '已豁免'
                                  : diff.category === 'object'
                                    ? 'PDF 对象差异'
                                    : diff.noiseTier === 'informational'
                                      ? '提示项'
                                      : diff.noiseTier === 'critical'
                                        ? '致命'
                                        : '差异'}
                              </span>
                            </div>

                            <div className="space-y-1.5 text-[12.5px]">
                              <div className="bg-surface-2/80 px-2.5 py-1.5 border border-border-subtle">
                                <span className="wb-mono text-ink-400 mr-1.5">基准</span>
                                <span className="text-ink-900 break-words">{diff.oldText}</span>
                              </div>
                              <div className="bg-surface-2/80 px-2.5 py-1.5 border border-border-subtle">
                                <span className="wb-mono text-ink-400 mr-1.5">目标</span>
                                <span className="text-ink-900 break-words">{diff.newText}</span>
                              </div>
                            </div>

                            <div className="flex items-center justify-between pt-1">
                              <span className="wb-mono text-[12px] text-ink-400">
                                页码：P{diff.pageOld ?? '—'} → P{diff.pageNew ?? '—'}
                              </span>
                              {!diff.exempted && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    handleQuickExemptDiff(diff);
                                  }}
                                  className="text-[12px] text-brand-700 hover:underline bg-transparent border-0 cursor-pointer p-0"
                                >
                                  快捷豁免
                                </button>
                              )}
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                </aside>
              </div>
            ) : viewMode === 'reflow' ? (
              <div className="wb-glass-well p-6 space-y-4">
                <div className="flex items-center gap-2 text-ink-900 font-medium">
                  <Layers className="w-4 h-4 text-brand-600" />
                  <span>跨页重排与页间关联拓扑</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {Array.from({ length: maxPages }, (_, idx) => idx + 1).map((p) => {
                    const pageDiffCount = visibleDiffs.filter(
                      (d) => !d.exempted && (d.pageOld === p || d.pageNew === p)
                    ).length;
                    return (
                      <button
                        key={p}
                        type="button"
                        onClick={() => {
                          setCurrentPage(p);
                          setViewMode('dual');
                        }}
                        className={`px-3 py-2 border text-[13px] cursor-pointer transition-colors ${
                          pageDiffCount > 0
                            ? 'border-danger-border bg-danger-soft text-danger'
                            : 'border-border-subtle bg-white/70 text-ink-800 hover:border-brand-400'
                        }`}
                      >
                        <span className="wb-mono">P{p} ↔ P{p}</span>
                        {showSidebarDiffs && (
                          <span className="ml-2 text-[12px]">
                            {pageDiffCount > 0 ? `${pageDiffCount} 处差异` : '一致'}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div className="wb-glass-well p-10 text-center space-y-2">
                <ShieldAlert className="w-6 h-6 text-brand-600 mx-auto" />
                <div className="text-[15px] font-medium text-ink-900">
                  第 {currentPage} 页处于 native_roi_fast 原生矢量健康通道
                </div>
                <p className="wb-meta max-w-lg mx-auto m-0">
                  当前页未触发全页 96 DPI 像素热力图升格。检测到扫描图像、矢量遮挡或版面位移时，系统将自动渲染热力图证据。
                </p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Module 5: Core Fields Matrix */}
      {showSidebarDiffs && (
        <section ref={matrixRef} className="glass-panel">
          <div className="px-6 py-4 border-b border-border-subtle flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <h3 className="wb-subtitle m-0">核心字段对照矩阵</h3>
              <span className="wb-badge wb-badge-success">
                一致 {coreChecks.filter((c) => c.status === 'MATCH').length}
              </span>
              <span className="wb-badge wb-badge-danger">
                差异 {coreChecks.filter((c) => c.status === 'DIFF').length}
              </span>
              <span className="wb-badge wb-badge-neutral">
                已豁免 {coreChecks.filter((c) => c.status === 'EXEMPTED').length}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <input
                type="text"
                value={matrixQuery}
                onChange={(e) => setMatrixQuery(e.target.value)}
                placeholder="筛选核心字段或值"
                className="wb-input h-9 w-48"
              />
              <GlassRadioGroup
                ariaLabel="核心字段筛选"
                value={matrixFilter}
                onChange={setMatrixFilter}
                options={[
                  { value: 'all', label: '全部' },
                  { value: 'diff', label: '仅看差异' },
                  { value: 'exempted', label: '已豁免' },
                ]}
              />
              <button
                type="button"
                onClick={() => onNavigate('/verification-records')}
                className="wb-btn-secondary h-9"
              >
                前往验收台账
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[14px]">
              <thead>
                <tr className="bg-surface-2/80 border-b border-border-strong text-[13px] text-ink-600">
                  <th className="py-3 px-4 font-semibold w-14">关注</th>
                  <th className="py-3 px-4 font-semibold">字段名称</th>
                  <th className="py-3 px-4 font-semibold">基准文档</th>
                  <th className="py-3 px-4 font-semibold">目标文档</th>
                  <th className="py-3 px-4 font-semibold">核对状态</th>
                  <th className="py-3 px-4 font-semibold text-right">操作</th>
                </tr>
              </thead>
              <tbody>
                {filteredCoreChecks.map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => {
                      if (row.page) {
                        setCurrentPage(row.page);
                        viewerRef.current?.scrollIntoView({ behavior: 'smooth' });
                      }
                    }}
                    className="border-b border-border-subtle hover:bg-brand-50/35 cursor-pointer"
                  >
                    <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={row.focused}
                        onChange={() =>
                          setCoreChecks((prev) =>
                            prev.map((c) => (c.id === row.id ? { ...c, focused: !c.focused } : c))
                          )
                        }
                        className="accent-brand-600 w-4 h-4"
                      />
                    </td>
                    <td className="py-3.5 px-4 font-medium text-ink-900">
                      {row.fieldName}
                      <span className="ml-2 wb-meta text-[12px]">{row.group}</span>
                    </td>
                    <td className="py-3.5 px-4 wb-data">{row.oldValue}</td>
                    <td className="py-3.5 px-4 wb-data">{row.newValue}</td>
                    <td className="py-3.5 px-4">
                      <span
                        className={`wb-badge ${
                          row.status === 'MATCH'
                            ? 'wb-badge-success'
                            : row.status === 'DIFF'
                              ? 'wb-badge-danger'
                              : 'wb-badge-neutral'
                        }`}
                      >
                        {row.status === 'MATCH'
                          ? '一致'
                          : row.status === 'DIFF'
                            ? '存在差异'
                            : row.status === 'EXEMPTED'
                              ? '已豁免'
                              : '未检出'}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      {row.status === 'DIFF' ? (
                        <button
                          type="button"
                          onClick={() => handleQuickExemptCore(row)}
                          className="wb-btn-secondary h-7 px-2.5 text-[12.5px]"
                        >
                          <RotateCcw className="w-3 h-3" />
                          <span>快捷豁免</span>
                        </button>
                      ) : (
                        <span className="wb-meta text-[12.5px]">{row.page ? `第 ${row.page} 页` : '—'}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Module 6: Bottom Terminal Telemetry & Audit Strip */}
      <section className="glass-panel px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <Terminal className="w-4 h-4 text-brand-600 shrink-0" />
          <span className="wb-mono text-[13px] text-ink-700 truncate">{lastLogLine}</span>
        </div>
        <button type="button" onClick={onOpenAudit} className="wb-btn-secondary h-8 px-3 text-[13px]">
          查看操作审计
        </button>
      </section>
    </div>
  );
}

function verdictToText(v: ConsistencyVerdict): string {
  switch (v) {
    case 'IDLE':
      return '待上传';
    case 'SINGLE_SIDE':
      return '单边预核对';
    case 'READY':
      return '待比对';
    case 'RUNNING':
      return '比对中…';
    case 'PASS':
      return '一致';
    case 'FAIL':
      return '不一致';
    case 'REVIEW_REQUIRED':
      return '需复核';
    case 'INCOMPLETE':
      return '无法判定';
  }
}

function verdictColorClass(v: ConsistencyVerdict): string {
  if (v === 'PASS') return 'text-success';
  if (v === 'FAIL' || v === 'REVIEW_REQUIRED' || v === 'INCOMPLETE' || v === 'SINGLE_SIDE') return 'text-danger';
  if (v === 'RUNNING') return 'text-brand-600';
  return 'text-ink-900';
}
