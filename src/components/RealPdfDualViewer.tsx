import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ContractFieldDiff,
  DomesticVisionProviderInfo,
  PageComparisonSummary,
  PageLineDiff,
  ParsedXmlDataset,
  QuickExemptDraft,
  ThreeWayFieldCheck,
  UploadedPdfDoc,
} from '../types/contract';
import { PdfBBoxPct, PdfCompareDiff, PdfCompareTask } from '../types/pdfCompare';
import { AnnotatedPdfCompareDiff } from '../utils/ignoreRules';
import { QuickExemptControl } from './QuickExemptControl';
import { GlassIconBadge } from './DirectoryPrimitives';
import { GlassRadioGroup } from './GlassRadioGroup';
import { CtaArrowButton } from './CtaArrowButton';
import { apiUrl } from '../utils/api';
import { ContractPageCanvas } from './ContractPageCanvas';
import {
  AiPageAuditState,
  PageElementsInspector,
} from './PageElementsInspector';
import { comparePageElements } from '../utils/pageElements';
import {
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  FileCheck2,
  AlertTriangle,
  Columns2,
  AlignLeft,
  CheckCircle2,
  XCircle,
  FileText,
  Layers,
  LayoutGrid,
  ChevronDown,
  ChevronUp,
  BookmarkCheck,
} from 'lucide-react';

interface PdfHighlight {
  id: string;
  box: PdfBBoxPct;
  selected: boolean;
  side: 'old' | 'new';
}

interface PdfCanvasViewProps {
  doc: UploadedPdfDoc;
  pageNumber: number;
  zoom: number;
  label: string;
  compact?: boolean;
  highlights?: PdfHighlight[];
  onHighlight?: (id: string) => void;
  scrollRef?: React.RefObject<HTMLDivElement | null>;
  onScroll?: () => void;
}

const PdfCanvasView: React.FC<PdfCanvasViewProps> = ({
  doc,
  pageNumber,
  zoom,
  label,
  compact = false,
  highlights = [],
  onHighlight,
  scrollRef,
  onScroll,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [rendering, setRendering] = useState<boolean>(false);

  const clampedPage = Math.min(Math.max(1, pageNumber), doc.pageCount);

  useEffect(() => {
    let cancelled = false;
    const canvas = canvasRef.current;
    if (!canvas) return;

    setRendering(true);
    setRenderError(null);

    import('../utils/pdfBrowser')
      .then(({ renderPdfPageToCanvas }) =>
        renderPdfPageToCanvas(
          doc.arrayBuffer,
          clampedPage,
          canvas,
          (compact ? 1.15 : 1.35) * (zoom / 100)
        )
      )
      .then(() => {
        if (!cancelled) setRendering(false);
      })
      .catch((err) => {
        if (!cancelled) {
          setRendering(false);
          setRenderError(
            err instanceof Error ? err.message : 'PDF页面渲染失败'
          );
        }
      });

    return () => {
      cancelled = true;
    };
  }, [doc, clampedPage, zoom, compact]);

  return (
    <div
      className={`wb-glass-card overflow-hidden relative flex flex-col ${
        compact ? 'min-h-[380px] max-h-[520px]' : 'min-h-[540px]'
      }`}
    >
      {pageNumber > doc.pageCount && (
        <div className="px-3 py-1.5 bg-warning-soft border-b border-warning-line text-[12px] text-warning wb-num">
          注意：该 PDF 共 {doc.pageCount} 页，当前展示末页（第 {clampedPage} 页）
        </div>
      )}
      {renderError ? (
        <div className="p-8 text-center text-[13px] text-danger">
          {renderError}
        </div>
      ) : (
        <div
          ref={scrollRef}
          onScroll={onScroll}
          className="relative flex-1 bg-surface-2/60 flex items-start justify-center p-2.5 overflow-auto"
        >
          {rendering && (
            <div className="absolute inset-0 bg-white/55 backdrop-blur-xs flex items-center justify-center text-[13px] text-ink-600 z-10 wb-num">
              正在渲染 {label} 第 {clampedPage} 页...
            </div>
          )}
          <div className="relative w-full">
            <canvas
              ref={canvasRef}
              aria-label={`${label} 第 ${clampedPage} 页画布`}
              className="max-w-full h-auto shadow-xs border border-border-subtle bg-surface-0"
            />
            {highlights.length > 0 && (
              <div className="absolute inset-0 pointer-events-none">
                {highlights.map((item) => {
                  const width = Math.min(Math.max(item.box.w, 1.2), Math.max(1.2, 100 - item.box.x));
                  const height = Math.min(Math.max(item.box.h, 1.2), Math.max(1.2, 100 - item.box.y));
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className={`absolute pointer-events-auto rounded-[2px] ${
                        item.selected ? 'ring-2 ring-brand-600' : ''
                      } border border-danger`}
                      style={{
                        left: `${item.box.x}%`,
                        top: `${item.box.y}%`,
                        width: `${width}%`,
                        height: `${height}%`,
                        background:
                          'color-mix(in srgb, var(--color-danger) 18%, transparent)',
                      }}
                      aria-label={`${label} 差异 ${item.id}`}
                      onClick={() => onHighlight?.(item.id)}
                    />
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

interface RealPdfDualViewerProps {
  parsedXml: ParsedXmlDataset;
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  checks: ThreeWayFieldCheck[];
  diffs: ContractFieldDiff[];
  lineDiffs: PageLineDiff[];
  selectedDiffId: string | null;
  engineTask?: PdfCompareTask | null;
  enginePhase?: 'idle' | 'running' | 'succeeded' | 'failed';
  engineError?: string | null;
  visionConfigured: boolean;
  modelPlatformConfigured: boolean;
  modelPlatformModel: string;
  visionProviders: DomesticVisionProviderInfo[];
  ocrInProgress: {
    active: boolean;
    current: number;
    total: number;
    label: string;
  };
  ocrError: string | null;
  aiAuditMap: Record<number, AiPageAuditState>;
  onSelectDiff: (id: string) => void;
  onRecognizeSinglePage: (pageNumber: number) => void;
  onVerifySinglePage: (pageNumber: number) => void;
  onOneClickVerify: () => void;
  onSaveVerificationRecord?: () => void;
  onGoToRecords?: () => void;
  onQuickExempt?: (draft: QuickExemptDraft) => Promise<void>;
  focusFields?: string[];
  onToggleFocusField?: (fieldKey: string) => void;
  onActivePageChange?: (pageNumber: number) => void;
}

export const RealPdfDualViewer: React.FC<RealPdfDualViewerProps> = ({
  parsedXml,
  oldPdf,
  newPdf,
  checks,
  diffs,
  lineDiffs,
  selectedDiffId,
  engineTask = null,
  enginePhase = 'idle',
  engineError = null,
  visionConfigured,
  modelPlatformConfigured,
  modelPlatformModel,
  visionProviders,
  ocrInProgress,
  ocrError,
  aiAuditMap,
  onSelectDiff,
  onRecognizeSinglePage,
  onVerifySinglePage,
  onOneClickVerify,
  onSaveVerificationRecord,
  onGoToRecords,
  onQuickExempt,
  focusFields,
  onToggleFocusField,
  onActivePageChange,
}) => {
  const [showExemptedDiffs, setShowExemptedDiffs] = useState(false);
  const [matrixFilter, setMatrixFilter] = useState<
    'ALL' | 'BLOCKER' | 'WARNING' | 'PASS' | 'EXEMPTED'
  >('ALL');
  const maxPages = Math.max(
    oldPdf?.pageCount ?? 0,
    newPdf?.pageCount ?? 0,
    1
  );
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [rightPage, setRightPage] = useState<number | null>(null);
  const [zoom, setZoom] = useState<number>(100);
  const [overlayMode, setOverlayMode] = useState<'raw' | 'highlight' | 'heatmap'>('highlight');
  const showDiffOverlay = overlayMode === 'highlight';
  const leftScrollRef = useRef<HTMLDivElement | null>(null);
  const rightScrollRef = useRef<HTMLDivElement | null>(null);
  const scrollLock = useRef(false);
  const [subView, setSubView] = useState<'elements' | 'canvas' | 'textDiff'>(
    'elements'
  );
  const [showPageMap, setShowPageMap] = useState<boolean>(true);
  const [showCanvasPreview, setShowCanvasPreview] = useState<boolean>(true);
  const [pageFilter, setPageFilter] = useState<
    'ALL' | 'PENDING_OCR' | 'HYBRID_PENDING' | 'DONE' | 'DIFF'
  >('ALL');

  useEffect(() => {
    if (currentPage > maxPages) setCurrentPage(1);
  }, [maxPages, currentPage]);

  useEffect(() => {
    onActivePageChange?.(currentPage);
  }, [currentPage, onActivePageChange]);

  const matchedRightPage = useMemo(() => {
    const match = engineTask?.pageMatches.find(
      (item) => item.confident && item.relation === 'one_to_one' && item.oldPage === currentPage
    );
    return match?.newPage ?? currentPage;
  }, [engineTask, currentPage]);
  const shownRightPage = rightPage ?? matchedRightPage;

  const engineRef = useRef(engineTask);
  engineRef.current = engineTask;
  useEffect(() => {
    const task = engineRef.current;
    if (!selectedDiffId || !task) return;
    const diff = task.diffs.find((item) => item.id === selectedDiffId);
    if (!diff) return;
    setSubView('canvas');
    if (diff.oldPage) setCurrentPage(diff.oldPage);
    setRightPage(diff.newPage);
  }, [selectedDiffId, engineTask?.id]);

  const syncScroll = (source: 'left' | 'right') => {
    if (scrollLock.current) return;
    const from = source === 'left' ? leftScrollRef.current : rightScrollRef.current;
    const to = source === 'left' ? rightScrollRef.current : leftScrollRef.current;
    if (!from || !to) return;
    scrollLock.current = true;
    const maxFromY = from.scrollHeight - from.clientHeight;
    const maxToY = to.scrollHeight - to.clientHeight;
    to.scrollTop = maxFromY > 0 ? (from.scrollTop / maxFromY) * maxToY : 0;
    const maxFromX = from.scrollWidth - from.clientWidth;
    const maxToX = to.scrollWidth - to.clientWidth;
    to.scrollLeft = maxFromX > 0 ? (from.scrollLeft / maxFromX) * maxToX : 0;
    requestAnimationFrame(() => {
      scrollLock.current = false;
    });
  };

  const highlightsFor = (side: 'old' | 'new', pageNumber: number): PdfHighlight[] => {
    if (!showDiffOverlay || !engineTask) return [];
    return (engineTask.diffs as AnnotatedPdfCompareDiff[]).flatMap((diff) => {
      if (diff.exempted) return [];
      const page = side === 'old' ? diff.oldPage : diff.newPage;
      const box = side === 'old' ? diff.oldBBox : diff.newBBox;
      if (page !== pageNumber || !box) return [];
      return [{ id: diff.id, box, selected: diff.id === selectedDiffId, side }];
    });
  };

  const goToPage = (page: number) => {
    setCurrentPage(page);
    setRightPage(null);
  };

  // Group backend PyMuPDF engine diffs by page so page index & per-page inspector show concrete diffs
  const engineDiffsByPage = useMemo(() => {
    const map = new Map<number, AnnotatedPdfCompareDiff[]>();
    if (!engineTask?.diffs) return map;
    for (const d of engineTask.diffs as AnnotatedPdfCompareDiff[]) {
      const pages = new Set<number>();
      if (d.oldPage != null && d.oldPage > 0) pages.add(d.oldPage);
      if (d.newPage != null && d.newPage > 0) pages.add(d.newPage);
      for (const pg of pages) {
        const arr = map.get(pg) || [];
        arr.push(d);
        map.set(pg, arr);
      }
    }
    return map;
  }, [engineTask]);

  const currentEngineDiffs = useMemo(
    () => engineDiffsByPage.get(currentPage) || [],
    [engineDiffsByPage, currentPage]
  );

  // Precompute per-page summaries across all 1..maxPages
  const allPageComparisons: PageComparisonSummary[] = useMemo(() => {
    const list: PageComparisonSummary[] = [];
    const useAuthoritativeBackend = enginePhase === 'succeeded' && Boolean(engineTask);
    for (let p = 1; p <= maxPages; p++) {
      const oldEl = oldPdf?.pages.find((pg) => pg.pageNumber === p)?.elements;
      const newEl = newPdf?.pages.find((pg) => pg.pageNumber === p)?.elements;
      const baseCmp = comparePageElements(p, oldEl, newEl, parsedXml);
      const engDiffs = (engineDiffsByPage.get(p) || []).filter((d) => !d.exempted);
      list.push({
        ...baseCmp,
        diffCount: useAuthoritativeBackend ? engDiffs.length : baseCmp.diffCount + engDiffs.length,
        blockerCount: useAuthoritativeBackend
          ? engDiffs.filter((d) => d.risk === 'high' || d.risk === 'medium').length
          : baseCmp.blockerCount +
            engDiffs.filter((d) => d.risk === 'high' || d.risk === 'medium').length,
      });
    }
    return list;
  }, [maxPages, oldPdf, newPdf, parsedXml, engineDiffsByPage, enginePhase, engineTask]);

  const currentComparison =
    allPageComparisons[currentPage - 1] ||
    comparePageElements(currentPage, undefined, undefined, parsedXml);

  const currentOldPage = oldPdf?.pages.find(
    (p) => p.pageNumber === currentPage
  );
  const currentNewPage = newPdf?.pages.find(
    (p) => p.pageNumber === currentPage
  );

  // Merge OCR text lines if available for line diff mode
  const currentOldLines = useMemo(() => {
    const text =
      currentOldPage?.elements?.fullText || currentOldPage?.fullText || '';
    return text
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean);
  }, [currentOldPage]);

  const currentNewLines = useMemo(() => {
    const text =
      currentNewPage?.elements?.fullText || currentNewPage?.fullText || '';
    return text
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean);
  }, [currentNewPage]);

  const currentPageLineDiffs = useMemo(() => {
    if (!oldPdf || !newPdf) {
      return lineDiffs.filter((ld) => ld.pageNumber === currentPage);
    }
    const maxLen = Math.max(currentOldLines.length, currentNewLines.length);
    const out: PageLineDiff[] = [];
    for (let i = 0; i < maxLen; i++) {
      const o = currentOldLines[i] || '';
      const n = currentNewLines[i] || '';
      if (o.replace(/\s+/g, '') === n.replace(/\s+/g, '')) continue;
      out.push({
        pageNumber: currentPage,
        lineIndex: i + 1,
        oldLine: o,
        newLine: n,
        xmlMatched: false,
        diffType: o && !n ? 'ONLY_OLD' : !o && n ? 'ONLY_NEW' : 'CHANGED',
      });
    }
    return out;
  }, [oldPdf, newPdf, lineDiffs, currentPage, currentOldLines, currentNewLines]);

  const pageRailData = useMemo(() => {
    const pageEntries = allPageComparisons.map((cmp) => {
      const oEl = oldPdf?.pages.find((p) => p.pageNumber === cmp.pageNumber)?.elements;
      const nEl = newPdf?.pages.find((p) => p.pageNumber === cmp.pageNumber)?.elements;
      const anyPendingOcr = Boolean(oEl?.needsVisionOcr || nEl?.needsVisionOcr);
      const anySealPage = Boolean(
        oEl?.recognitionMode === 'SEAL_PAGE' ||
          oEl?.recognitionMode === 'HYBRID_PENDING' ||
          nEl?.recognitionMode === 'SEAL_PAGE' ||
          nEl?.recognitionMode === 'HYBRID_PENDING'
      );
      const anyAiDone = Boolean(
        oEl?.recognitionMode === 'VISION_OCR' ||
          oEl?.recognitionMode === 'HYBRID' ||
          oEl?.recognitionMode === 'LOCAL_OCR' ||
          nEl?.recognitionMode === 'VISION_OCR' ||
          nEl?.recognitionMode === 'HYBRID' ||
          nEl?.recognitionMode === 'LOCAL_OCR'
      );
      const statusGroup: 'PENDING_OCR' | 'SEAL_PAGE' | 'OCR_DONE' | 'VECTOR_TEXT' =
        anyPendingOcr
          ? 'PENDING_OCR'
          : anySealPage
          ? 'SEAL_PAGE'
          : anyAiDone
          ? 'OCR_DONE'
          : 'VECTOR_TEXT';

      return { cmp, statusGroup };
    });

    const counts = {
      all: pageEntries.length,
      pendingOcr: pageEntries.filter((e) => e.statusGroup === 'PENDING_OCR').length,
      sealPage: pageEntries.filter((e) => e.statusGroup === 'SEAL_PAGE').length,
      done: pageEntries.filter(
        (e) => e.statusGroup === 'VECTOR_TEXT' || e.statusGroup === 'OCR_DONE'
      ).length,
      diff: pageEntries.filter((e) => e.cmp.diffCount > 0).length,
    };

    const visibleEntries = pageEntries.filter((e) => {
      if (pageFilter === 'PENDING_OCR') return e.statusGroup === 'PENDING_OCR';
      if (pageFilter === 'HYBRID_PENDING') return e.statusGroup === 'SEAL_PAGE';
      if (pageFilter === 'DONE')
        return e.statusGroup === 'VECTOR_TEXT' || e.statusGroup === 'OCR_DONE';
      if (pageFilter === 'DIFF') return e.cmp.diffCount > 0;
      return true;
    });

    const totalCount = Math.max(1, counts.all);
    const ocrDoneCount = pageEntries.filter((e) => e.statusGroup === 'OCR_DONE').length;
    const vectorCount = pageEntries.filter((e) => e.statusGroup === 'VECTOR_TEXT').length;

    return { counts, visibleEntries, totalCount, ocrDoneCount, vectorCount };
  }, [allPageComparisons, oldPdf, newPdf, pageFilter]);

  const matrixStats = useMemo(() => {
    const classify = (chk: ThreeWayFieldCheck) => {
      if (chk.exempted) return 'EXEMPTED' as const;
      if (chk.status === 'NEW_PLATFORM_ERR' || chk.status === 'BOTH_DIFF') return 'BLOCKER' as const;
      if (
        chk.status === 'OLD_PLATFORM_DIFF' ||
        chk.status === 'XML_ONLY' ||
        (!chk.oldPdfValue && !chk.newPdfValue)
      ) {
        return 'WARNING' as const;
      }
      return 'PASS' as const;
    };
    const counts = { all: checks.length, blocker: 0, warning: 0, pass: 0, exempted: 0 };
    for (const c of checks) {
      const k = classify(c);
      if (k === 'BLOCKER') counts.blocker += 1;
      else if (k === 'WARNING') counts.warning += 1;
      else if (k === 'EXEMPTED') counts.exempted += 1;
      else counts.pass += 1;
    }
    const filtered = checks.filter((c) => {
      if (matrixFilter === 'ALL') return true;
      return classify(c) === matrixFilter;
    });
    return { counts, filtered };
  }, [checks, matrixFilter]);

  return (
    <div className="space-y-8 sm:space-y-9">
      {/* Module 4: Full-Width Dual-Screen PDF Original Canvas */}
      <section aria-label="双屏 PDF 原件画布" className="dir-sheet wb-studio-frame wb-sheet-pad space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="wb-subtitle">双屏 PDF 原件画布</h2>
          <div className="flex flex-wrap items-center gap-2.5">
            {ocrInProgress.active && (
              <span className="wb-badge wb-badge-brand">
                {ocrInProgress.label || '正在自动识别图片页 OCR...'}
              </span>
            )}
            {enginePhase === 'running' ? (
              <span className="wb-meta text-brand-700 font-medium">全量对比引擎扫描中...</span>
            ) : engineError ? (
              <span className="wb-meta text-danger font-medium">{engineError}</span>
            ) : null}
          </div>
        </div>

        {/* Toolbar — unified 40px frosted control rhythm */}
        <div className="wb-glass-well p-4 flex flex-wrap items-center justify-between gap-3.5">
          <div className="flex items-center gap-3 flex-wrap">
            <span className="wb-meta wb-num whitespace-nowrap">
              PDF页码 (共 {maxPages} 页):
            </span>
            <div className="wb-seg h-10 items-stretch">
              <button
                type="button"
                onClick={() => goToPage(Math.max(1, currentPage - 1))}
                disabled={currentPage === 1}
                className="wb-chip h-full min-w-9 px-2"
                aria-label="上一页"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>

              <select
                aria-label="选择PDF页码"
                value={currentPage}
                onChange={(e) => goToPage(Number(e.target.value))}
                className="wb-num h-full min-w-[200px] max-w-[min(100%,380px)] bg-transparent text-ink-900 text-[14px] font-medium px-3 focus:outline-hidden cursor-pointer"
              >
                {allPageComparisons.map((cmp) => (
                  <option key={cmp.pageNumber} value={cmp.pageNumber}>
                    第 {cmp.pageNumber} 页 · {cmp.sectionName}
                    {cmp.diffCount > 0 ? ` (${cmp.diffCount}项差异)` : ''}
                  </option>
                ))}
              </select>

              <button
                type="button"
                onClick={() => goToPage(Math.min(maxPages, currentPage + 1))}
                disabled={currentPage === maxPages}
                className="wb-chip h-full min-w-9 px-2"
                aria-label="下一页"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <button
              type="button"
              onClick={() => setShowPageMap((s) => !s)}
              className="wb-btn-secondary"
            >
              <LayoutGrid className="w-4 h-4 text-brand-600" />
              <span>{showPageMap ? '收起页码索引轨' : '展开页码索引轨'}</span>
            </button>
          </div>

          {/* Sub view switcher (Scheme 03) */}
          <GlassRadioGroup
            ariaLabel="双屏比对视图模式"
            tall
            value={subView}
            onChange={(val) => setSubView(val)}
            options={[
              {
                value: 'elements',
                label: (
                  <span className="inline-flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5" />
                    <span>逐页原件与差异</span>
                  </span>
                ),
              },
              {
                value: 'canvas',
                label: (
                  <span className="inline-flex items-center gap-1.5">
                    <Columns2 className="w-3.5 h-3.5" />
                    <span>双屏画布对照</span>
                  </span>
                ),
              },
              {
                value: 'textDiff',
                label: (
                  <span className="inline-flex items-center gap-1.5">
                    <AlignLeft className="w-3.5 h-3.5" />
                    <span>文本行 Diff</span>
                  </span>
                ),
              },
            ]}
          />

          {/* Zoom */}
          <div className="wb-seg h-10 items-center gap-1 px-1">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(70, z - 15))}
              className="wb-chip h-8 w-8 p-0"
              aria-label="缩小"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="w-12 text-center wb-num text-[13.5px] font-medium text-ink-800">
              {zoom}%
            </span>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(145, z + 15))}
              className="wb-chip h-8 w-8 p-0"
              aria-label="放大"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>

          <GlassRadioGroup
            ariaLabel="画布叠加对比模式"
            tall
            value={overlayMode}
            onChange={(val) => setOverlayMode(val)}
            options={[
              { value: 'raw', label: '原始页面' },
              { value: 'highlight', label: '差异高亮' },
              {
                value: 'heatmap',
                label: '差异热力图',
                disabled: !engineTask?.visualPages?.length,
                title: engineTask?.visualPages?.length
                  ? '配准前热力图在左，配准后在右。偏移不会被配准结果抹掉。'
                  : '当前任务还没有视觉热力图',
              },
            ]}
          />
        </div>

        {/* Page Status Filter Bar */}
        {showPageMap && (
          <div className="border-y border-border-subtle/80 py-2.5 flex flex-wrap items-center justify-between gap-3">
            <GlassRadioGroup
              ariaLabel="页码状态筛选"
              numeric
              value={pageFilter}
              onChange={(val) => setPageFilter(val)}
              options={[
                { value: 'ALL' as const, label: `全部 (${pageRailData.counts.all})` },
                ...(pageRailData.counts.pendingOcr > 0
                  ? [{ value: 'PENDING_OCR' as const, label: `图片OCR中 (${pageRailData.counts.pendingOcr})` }]
                  : []),
                { value: 'HYBRID_PENDING' as const, label: `印章页 (${pageRailData.counts.sealPage})` },
                { value: 'DONE' as const, label: `已完成 (${pageRailData.counts.done})` },
                { value: 'DIFF' as const, label: `含差异 (${pageRailData.counts.diff})` },
              ]}
            />
            <div className="w-full sm:w-52 h-2 overflow-hidden rounded-none bg-surface-3 flex shrink-0">
              <div
                className="wb-bar-grow-x h-full bg-success transition-all"
                style={{ width: `${(pageRailData.vectorCount / pageRailData.totalCount) * 100}%` }}
                title={`矢量就绪: ${pageRailData.vectorCount} 页`}
              />
              <div
                className="wb-bar-grow-x h-full bg-brand-600 transition-all"
                style={{ width: `${(pageRailData.ocrDoneCount / pageRailData.totalCount) * 100}%` }}
                title={`AI/OCR 完成: ${pageRailData.ocrDoneCount} 页`}
              />
              <div
                className="wb-bar-grow-x h-full bg-warning transition-all"
                style={{
                  width: `${((pageRailData.counts.sealPage + pageRailData.counts.pendingOcr) / pageRailData.totalCount) * 100}%`,
                }}
                title={`印章或待识别: ${pageRailData.counts.sealPage + pageRailData.counts.pendingOcr} 页`}
              />
            </div>
          </div>
        )}

        {/* Main Canvas Area with Left Vertical Scheme 03 Page/Section Index Rail */}
        <div
          className={
            showPageMap
              ? 'grid grid-cols-1 lg:grid-cols-[232px_minmax(0,1fr)] gap-5 items-start'
              : 'space-y-4'
          }
        >
          {showPageMap && (
            <aside
              aria-label="页码与章节快速索引轨"
              className="lg:border-r lg:border-border-strong/70 lg:pr-4 max-h-56 lg:max-h-[640px] overflow-y-auto"
            >
              {pageRailData.visibleEntries.length > 0 ? (
                <GlassRadioGroup
                  ariaLabel="逐页章节索引"
                  orientation="vertical"
                  numeric
                  value={String(currentPage)}
                  onChange={(val) => goToPage(Number(val))}
                  options={pageRailData.visibleEntries.map(({ cmp, statusGroup }) => {
                    const dotColor =
                      statusGroup === 'PENDING_OCR' || statusGroup === 'SEAL_PAGE'
                        ? 'bg-warning'
                        : statusGroup === 'OCR_DONE'
                        ? 'bg-brand-600'
                        : 'bg-success';
                    return {
                      value: String(cmp.pageNumber),
                      title: `第 ${cmp.pageNumber} 页 · ${cmp.sectionName}`,
                      label: (
                        <span className="flex w-full items-center justify-between gap-2 min-w-0">
                          <span className="inline-flex items-center gap-2 min-w-0">
                            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotColor}`} />
                            <span className="wb-num font-semibold shrink-0">P.{cmp.pageNumber}</span>
                            <span className="truncate text-[12.5px] font-normal text-ink-600">
                              {cmp.sectionName}
                            </span>
                          </span>
                          {cmp.diffCount > 0 && (
                            <span className="px-1.5 py-0.5 rounded-[2px] text-[12px] leading-none font-semibold bg-danger text-white shrink-0">
                              {cmp.diffCount}
                            </span>
                          )}
                        </span>
                      ),
                    };
                  })}
                />
              ) : (
                <p className="wb-meta py-4 text-center">当前筛选无匹配页码</p>
              )}
            </aside>
          )}

          <div className="min-w-0 overflow-x-auto space-y-4">
      {/* Main Content */}
      {subView === 'elements' && (
        <div className="space-y-4">
          {/* Collapsible Dual Canvas Preview */}
          <div className="wb-glass-card overflow-hidden">
            <div className="flex items-center justify-between gap-3 px-4 pt-3.5 pb-3 text-[13px]">
              <span className="wb-card-title text-[14px] text-ink-900">
                第 <span className="wb-num">{currentPage}</span> 页原件画面预览（{currentComparison.sectionName}）
              </span>
              <button
                type="button"
                onClick={() => setShowCanvasPreview((s) => !s)}
                className="wb-btn-ghost h-7 px-2.5 text-[13px] text-brand-700"
              >
                {showCanvasPreview ? (
                  <>
                    <span>收起原件画面</span>
                    <ChevronUp className="w-3.5 h-3.5" />
                  </>
                ) : (
                  <>
                    <span>展开原件画面</span>
                    <ChevronDown className="w-3.5 h-3.5" />
                  </>
                )}
              </button>
            </div>

            {showCanvasPreview && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 px-4 pb-4">
                <div className="space-y-1.5">
                  <div className="wb-glass-well flex items-center justify-between px-3 py-1.5 text-[13px] font-semibold text-ink-900">
                    <span className="truncate">
                      【打印服务商 PDF】
                      {oldPdf ? ` ${oldPdf.fileName}` : ' (未上传)'}
                    </span>
                    <span className="wb-num text-[12px] text-ink-600 shrink-0">
                      {oldPdf ? `P.${currentPage}/${oldPdf.pageCount}` : 'DEMO'}
                    </span>
                  </div>
                  {oldPdf ? (
                    <PdfCanvasView
                      doc={oldPdf}
                      pageNumber={currentPage}
                      zoom={zoom}
                      label="打印服务商PDF"
                      compact={true}
                      highlights={highlightsFor('old', currentPage)}
                      onHighlight={onSelectDiff}
                      scrollRef={leftScrollRef}
                      onScroll={() => syncScroll('left')}
                    />
                  ) : (
                    <div className="h-[380px] rounded-none border border-dashed border-border-strong bg-surface-0/30 backdrop-blur-sm flex items-center justify-center wb-meta">
                      未上传打印服务商 PDF
                    </div>
                  )}
                </div>

                <div className="space-y-1.5">
                  <div className="wb-glass-well flex items-center justify-between px-3 py-1.5 text-[13px] font-semibold text-ink-900">
                    <span className="truncate">
                      【打印平台 PDF】
                      {newPdf ? ` ${newPdf.fileName}` : ' (未上传 · 可上传对照)'}
                    </span>
                    <span className="wb-num text-[12px] text-ink-600 shrink-0">
                      {newPdf ? `P.${shownRightPage}/${newPdf.pageCount}` : '待上传'}
                    </span>
                  </div>
                  {newPdf ? (
                    <PdfCanvasView
                      doc={newPdf}
                      pageNumber={shownRightPage}
                      zoom={zoom}
                      label="打印平台PDF"
                      compact={true}
                      highlights={highlightsFor('new', shownRightPage)}
                      onHighlight={onSelectDiff}
                      scrollRef={rightScrollRef}
                      onScroll={() => syncScroll('right')}
                    />
                  ) : (
                    <div className="h-[380px] rounded-none border border-dashed border-border-strong bg-surface-0/30 backdrop-blur-sm flex flex-col items-center justify-center wb-meta p-6 text-center gap-2">
                      <FileText className="w-8 h-8 text-ink-400" />
                      <p>
                        请在上方「打印平台 PDF」上传区域导入新版合同，进行双屏画布与逐页要素比对；
                        <br />
                        当前可在下方查看【旧版基准】第 <span className="wb-num">{currentPage}</span> 页已识别的结构化要素。
                      </p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Backend Engine Per-Page Diff Details */}
          {currentEngineDiffs.length > 0 && (() => {
            const activeEngineDiffs = currentEngineDiffs.filter((d) => !d.exempted);
            const exemptedEngineDiffs = currentEngineDiffs.filter((d) => Boolean(d.exempted));
            const buildDraftFromDiff = (ed: PdfCompareDiff): QuickExemptDraft => {
              const box = ed.newBBox || ed.oldBBox;
              const page = ed.newPage ?? ed.oldPage ?? currentPage;
              if (box) {
                const x1 = Number(Math.max(0, box.x / 100).toFixed(4));
                const y1 = Number(Math.max(0, box.y / 100).toFixed(4));
                const x2 = Number(Math.min(1, (box.x + Math.max(box.w, 1)) / 100).toFixed(4));
                const y2 = Number(Math.min(1, (box.y + Math.max(box.h, 1)) / 100).toFixed(4));
                return {
                  name: `P.${page} 区域豁免`,
                  ruleType: 'region',
                  page,
                  x1,
                  y1,
                  x2: Math.max(x1 + 0.01, x2),
                  y2: Math.max(y1 + 0.01, y2),
                  tolerance: 1,
                  fieldKey: (ed.oldText || ed.newText || '').slice(0, 48),
                  reason: `合理差异 (${ed.diffType})`,
                };
              }
              return {
                name: `字段/文本豁免`,
                ruleType: 'field',
                fieldKey: (ed.oldText || ed.newText || ed.diffType).slice(0, 60),
                reason: `合理文本差异`,
              };
            };
            return (
              <div className="space-y-2.5">
                {activeEngineDiffs.length > 0 && (
                  <div className="wb-glass-card border-danger-line overflow-hidden">
                    <div className="px-4 py-3 bg-danger-soft/90 border-b border-danger-line flex items-center justify-between gap-2 text-[13px]">
                      <div className="flex items-center gap-2 wb-card-title text-danger">
                        <AlertTriangle className="w-4 h-4 shrink-0" />
                        <span>
                          第 <span className="wb-num">{currentPage}</span> 页版面与文本引擎差异明细（有效 <span className="wb-num">{activeEngineDiffs.length}</span> 处）
                        </span>
                      </div>
                      <span className="wb-meta">
                        点击「画布定位」可高亮，或加入豁免白名单
                      </span>
                    </div>
                    <div className="divide-y divide-border-subtle">
                      {activeEngineDiffs.map((ed) => {
                        const typeLabelMap: Record<string, string> = {
                          business_content: '业务内容差异',
                          text: '文字差异',
                          numeric: '数值差异',
                          table_data: '表格数据差异',
                          graphic: '图形/印章差异',
                          qr: '二维码差异',
                          page_structure: '页面结构差异',
                          layout: '版面差异',
                          technical: '技术/字体差异',
                          undetermined: '待确认差异',
                        };
                        const typeLabel = typeLabelMap[ed.diffType] || '文本/版面差异';
                        const isSelected = ed.id === selectedDiffId;
                        const coordText = ed.oldBBox
                          ? `旧P.${ed.oldPage ?? '—'} (${Math.round(ed.oldBBox.x)}%, ${Math.round(ed.oldBBox.y)}%)`
                          : ed.newBBox
                            ? `新P.${ed.newPage ?? '—'} (${Math.round(ed.newBBox.x)}%, ${Math.round(ed.newBBox.y)}%)`
                            : `旧P.${ed.oldPage ?? '—'} / 新P.${ed.newPage ?? '—'}`;
                        return (
                          <div
                            key={ed.id}
                            className={`p-3.5 text-[13px] space-y-2 transition-colors ${
                              isSelected ? 'bg-brand-50/48' : 'hover:bg-surface-0/30'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2 flex-wrap">
                                <span className="wb-badge wb-badge-danger">{typeLabel}</span>
                                <span className="wb-data text-[12px] text-ink-600">{coordText}</span>
                                <span className="wb-meta">
                                  风险等级：{ed.risk === 'high' ? '高' : ed.risk === 'medium' ? '中' : '低'}
                                </span>
                              </div>
                              <div className="flex items-center gap-1.5 flex-wrap">
                                {(ed.oldBBox || ed.newBBox) && (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      onSelectDiff(ed.id);
                                      setOverlayMode('highlight');
                                      setShowCanvasPreview(true);
                                    }}
                                    className="wb-btn-secondary h-7 px-2.5 text-[12px]"
                                  >
                                    画布定位
                                  </button>
                                )}
                                {onQuickExempt && (
                                  <QuickExemptControl
                                    draft={buildDraftFromDiff(ed)}
                                    onSubmit={onQuickExempt}
                                    compact
                                  />
                                )}
                              </div>
                            </div>
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                              <div className="rounded-none border border-border-subtle bg-surface-0/34 backdrop-blur-sm px-3 py-2 text-ink-900 break-all">
                                <span className="wb-meta text-[12px] block mb-0.5">打印服务商内容</span>
                                <span className="wb-data">{ed.oldText || <em className="text-ink-400">（无对应内容）</em>}</span>
                              </div>
                              <div className="rounded-none border border-danger-line bg-danger-soft/54 backdrop-blur-sm px-3 py-2 text-danger break-all">
                                <span className="text-[12px] text-danger block mb-0.5">打印平台内容</span>
                                <span className="wb-data text-danger">{ed.newText || <em className="text-danger/70">（无对应内容）</em>}</span>
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {exemptedEngineDiffs.length > 0 && (
                  <div className="wb-glass-well overflow-hidden">
                    <button
                      type="button"
                      onClick={() => setShowExemptedDiffs((s) => !s)}
                      className="w-full px-4 py-2.5 flex items-center justify-between text-[13px] text-ink-700 hover:bg-surface-0/24"
                    >
                      <span>
                        本页已豁免差异 <strong className="wb-num">{exemptedEngineDiffs.length}</strong> 处（命中白名单，不计入阻断结论）
                      </span>
                      <span className="wb-meta text-brand-700">
                        {showExemptedDiffs ? '收起审计明细' : '展开审计明细'}
                      </span>
                    </button>
                    {showExemptedDiffs && (
                      <div className="border-t border-border-subtle divide-y divide-border-subtle bg-surface-0/24">
                        {exemptedEngineDiffs.map((ed) => (
                          <div key={ed.id} className="px-4 py-2.5 text-[12px] flex flex-wrap items-center justify-between gap-2">
                            <div className="min-w-0 flex-1 space-y-0.5">
                              <div className="flex items-center gap-2 flex-wrap">
                                <span className="wb-badge">已豁免 · {ed.exemptRuleName || '白名单'}</span>
                                <span className="wb-meta">{ed.exemptReason}</span>
                              </div>
                              <div className="wb-data text-ink-600 truncate">
                                旧：{ed.oldText || '—'} ｜ 新：{ed.newText || '—'}
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })()}

          {/* Backend Engine Per-Page Diff Details ends above; PageElementsInspector rendered as independent Module 5A below */}
        </div>
      )}

      {subView === 'canvas' && overlayMode === 'heatmap' && engineTask && (
        <div id="pdf-dual-canvas" className="wb-glass-well grid grid-cols-1 lg:grid-cols-2 gap-6 p-4 sm:p-5">
          {(() => {
            const visual =
              engineTask.visualPages?.find(
                (item) => item.oldPage === currentPage && item.newPage === shownRightPage
              ) ||
              engineTask.visualPages?.find((item) => item.oldPage === currentPage) ||
              engineTask.visualPages?.[0];
            const before = visual?.heatmapBefore
              ? apiUrl(`/api/v1/pdf-compare/tasks/${engineTask.id}/heatmaps/${visual.heatmapBefore}`)
              : '';
            const after = visual?.heatmapAfter
              ? apiUrl(`/api/v1/pdf-compare/tasks/${engineTask.id}/heatmaps/${visual.heatmapAfter}`)
              : '';
            return (
              <>
                <div className="space-y-2">
                  <p className="wb-meta wb-num font-medium text-ink-900">配准前热力图 · SSIM {visual?.ssimBefore ?? '—'}</p>
                  {before ? (
                    <img src={before} alt="配准前差异热力图" className="w-full rounded-none border border-border-subtle bg-surface-0 shadow-xs" />
                  ) : (
                    <p className="wb-meta">当前页没有配准前热力图。</p>
                  )}
                </div>
                <div className="space-y-2">
                  <p className="wb-meta wb-num font-medium text-ink-900">
                    配准后热力图 · SSIM {visual?.ssimAfter ?? '—'} · 位移 {visual?.shiftDx ?? 0},{visual?.shiftDy ?? 0}
                  </p>
                  {after ? (
                    <img src={after} alt="配准后差异热力图" className="w-full rounded-none border border-border-subtle bg-surface-0 shadow-xs" />
                  ) : (
                    <p className="wb-meta">当前页没有配准后热力图。</p>
                  )}
                </div>
              </>
            );
          })()}
        </div>
      )}

      {subView === 'canvas' && overlayMode !== 'heatmap' && (
        <div id="pdf-dual-canvas" className="wb-glass-well grid grid-cols-1 lg:grid-cols-2 gap-6 p-4 sm:p-5">
          {/* Left: Old PDF */}
          <div className="space-y-2">
            <div className="wb-glass-card flex items-center justify-between px-3 py-2 text-[13px] font-semibold text-ink-900">
              <div className="flex items-center gap-1.5 truncate">
                <FileText className="w-4 h-4 text-ink-700 shrink-0" />
                <span className="truncate">
                  【打印服务商 PDF】
                  {oldPdf ? ` ${oldPdf.fileName}` : ' (未上传，暂示模拟基准)'}
                </span>
              </div>
              <span className="wb-badge wb-num shrink-0">
                {oldPdf ? `${oldPdf.pageCount}P` : 'DEMO'}
              </span>
            </div>

            {oldPdf ? (
              <PdfCanvasView
                doc={oldPdf}
                pageNumber={currentPage}
                zoom={zoom}
                label="打印服务商PDF"
                highlights={highlightsFor('old', currentPage)}
                onHighlight={onSelectDiff}
                scrollRef={leftScrollRef}
                onScroll={() => syncScroll('left')}
              />
            ) : (
              <ContractPageCanvas
                pageNumber={Math.min(currentPage, 4)}
                isNewPlatform={false}
                data={parsedXml}
                diffs={diffs}
                selectedDiffId={selectedDiffId}
                onSelectDiff={onSelectDiff}
                showDiffHighlights={true}
              />
            )}
          </div>

          {/* Right: New PDF */}
          <div className="space-y-2">
            <div className="wb-glass-card flex items-center justify-between px-3 py-2 text-[13px] font-semibold text-ink-900">
              <div className="flex items-center gap-1.5 truncate">
                <FileText className="w-4 h-4 text-ink-700 shrink-0" />
                <span className="truncate">
                  【打印平台 PDF】
                  {newPdf ? ` ${newPdf.fileName}` : ' (未上传，暂示模拟缺陷)'}
                </span>
              </div>
              <span className="wb-badge wb-num shrink-0">
                {newPdf ? `第 ${shownRightPage} / ${newPdf.pageCount} 页` : 'DEMO'}
              </span>
            </div>

            {newPdf ? (
              <PdfCanvasView
                doc={newPdf}
                pageNumber={shownRightPage}
                zoom={zoom}
                label="打印平台PDF"
                highlights={highlightsFor('new', shownRightPage)}
                onHighlight={onSelectDiff}
                scrollRef={rightScrollRef}
                onScroll={() => syncScroll('right')}
              />
            ) : (
              <ContractPageCanvas
                pageNumber={Math.min(currentPage, 4)}
                isNewPlatform={true}
                data={parsedXml}
                diffs={diffs}
                selectedDiffId={selectedDiffId}
                onSelectDiff={onSelectDiff}
                showDiffHighlights={true}
              />
            )}
          </div>
        </div>
      )}

      {subView === 'textDiff' && (
        /* Text Line Diff Mode */
        <div className="wb-glass-card overflow-hidden">
          <div className="px-4 py-3 bg-surface-0/32 border-b border-border-subtle flex items-center justify-between text-[13px]">
            <span className="wb-card-title text-ink-900">
              第 <span className="wb-num">{currentPage}</span> 页（{currentComparison.sectionName}）完整识别文本逐行比对（差异行数：
              <span className="wb-num">{currentPageLineDiffs.length}</span>）
            </span>
            <span className="wb-data text-ink-600">
              旧页行数: {currentOldLines.length} | 新页行数: {currentNewLines.length}
            </span>
          </div>

          {currentPageLineDiffs.length > 0 ? (
            <div className="divide-y divide-border-subtle text-[13px]">
              {currentPageLineDiffs.map((ld, i) => (
                <div
                  key={i}
                  className="grid grid-cols-1 md:grid-cols-12 gap-2.5 p-3.5 hover:bg-surface-0/28"
                >
                  <div className="md:col-span-2 flex items-center gap-2 wb-num">
                    <span className="wb-badge">
                      行 #{ld.lineIndex}
                    </span>
                  </div>
                  <div className="md:col-span-5 bg-surface-0/34 backdrop-blur-sm border border-border-subtle rounded-none p-2.5 wb-data text-ink-900 break-all">
                    <span className="wb-meta text-[12px] block mb-0.5">
                      打印服务商PDF:
                    </span>
                    {ld.oldLine || <em className="text-ink-400">(空行)</em>}
                  </div>
                  <div className="md:col-span-5 bg-danger-soft/54 backdrop-blur-sm border border-danger-line rounded-none p-2.5 wb-data text-danger break-all">
                    <span className="text-[12px] text-danger block mb-0.5">
                      打印平台PDF:
                    </span>
                    {ld.newLine || <em className="text-ink-400">(空行)</em>}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-8 text-center text-[13px] font-medium text-ink-600">
              {enginePhase === 'running'
                ? '后端正在比对。浏览器按页码对齐的行列表为空，不能据此判断两份 PDF 一致。'
                : engineTask?.verdict === '一致'
                  ? '后端在已验证的原生文本范围内没有发现文字差异。这不是整份合同的绝对一致。'
                  : engineTask
                    ? `后端结论是「${engineTask.verdict}」。当前页的浏览器行对齐没有列出差异，不能单独当成一致。`
                    : oldPdf && newPdf
                      ? '两侧 PDF 已上传。浏览器行对齐不能作为一致结论，请以上方双版本差异引擎的结果为准。'
                      : '需同时上传打印服务商 PDF 与打印平台 PDF 后，才能做逐页文本行对照。'}
            </div>
          )}
        </div>
      )}
          </div>
        </div>
      </section>

      {/* Module 5A: Independent Per-Page Elements Inspector */}
      <section aria-label="逐页要素检查器" className="glass-panel wb-sheet-pad space-y-4">
        <h3 className="wb-subtitle">逐页要素检查器</h3>
        <PageElementsInspector
          currentPage={currentPage}
          oldPdf={oldPdf}
          newPdf={newPdf}
          oldElements={currentOldPage?.elements}
          newElements={currentNewPage?.elements}
          comparison={currentComparison}
          parsedXml={parsedXml}
          visionConfigured={visionConfigured}
          modelPlatformConfigured={modelPlatformConfigured}
          modelPlatformModel={modelPlatformModel}
          visionProviders={visionProviders}
          ocrInProgress={ocrInProgress}
          ocrError={ocrError}
          aiAudit={aiAuditMap[currentPage]}
          onRecognizeSinglePage={onRecognizeSinglePage}
          onVerifySinglePage={onVerifySinglePage}
          onOneClickVerify={onOneClickVerify}
        />
      </section>

      {/* Module 5B: Independent 4-Column Core Field Matrix & Whitelist Exemption */}
      <section className="glass-panel wb-sheet-pad space-y-5" aria-label="双版本核心字段自动核对矩阵">
          <div className="flex flex-wrap items-center justify-between gap-3.5">
            <div className="flex items-center gap-3 flex-wrap min-w-0">
              <GlassIconBadge tone="brand" size="sm">
                <FileText className="w-4 h-4" strokeWidth={1.6} />
              </GlassIconBadge>
              <h3 className="wb-subtitle">
                打印服务商PDF × 打印平台PDF 核心字段自动核对矩阵
              </h3>
              {oldPdf && newPdf ? (
                <span className="wb-badge wb-badge-brand">双版本全量对比中</span>
              ) : (
                <span className="wb-badge wb-badge-warning">
                  {newPdf
                    ? '单边预核对（仅打印平台 PDF）'
                    : '单边预核对（仅打印服务商 PDF）'}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-4 wb-meta">
              <span>
                共核对{' '}
                <strong className="wb-num font-semibold text-brand-900">
                  {checks.length}
                </strong>{' '}
                项 ·{' '}
                {oldPdf && newPdf ? (
                  <>
                    差异{' '}
                    <strong className="wb-num font-semibold text-danger">
                      {diffs.length}
                    </strong>
                  </>
                ) : (
                  <>
                    待配对对比{' '}
                    <strong className="wb-num font-semibold text-ink-900">
                      {checks.filter((c) => c.oldPdfValue || c.newPdfValue).length}
                    </strong>
                  </>
                )}
              </span>
              {onGoToRecords && (
                <CtaArrowButton label="前往验收台账" onClick={onGoToRecords} />
              )}
              {onSaveVerificationRecord && (
                <button
                  type="button"
                  onClick={onSaveVerificationRecord}
                  className="wb-btn-primary"
                >
                  <BookmarkCheck className="w-3.5 h-3.5" />
                  <span>归档至验收台账</span>
                </button>
              )}
            </div>
          </div>

          {/* Scheme 03 Matrix Filter + Pre-archive Focus Field Counter */}
          <div className="border-y border-border-subtle/80 py-2.5 flex flex-wrap items-center justify-between gap-3">
            <GlassRadioGroup
              ariaLabel="核心字段矩阵状态筛选"
              numeric
              value={matrixFilter}
              onChange={(val) => setMatrixFilter(val)}
              options={[
                { value: 'ALL', label: `全部 (${matrixStats.counts.all})` },
                { value: 'BLOCKER', label: `致命 (${matrixStats.counts.blocker})` },
                { value: 'WARNING', label: `严重·印章 (${matrixStats.counts.warning})` },
                { value: 'PASS', label: `已通过 (${matrixStats.counts.pass})` },
                { value: 'EXEMPTED', label: `已豁免 (${matrixStats.counts.exempted})` },
              ]}
            />
            {focusFields && onToggleFocusField && (
              <span className="wb-badge wb-badge-brand wb-num">
                归档关注字段已勾选 {focusFields.length} 项
              </span>
            )}
          </div>

          <div className="wb-matrix-wrap">
            <table className="wb-matrix">
              <thead>
                <tr>
                  <th>核对字段（勾选纳入终验）</th>
                  <th className="wb-matrix-col-old">打印服务商 PDF 抽取值</th>
                  <th className="wb-matrix-col-new">打印平台 PDF 抽取值</th>
                  <th>比对结论</th>
                </tr>
              </thead>
              <tbody>
                {matrixStats.filtered.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="text-center py-8 wb-meta">
                      当前筛选条件下无匹配的核心字段记录。
                    </td>
                  </tr>
                ) : (
                matrixStats.filtered.map((chk) => {
                  const isExempt = Boolean(chk.exempted);
                  const isErr =
                    !isExempt &&
                    (chk.status === 'NEW_PLATFORM_ERR' ||
                      chk.status === 'BOTH_DIFF' ||
                      chk.status === 'OLD_PLATFORM_DIFF');
                  const isFocusChecked = focusFields
                    ? focusFields.includes(chk.fieldKey)
                    : true;

                  return (
                    <tr
                      key={chk.id}
                      className={isErr ? 'is-mismatch' : undefined}
                    >
                      <td>
                        <div className="flex items-start gap-2.5">
                          {focusFields && onToggleFocusField && (
                            <input
                              type="checkbox"
                              checked={isFocusChecked}
                              onChange={() => onToggleFocusField(chk.fieldKey)}
                              aria-label={`归档重点关注字段 ${chk.fieldLabel}`}
                              title="勾选后将在归档终验时作为重点关注字段"
                              className="mt-1 h-4 w-4 accent-brand-600 cursor-pointer shrink-0"
                            />
                          )}
                          <div className="min-w-0">
                            <div className="wb-matrix-field">{chk.fieldLabel}</div>
                            <div className="wb-matrix-xpath">{chk.fieldKey}</div>
                          </div>
                        </div>
                      </td>
                      <td>
                        <div
                          className={`wb-matrix-value ${
                            !isExempt && chk.status === 'OLD_PLATFORM_DIFF'
                              ? 'text-danger font-semibold'
                              : 'text-ink-900'
                          }`}
                        >
                          {oldPdf ? (
                            chk.oldPdfValue || (
                              <span className="italic text-ink-500">[未检出]</span>
                            )
                          ) : (
                            <span className="text-ink-600">未上传旧PDF</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <div
                          className={`wb-matrix-value ${
                            isErr && chk.status !== 'OLD_PLATFORM_DIFF'
                              ? 'text-danger font-semibold'
                              : 'text-ink-900'
                          }`}
                        >
                          {newPdf ? (
                            chk.newPdfValue || (
                              <span
                                className={`italic ${
                                  isErr ? 'text-danger' : 'text-ink-500'
                                }`}
                              >
                                [未检出]
                              </span>
                            )
                          ) : (
                            <span className="text-ink-600">未上传新PDF</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            {isExempt ? (
                              <span className="wb-badge" title={chk.exemptReason || ''}>
                                已豁免 ({chk.exemptRuleName || '白名单'})
                              </span>
                            ) : chk.status === 'MATCH' ? (
                              <span className="wb-badge wb-badge-success">
                                <CheckCircle2 className="w-3.5 h-3.5" />
                                双方一致
                              </span>
                            ) : chk.status === 'OLD_MATCH_XML_ONLY' ? (
                              <span className="wb-badge wb-badge-brand">
                                <CheckCircle2 className="w-3.5 h-3.5" />
                                旧版已提取（待新PDF）
                              </span>
                            ) : chk.status === 'NEW_MATCH_XML_ONLY' ? (
                              <span className="wb-badge wb-badge-brand">
                                <CheckCircle2 className="w-3.5 h-3.5" />
                                新版已提取（待旧PDF）
                              </span>
                            ) : chk.status === 'NEW_PLATFORM_ERR' ? (
                              <span className="wb-badge wb-badge-danger">
                                <XCircle className="w-3.5 h-3.5" />
                                双方不一致
                              </span>
                            ) : chk.status === 'OLD_PLATFORM_DIFF' ? (
                              <span className="wb-badge wb-badge-warning">
                                <AlertTriangle className="w-3.5 h-3.5" />
                                格式/字典差异
                              </span>
                            ) : chk.status === 'XML_ONLY' ? (
                              <span className="wb-badge">待上传PDF</span>
                            ) : !chk.oldPdfValue && !chk.newPdfValue ? (
                              <span className="wb-badge wb-badge-warning">
                                <AlertTriangle className="w-3.5 h-3.5" />
                                均未检出
                              </span>
                            ) : (
                              <span className="wb-badge wb-badge-danger">
                                <AlertTriangle className="w-3.5 h-3.5" />
                                存在差异
                              </span>
                            )}
                          </div>
                          {isErr && onQuickExempt && (
                            <QuickExemptControl
                              draft={{
                                name: `字段豁免 · ${chk.fieldLabel}`,
                                ruleType: 'field',
                                fieldKey: chk.fieldKey,
                                reason: `忽略字段 ${chk.fieldLabel} (${chk.fieldKey}) 差异`,
                              }}
                              onSubmit={onQuickExempt}
                              compact
                            />
                          )}
                        </div>
                        {chk.note ? (
                          <div className="wb-matrix-note">{chk.note}</div>
                        ) : null}
                      </td>
                    </tr>
                  );
                })
                )}
              </tbody>
            </table>
          </div>
      </section>
    </div>
  );
};
