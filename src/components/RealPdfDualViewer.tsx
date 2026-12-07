import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  PageComparisonSummary,
  PageElementDiffItem,
  QuickExemptDraft,
  ThreeWayFieldCheck,
  UploadedPdfDoc,
  ContractFieldDiff,
  PageLineDiff,
  ParsedXmlDataset,
  DomesticVisionProviderInfo,
} from '../types/contract';
import { PdfBBoxPct, PdfCompareDiff, PdfCompareTask } from '../types/pdfCompare';
import { AnnotatedPdfCompareDiff } from '../utils/ignoreRules';
import { GlassRadioGroup } from './GlassRadioGroup';
import { apiUrl } from '../utils/api';
import {
  COVERAGE_STATUS_LABEL,
  DOCUMENT_TYPE_LABELS,
  LLM_ASSIST_STATUS_LABEL,
  formatReadableDiffText,
  hasReflowOrMultiPageMatches,
  isInformationalDiff,
  isOversizedOrWholePageHighlight,
  resolveHeatmapPair,
  shouldIncludeLocalComparisonDiffs,
} from '../utils/pdfCompareHelpers';
import { AiPageAuditState } from './PageElementsInspector';
import { comparePageElements } from '../utils/pageElements';
import {
  ZoomIn,
  ZoomOut,
  ScanText,
  Loader2,
  AlertTriangle,
  Sparkles,
  BookmarkCheck,
  ChevronDown,
} from 'lucide-react';

interface PdfHighlight {
  id: string;
  box: PdfBBoxPct;
  selected: boolean;
  side: 'old' | 'new';
  pulse: boolean;
  tier?: 'critical' | 'substantive' | 'review' | 'informational' | 'noise';
  charLevel?: boolean;
  /** 超大面积（>50% 页面积）或整页技术类差异：默认不铺满红底，仅在选中时用细虚线外框提示 */
  oversizedOrWholePage?: boolean;
}

interface PdfCanvasViewProps {
  doc: UploadedPdfDoc;
  pageNumber: number;
  /** 相对「整页适配」的百分比：100 = 视口内完整显示一页 */
  zoom: number;
  label: string;
  bare?: boolean;
  highlights?: PdfHighlight[];
  highlightsVisible?: boolean;
  onHighlight?: (id: string) => void;
  onFocus?: () => void;
  pulseKey?: number;
  scrollRef?: React.RefObject<HTMLDivElement | null>;
  onScroll?: () => void;
  /** 滚轮在页缘继续滑动时翻页：-1 上一页 / +1 下一页 */
  onPageFlip?: (delta: -1 | 1) => void;
}

const PdfCanvasView: React.FC<PdfCanvasViewProps> = ({
  doc,
  pageNumber,
  zoom,
  label,
  bare = false,
  highlights = [],
  highlightsVisible = true,
  onHighlight,
  onFocus,
  pulseKey = 0,
  scrollRef,
  onScroll,
  onPageFlip,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const localScrollRef = useRef<HTMLDivElement | null>(null);
  const wheelLock = useRef(0);
  const panRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originLeft: number;
    originTop: number;
  } | null>(null);
  const [panning, setPanning] = useState(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [rendering, setRendering] = useState<boolean>(false);
  const [viewport, setViewport] = useState({ w: 0, h: 0 });

  const clampedPage = Math.min(Math.max(1, pageNumber), doc.pageCount);
  const pageMeta = doc.pages.find((p) => p.pageNumber === clampedPage);
  const pageW = Math.max(1, pageMeta?.pageWidth || 595);
  const pageH = Math.max(1, pageMeta?.pageHeight || 842);

  const setScrollNode = (node: HTMLDivElement | null) => {
    localScrollRef.current = node;
    if (scrollRef) {
      (scrollRef as React.MutableRefObject<HTMLDivElement | null>).current = node;
    }
  };

  const endPan = (pointerId?: number) => {
    const pan = panRef.current;
    if (!pan) return;
    if (pointerId != null && pan.pointerId !== pointerId) return;
    const node = localScrollRef.current;
    if (node?.hasPointerCapture(pan.pointerId)) {
      try {
        node.releasePointerCapture(pan.pointerId);
      } catch {
        /* already released */
      }
    }
    panRef.current = null;
    setPanning(false);
  };

  useEffect(() => {
    const node = localScrollRef.current;
    if (!node || typeof ResizeObserver === 'undefined') return;
    const sync = () => {
      setViewport({ w: node.clientWidth, h: node.clientHeight });
    };
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(node);
    return () => observer.disconnect();
  }, [doc.fileName, clampedPage]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || viewport.w <= 0 || viewport.h <= 0) return;
    const controller = new AbortController();
    const pad = 20;
    const availW = Math.max(120, viewport.w - pad);
    const availH = Math.max(120, viewport.h - pad);
    // 100% = 视口内完整显示一页（contain）；缩放在此基线上乘以 zoom/100
    const fitScale = Math.min(availW / pageW, availH / pageH);
    const renderScale = Math.max(0.2, fitScale * (zoom / 100));

    setRendering(true);
    setRenderError(null);

    import('../utils/pdfBrowser')
      .then(({ renderPdfPageToCanvas, isPdfRenderCancelled }) =>
        renderPdfPageToCanvas(
          doc.arrayBuffer,
          clampedPage,
          canvas,
          renderScale,
          controller.signal
        ).then(
          () => {
            if (!controller.signal.aborted) setRendering(false);
          },
          (err: unknown) => {
            if (controller.signal.aborted || isPdfRenderCancelled(err)) return;
            setRendering(false);
            setRenderError(err instanceof Error ? err.message : 'PDF页面渲染失败');
          }
        )
      )
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setRendering(false);
        setRenderError(err instanceof Error ? err.message : 'PDF页面渲染失败');
      });

    return () => {
      controller.abort();
    };
  }, [doc, clampedPage, zoom, pageW, pageH, viewport.w, viewport.h]);

  useEffect(() => {
    const node = localScrollRef.current;
    if (!node || !onPageFlip) return;
    const onWheel = (event: WheelEvent) => {
      if (event.ctrlKey || event.metaKey) return;
      const atTop = node.scrollTop <= 1;
      const atBottom = node.scrollTop + node.clientHeight >= node.scrollHeight - 1;
      const noOverflow = node.scrollHeight <= node.clientHeight + 2;
      const goingUp = event.deltaY < 0;
      const goingDown = event.deltaY > 0;
      const shouldFlip =
        (goingUp && (atTop || noOverflow)) || (goingDown && (atBottom || noOverflow));
      if (!shouldFlip) return;
      const now = Date.now();
      if (now - wheelLock.current < 320) {
        event.preventDefault();
        return;
      }
      wheelLock.current = now;
      event.preventDefault();
      onPageFlip(goingUp ? -1 : 1);
    };
    node.addEventListener('wheel', onWheel, { passive: false });
    return () => node.removeEventListener('wheel', onWheel);
  }, [onPageFlip, clampedPage, zoom]);

  return (
    <div className={`relative flex min-h-0 flex-1 flex-col ${bare ? '' : 'wb-glass-card overflow-hidden'}`}>
      {pageNumber > doc.pageCount && (
        <div className="px-3 py-1.5 bg-warning-soft border-b border-warning-line text-[12px] text-warning wb-num">
          注意：该 PDF 共 {doc.pageCount} 页，当前展示末页（第 {clampedPage} 页）
        </div>
      )}
      {renderError ? (
        <div className="p-8 text-center text-[13px] text-danger">{renderError}</div>
      ) : (
        <div
          ref={setScrollNode}
          onScroll={onScroll}
          onPointerDown={(event) => {
            onFocus?.();
            if (event.button !== 0) return;
            if ((event.target as HTMLElement | null)?.closest?.('.wb-diff-box')) return;
            const node = localScrollRef.current;
            if (!node) return;
            panRef.current = {
              pointerId: event.pointerId,
              startX: event.clientX,
              startY: event.clientY,
              originLeft: node.scrollLeft,
              originTop: node.scrollTop,
            };
            node.setPointerCapture(event.pointerId);
            setPanning(true);
            event.preventDefault();
          }}
          onPointerMove={(event) => {
            const pan = panRef.current;
            const node = localScrollRef.current;
            if (!pan || pan.pointerId !== event.pointerId || !node) return;
            node.scrollLeft = pan.originLeft - (event.clientX - pan.startX);
            node.scrollTop = pan.originTop - (event.clientY - pan.startY);
          }}
          onPointerUp={(event) => endPan(event.pointerId)}
          onPointerCancel={(event) => endPan(event.pointerId)}
          className={`relative flex-1 min-h-0 bg-surface-2/60 flex items-center justify-center p-1.5 overflow-auto ${
            panning ? 'cursor-grabbing select-none' : 'cursor-grab'
          }`}
          style={{ touchAction: 'none' }}
          title="按住左键拖拽平移画布"
        >
          {rendering && (
            <div className="absolute inset-0 bg-white/55 backdrop-blur-xs flex items-center justify-center text-[13px] text-ink-600 z-10 wb-num pointer-events-none">
              正在渲染 {label} 第 {clampedPage} 页...
            </div>
          )}
          <div className={bare ? 'relative w-max max-w-none' : 'relative w-full'}>
            <canvas
              ref={canvasRef}
              aria-label={`${label} 第 ${clampedPage} 页画布`}
              draggable={false}
              className={`h-auto shadow-xs border border-border-subtle bg-surface-0 ${bare ? '' : 'max-w-full'}`}
            />
            {highlights.length > 0 && (
              <div className={`wb-diff-layer absolute inset-0 ${highlightsVisible ? '' : 'is-off'}`}>
                {highlights.map((item, idx) => {
                  const width = Math.min(Math.max(item.box.w, item.charLevel ? 0.6 : 1.2), Math.max(0.6, 100 - item.box.x));
                  const height = Math.min(Math.max(item.box.h, item.charLevel ? 0.8 : 1.2), Math.max(0.8, 100 - item.box.y));
                  const isOversized = Boolean(item.oversizedOrWholePage) || (width * height) / 10000 > 0.5;
                  // 超大面积（>50% 页面积）或整页技术类差异：默认不在画布上铺满半透明红底，仅在选中该卡片时用细虚线外框提示
                  if (isOversized && !item.selected) {
                    return null;
                  }
                  const isLowNoise = item.tier === 'informational' || item.tier === 'noise';
                  const isReview = item.tier === 'review';
                  const borderColor = isLowNoise
                    ? 'var(--color-ink-400)'
                    : isReview
                      ? 'var(--color-brand-600)'
                      : 'var(--color-danger)';
                  const bgColor = isOversized
                    ? 'transparent'
                    : isLowNoise
                      ? 'color-mix(in srgb, var(--color-ink-400) 14%, transparent)'
                      : isReview
                        ? 'color-mix(in srgb, var(--color-brand-600) 18%, transparent)'
                        : 'color-mix(in srgb, var(--color-danger) 28%, transparent)';
                  return (
                    <button
                      key={`${item.id}-${idx}-${item.pulse ? pulseKey : 'still'}`}
                      type="button"
                      className={`wb-diff-box absolute pointer-events-auto rounded-[2px] ${
                        isOversized || isLowNoise ? 'border border-dashed' : 'border-2'
                      } ${
                        item.selected ? 'ring-2 ring-brand-600' : ''
                      } ${item.pulse ? 'is-pulse' : ''}`}
                      style={{
                        left: `${item.box.x}%`,
                        top: `${item.box.y}%`,
                        width: `${width}%`,
                        height: `${height}%`,
                        borderColor,
                        background: bgColor,
                      }}
                      aria-label={`${label} 差异 ${item.id}`}
                      onClick={(event) => {
                        event.stopPropagation();
                        onHighlight?.(item.id);
                      }}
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
  engineElapsedSec?: number;
  engineProgressText?: string;
  visionConfigured?: boolean;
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
  onRecognizeSinglePage?: (pageNumber: number) => void;
  onVerifySinglePage: (pageNumber: number) => void;
  onOneClickVerify: () => void;
  onSaveVerificationRecord?: () => void;
  onGoToRecords?: () => void;
  onQuickExempt?: (draft: QuickExemptDraft) => Promise<void>;
  focusFields?: string[];
  onToggleFocusField?: (fieldKey: string) => void;
  onActivePageChange?: (pageNumber: number) => void;
  /** 核对完成后「归档至验收台账」升为唯一纯蓝主按钮 */
  verifyDone?: boolean;
}

type ChangeKind = 'text' | 'table' | 'seal';

interface ChangeCard {
  id: string;
  engineId: string | null;
  page: number;
  rightPage: number | null;
  kind: ChangeKind;
  typeLabel: string;
  severityLabel: string;
  severityClass: string;
  oldText: string;
  newText: string;
  exempted: boolean;
  exemptNote: string;
  informational?: boolean;
  boxSide: 'old' | 'new';
  draft: QuickExemptDraft;
  aiHint?: string;
}

function GlassSwitch({
  label,
  checked,
  onChange,
  title,
}: {
  label: string;
  checked: boolean;
  onChange: (next: boolean) => void;
  title?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      title={title}
      onClick={() => onChange(!checked)}
      className={`wb-switch ${checked ? 'is-on' : ''}`}
    >
      <span className="wb-switch-knob" aria-hidden="true" />
      <span>{label}</span>
    </button>
  );
}

function engineKind(diffType: string): ChangeKind {
  if (diffType === 'table_data') return 'table';
  if (diffType === 'graphic' || diffType === 'qr') return 'seal';
  return 'text';
}

function elementKind(category: PageElementDiffItem['category']): ChangeKind {
  if (category === 'TABLE_CELL_DIFF') return 'table';
  if (category === 'VISUAL_ELEMENT_DIFF' || category === 'CHECKBOX_STATE_DIFF') return 'seal';
  return 'text';
}

const ENGINE_TYPE_LABEL: Record<string, string> = {
  business_content: '业务内容',
  text: '文本',
  numeric: '数值',
  table_data: '表格',
  graphic: '印章/图形',
  qr: '二维码',
  page_structure: '页面结构',
  layout: '版面',
  technical: '技术细节',
  pdf_object: 'PDF 对象',
  undetermined: '待确认',
};

const ELEMENT_TYPE_LABEL: Record<string, string> = {
  KEY_VALUE_DIFF: '键值',
  TABLE_CELL_DIFF: '表格',
  CHECKBOX_STATE_DIFF: '勾选',
  VISUAL_ELEMENT_DIFF: '印章/视觉',
  TEXT_CLAUSE_DIFF: '文本',
};

function severityOfRisk(risk: string, exempted: boolean): { label: string; cls: string } {
  if (exempted) return { label: '已豁免', cls: 'wb-badge' };
  if (risk === 'high' || risk === 'blocker') return { label: '致命', cls: 'wb-badge wb-badge-danger' };
  if (risk === 'medium' || risk === 'major') return { label: '严重', cls: 'wb-badge wb-badge-warning' };
  return { label: '轻微', cls: 'wb-badge' };
}

function draftFromEngine(diff: PdfCompareDiff, pageFallback: number): QuickExemptDraft {
  const box = diff.newBBox || diff.oldBBox;
  const page = diff.newPage ?? diff.oldPage ?? pageFallback;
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
      fieldKey: (diff.oldText || diff.newText || '').slice(0, 48),
      reason: `合理差异 (${diff.diffType})`,
    };
  }
  return {
    name: '字段/文本豁免',
    ruleType: 'field',
    fieldKey: (diff.oldText || diff.newText || diff.diffType).slice(0, 60),
    reason: '合理文本差异',
  };
}

function normKey(page: number, oldText: string, newText: string): string {
  const squeeze = (value: string) => value.replace(/\s+/g, '').slice(0, 80);
  return `${page}|${squeeze(oldText)}|${squeeze(newText)}`;
}

export const RealPdfDualViewer: React.FC<RealPdfDualViewerProps> = ({
  parsedXml,
  oldPdf,
  newPdf,
  checks,
  diffs,
  lineDiffs: _lineDiffs,
  selectedDiffId,
  engineTask = null,
  enginePhase = 'idle',
  engineError = null,
  engineElapsedSec = 0,
  engineProgressText = '',
  visionConfigured: _visionConfigured,
  modelPlatformConfigured: _modelPlatformConfigured,
  modelPlatformModel: _modelPlatformModel,
  visionProviders: _visionProviders,
  ocrInProgress,
  ocrError,
  aiAuditMap,
  onSelectDiff,
  onRecognizeSinglePage: _onRecognizeSinglePage,
  onVerifySinglePage,
  onOneClickVerify,
  onSaveVerificationRecord,
  onGoToRecords,
  onQuickExempt: _onQuickExempt,
  focusFields,
  onToggleFocusField,
  onActivePageChange,
  verifyDone = false,
}) => {
  const [matrixFilter, setMatrixFilter] = useState<'ALL' | 'DIFF' | 'EXEMPTED'>('ALL');
  const [matrixQuery, setMatrixQuery] = useState('');
  const maxPages = Math.max(oldPdf?.pageCount ?? 0, newPdf?.pageCount ?? 0, 1);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [rightPage, setRightPage] = useState<number | null>(null);
  const [leftZoom, setLeftZoom] = useState(100);
  const [rightZoom, setRightZoom] = useState(100);
  const [syncZoomOn, setSyncZoomOn] = useState(false);
  const [syncScrollOn, setSyncScrollOn] = useState(true);
  const [viewMode, setViewMode] = useState<'side' | 'reflow' | 'heatmap'>('side');
  const [llmDrawerOpen, setLlmDrawerOpen] = useState(false);
  const [highlightOn, setHighlightOn] = useState(true);
  const [diffKind, setDiffKind] = useState<'all' | ChangeKind>('all');
  const [diffQuery, setDiffQuery] = useState('');
  const [focusSide, setFocusSide] = useState<'old' | 'new' | null>(null);
  const [pulseId, setPulseId] = useState<string | null>(null);
  const [pulseNonce, setPulseNonce] = useState(0);
  const [openExempted, setOpenExempted] = useState<Record<string, boolean>>({});
  const [pageMenuOpen, setPageMenuOpen] = useState(false);
  const leftScrollRef = useRef<HTMLDivElement | null>(null);
  const rightScrollRef = useRef<HTMLDivElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);
  const pageMenuRef = useRef<HTMLDivElement | null>(null);
  const scrollLock = useRef(false);
  const syncScrollOnRef = useRef(syncScrollOn);
  syncScrollOnRef.current = syncScrollOn;
  const heatmapReady = Boolean(engineTask?.visualPages?.length);

  useEffect(() => {
    if (currentPage > maxPages) setCurrentPage(1);
  }, [maxPages, currentPage]);

  useEffect(() => {
    if (!engineTask && viewMode !== 'side') setViewMode('side');
  }, [engineTask, viewMode]);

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
    if (diff.oldPage) setCurrentPage(diff.oldPage);
    setRightPage(diff.newPage);
  }, [selectedDiffId, engineTask?.id]);

  const setPaneZoom = (side: 'old' | 'new', next: number) => {
    const clamped = Math.max(70, Math.min(145, Math.round(next)));
    if (syncZoomOn) {
      setLeftZoom(clamped);
      setRightZoom(clamped);
      return;
    }
    if (side === 'old') setLeftZoom(clamped);
    else setRightZoom(clamped);
  };

  const fitPane = (side: 'old' | 'new') => {
    const root = side === 'old' ? leftScrollRef.current : rightScrollRef.current;
    const doc = side === 'old' ? oldPdf : newPdf;
    const pageNo = side === 'old' ? currentPage : shownRightPage;
    const pageMeta = doc?.pages.find((p) => p.pageNumber === pageNo);
    const pageW = Math.max(1, pageMeta?.pageWidth || 595);
    const pageH = Math.max(1, pageMeta?.pageHeight || 842);
    if (!root || root.clientWidth <= 0) {
      setPaneZoom(side, 100);
      return;
    }
    const availW = Math.max(120, root.clientWidth - 20);
    const availH = Math.max(120, root.clientHeight - 20);
    const contain = Math.min(availW / pageW, availH / pageH);
    const widthOnly = availW / pageW;
    // 「适应宽度」= 相对整页适配基线的宽度铺满百分比
    setPaneZoom(side, contain > 0 ? (widthOnly / contain) * 100 : 100);
  };

  const syncScroll = (source: 'left' | 'right') => {
    // 用 ref 读取开关，避免滚动事件闭包仍拿着旧的 true
    if (!syncScrollOnRef.current || scrollLock.current) return;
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
    window.requestAnimationFrame(() => {
      scrollLock.current = false;
    });
  };

  useEffect(() => {
    const onDocClick = (event: MouseEvent) => {
      if (!pageMenuRef.current?.contains(event.target as Node)) {
        setPageMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  const highlightsFor = (side: 'old' | 'new', pageNumber: number): PdfHighlight[] => {
    if (!engineTask) return [];
    return (engineTask.diffs as AnnotatedPdfCompareDiff[]).flatMap((diff) => {
      if (diff.exempted) return [];
      const page = side === 'old' ? diff.oldPage : diff.newPage;
      const box = side === 'old' ? diff.oldBBox : diff.newBBox;
      const charBoxes = side === 'old' ? diff.oldCharBBoxes : diff.newCharBBoxes;
      const extraBoxes = side === 'old' ? diff.oldExtraBoxes : diff.newExtraBoxes;
      const tier =
        diff.noiseTier ??
        (isInformationalDiff(diff)
          ? 'informational'
          : diff.risk === 'high'
            ? 'critical'
            : diff.risk === 'medium'
              ? 'review'
              : 'informational');
      const selected = diff.id === selectedDiffId || diff.id === pulseId;
      const pulse = diff.id === pulseId;
      const out: PdfHighlight[] = [];
      if (page === pageNumber) {
        if (charBoxes && charBoxes.length > 0) {
          for (const cb of charBoxes) {
            out.push({
              id: diff.id,
              box: cb,
              selected,
              side,
              pulse,
              tier,
              charLevel: true,
              oversizedOrWholePage: isOversizedOrWholePageHighlight(cb, diff),
            });
          }
        } else if (box) {
          out.push({
            id: diff.id,
            box,
            selected,
            side,
            pulse,
            tier,
            oversizedOrWholePage: isOversizedOrWholePageHighlight(box, diff),
          });
        }
      }
      if (extraBoxes && extraBoxes.length > 0) {
        for (const eb of extraBoxes) {
          if (eb.page === pageNumber && eb.bbox) {
            out.push({
              id: diff.id,
              box: eb.bbox,
              selected,
              side,
              pulse,
              tier,
              oversizedOrWholePage: isOversizedOrWholePageHighlight(eb.bbox, diff),
            });
          }
        }
      }
      return out;
    });
  };

  const goToPage = (page: number) => {
    setCurrentPage(page);
    setRightPage(null);
  };

  const flipPage = (delta: -1 | 1) => {
    goToPage(Math.min(maxPages, Math.max(1, currentPage + delta)));
  };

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
          : baseCmp.blockerCount + engDiffs.filter((d) => d.risk === 'high' || d.risk === 'medium').length,
      });
    }
    return list;
  }, [maxPages, oldPdf, newPdf, parsedXml, engineDiffsByPage, enginePhase, engineTask]);

  const changeCards = useMemo(() => {
    const cards: ChangeCard[] = [];
    const seen = new Set<string>();
    const engineDiffs = (engineTask?.diffs || []) as AnnotatedPdfCompareDiff[];
    for (const diff of engineDiffs) {
      const page = diff.oldPage || diff.newPage || 1;
      const oldText = formatReadableDiffText(diff, 'old');
      const newText = formatReadableDiffText(diff, 'new');
      seen.add(normKey(page, oldText, newText));
      const severity = severityOfRisk(diff.risk, Boolean(diff.exempted));
      cards.push({
        id: diff.id,
        engineId: diff.id,
        page,
        rightPage: diff.newPage,
        kind: engineKind(diff.diffType),
        typeLabel: ENGINE_TYPE_LABEL[diff.diffType] || '文本',
        severityLabel: severity.label,
        severityClass: severity.cls,
        oldText,
        newText,
        exempted: Boolean(diff.exempted),
        exemptNote: diff.exempted ? diff.exemptRuleName || diff.exemptReason || '白名单' : '',
        informational: isInformationalDiff(diff),
        boxSide: diff.oldBBox ? 'old' : 'new',
        draft: draftFromEngine(diff, page),
      });
    }
    if (shouldIncludeLocalComparisonDiffs(enginePhase, engineTask)) {
      for (const cmp of allPageComparisons) {
        for (const item of cmp.diffs) {
          const key = normKey(item.pageNumber, item.oldValue || '', item.newValue || '');
          if (seen.has(key)) continue;
          seen.add(key);
          const severity = severityOfRisk(item.severity, false);
          cards.push({
            id: `element:${item.id}`,
            engineId: null,
            page: item.pageNumber,
            rightPage: item.pageNumber,
            kind: elementKind(item.category),
            typeLabel: ELEMENT_TYPE_LABEL[item.category] || item.elementLabel || '文本',
            severityLabel: severity.label,
            severityClass: severity.cls,
            oldText: item.oldValue || '',
            newText: item.newValue || '',
            exempted: false,
            exemptNote: '',
            boxSide: 'old',
            draft: {
              name: `字段豁免 · ${item.elementLabel}`,
              ruleType: 'field',
              fieldKey: item.elementLabel,
              reason: item.note || `忽略 ${item.elementLabel} 差异`,
            },
          });
        }
      }
    }
    const hintedPages = new Set<number>();
    for (const card of cards) {
      const audit = aiAuditMap[card.page]?.result;
      if (!audit || audit.pageNumber !== card.page) continue;
      const hay = `${card.oldText}${card.newText}`.replace(/\s+/g, '');
      const token = hay.slice(0, 8);
      const finding = audit.keyFindings?.find((line) => token.length >= 4 && line.replace(/\s+/g, '').includes(token));
      if (finding) {
        card.aiHint = finding;
        hintedPages.add(card.page);
      }
    }
    for (const card of cards) {
      if (card.aiHint || hintedPages.has(card.page) || card.exempted) continue;
      const audit = aiAuditMap[card.page]?.result;
      if (!audit || audit.pageNumber !== card.page) continue;
      card.aiHint = audit.templateFixSuggestion || audit.summary;
      hintedPages.add(card.page);
    }
    return cards;
  }, [engineTask, allPageComparisons, aiAuditMap]);

  const visibleCards = useMemo(() => {
    const q = diffQuery.trim().toLowerCase();
    return changeCards.filter((card) => {
      if (diffKind !== 'all' && card.kind !== diffKind) return false;
      if (!q) return true;
      return `${card.typeLabel} ${card.severityLabel} ${card.oldText} ${card.newText} ${card.page} ${card.exemptNote}`
        .toLowerCase()
        .includes(q);
    });
  }, [changeCards, diffKind, diffQuery]);

  const focusCard = (card: ChangeCard) => {
    setFocusSide(card.boxSide);
    setPulseId(card.engineId || card.id);
    setPulseNonce((n) => n + 1);
    setCurrentPage(card.page);
    setRightPage(card.rightPage);
    if (card.engineId) onSelectDiff(card.engineId);
    document.getElementById('compare-workbench')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  useEffect(() => {
    if (!pulseId) return;
    const card = listRef.current?.querySelector(`[data-diff-id="${CSS.escape(pulseId)}"]`);
    card?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    const diff = (engineTask?.diffs || []).find((item) => item.id === pulseId);
    const box = diff?.oldBBox || diff?.newBBox;
    const scroller = diff?.oldBBox ? leftScrollRef.current : rightScrollRef.current;
    if (!box || !scroller) return;
    const timer = window.setTimeout(() => {
      const canvas = scroller.querySelector('canvas');
      if (!canvas) return;
      const top = (box.y / 100) * canvas.offsetHeight - scroller.clientHeight * 0.32;
      const left = (box.x / 100) * canvas.offsetWidth - scroller.clientWidth * 0.2;
      scroller.scrollTo({
        top: Math.max(0, top),
        left: Math.max(0, left),
        behavior: 'smooth',
      });
    }, 280);
    return () => window.clearTimeout(timer);
  }, [pulseId, pulseNonce, currentPage, shownRightPage, leftZoom, rightZoom, engineTask]);

  const currentPageMeta = allPageComparisons.find((cmp) => cmp.pageNumber === currentPage);

  const isFieldDiff = (chk: ThreeWayFieldCheck) => {
    if (chk.exempted) return false;
    return (
      chk.status === 'NEW_PLATFORM_ERR' ||
      chk.status === 'BOTH_DIFF' ||
      chk.status === 'OLD_PLATFORM_DIFF' ||
      (!chk.oldPdfValue && !chk.newPdfValue && chk.status !== 'XML_ONLY' && chk.status !== 'MATCH')
    );
  };

  const matrixStats = useMemo(() => {
    const q = matrixQuery.trim().toLowerCase();
    let diff = 0;
    let pass = 0;
    let exempted = 0;
    const filtered = checks.filter((chk) => {
      if (chk.exempted) exempted += 1;
      else if (isFieldDiff(chk)) diff += 1;
      else pass += 1;
      if (matrixFilter === 'DIFF' && (chk.exempted || !isFieldDiff(chk))) return false;
      if (matrixFilter === 'EXEMPTED' && !chk.exempted) return false;
      if (!q) return true;
      return `${chk.fieldLabel} ${chk.fieldKey} ${chk.oldPdfValue} ${chk.newPdfValue} ${chk.note}`
        .toLowerCase()
        .includes(q);
    });
    return { diff, pass, exempted, filtered };
  }, [checks, matrixFilter, matrixQuery]);

  const locateField = (chk: ThreeWayFieldCheck) => {
    const page = chk.oldPage || chk.page || chk.newPage || 1;
    goToPage(page);
    const needle = (chk.oldPdfValue || chk.newPdfValue || chk.fieldLabel || '').replace(/\s+/g, '').slice(0, 12);
    const hit = (engineTask?.diffs || []).find((item) => {
      const itemPage = item.oldPage || item.newPage;
      if (itemPage !== page || !needle) return false;
      return `${item.oldText}${item.newText}`.replace(/\s+/g, '').includes(needle);
    });
    if (hit) {
      onSelectDiff(hit.id);
      setPulseId(hit.id);
      setPulseNonce((n) => n + 1);
      setFocusSide(hit.oldBBox ? 'old' : 'new');
    }
    document.getElementById('compare-workbench')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const heatmapPair = useMemo(() => {
    if (!engineTask) return null;
    const visual = resolveHeatmapPair(engineTask.visualPages, currentPage, shownRightPage);
    if (!visual) return null;
    return {
      visual,
      before: visual.heatmapBefore
        ? apiUrl(`/api/v1/pdf-compare/tasks/${engineTask.id}/heatmaps/${visual.heatmapBefore}`)
        : '',
      after: visual.heatmapAfter
        ? apiUrl(`/api/v1/pdf-compare/tasks/${engineTask.id}/heatmaps/${visual.heatmapAfter}`)
        : '',
    };
  }, [engineTask, currentPage, shownRightPage]);
  const reflowAvailable = hasReflowOrMultiPageMatches(engineTask);

  const renderPaneTools = (side: 'old' | 'new') => {
    const doc = side === 'old' ? oldPdf : newPdf;
    const zoom = side === 'old' ? leftZoom : rightZoom;
    const title = side === 'old' ? '打印服务商 · 基准 PDF' : '打印平台 · 候选 PDF';
    return (
      <div className="wb-pane-tools">
        <div className="min-w-0">
          <div className="wb-card-title text-[14px] text-ink-900 truncate">{title}</div>
          <div className="wb-meta truncate" title={doc?.fileName || ''}>
            {doc ? doc.fileName : '未上传'}
          </div>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <div className="wb-seg h-8 items-center gap-0.5 px-0.5">
            <button
              type="button"
              className="wb-chip h-7 w-7 p-0"
              aria-label={side === 'old' ? '缩小基准 PDF' : '缩小候选 PDF'}
              onClick={() => setPaneZoom(side, zoom - 15)}
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="w-12 text-center wb-num text-[13px] font-medium text-ink-800">{zoom}%</span>
            <button
              type="button"
              className="wb-chip h-7 w-7 p-0"
              aria-label={side === 'old' ? '放大基准 PDF' : '放大候选 PDF'}
              onClick={() => setPaneZoom(side, zoom + 15)}
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>
          <button type="button" className="wb-btn-secondary h-8 px-2.5 text-[13px]" onClick={() => fitPane(side)}>
            适应宽度
          </button>
        </div>
      </div>
    );
  };

  const renderCanvasPane = (side: 'old' | 'new') => {
    const doc = side === 'old' ? oldPdf : newPdf;
    const page = side === 'old' ? currentPage : shownRightPage;
    const zoom = side === 'old' ? leftZoom : rightZoom;
    return (
      <section
        aria-label={side === 'old' ? '打印服务商基准 PDF' : '打印平台候选 PDF'}
        className={`wb-bench-pane ${focusSide === side ? 'is-focus' : ''}`}
        onMouseDown={() => setFocusSide(side)}
      >
        {renderPaneTools(side)}
        {doc ? (
          <PdfCanvasView
            bare
            doc={doc}
            pageNumber={page}
            zoom={zoom}
            label={side === 'old' ? '打印服务商PDF' : '打印平台PDF'}
            highlights={highlightsFor(side, page)}
            highlightsVisible={highlightOn && viewMode === 'side'}
            pulseKey={pulseNonce}
            onHighlight={(id) => {
              onSelectDiff(id);
              setPulseId(id);
              setPulseNonce((n) => n + 1);
              setFocusSide(side);
            }}
            onFocus={() => setFocusSide(side)}
            scrollRef={side === 'old' ? leftScrollRef : rightScrollRef}
            onScroll={() => syncScroll(side === 'old' ? 'left' : 'right')}
            onPageFlip={flipPage}
          />
        ) : (
          <div className="flex flex-1 items-center justify-center px-4 text-center wb-meta">
            {side === 'old' ? '未上传打印服务商 PDF' : '未上传打印平台 PDF，当前为单边预核对'}
          </div>
        )}
      </section>
    );
  };

  const renderHeatPane = (side: 'old' | 'new') => {
    const src = side === 'old' ? heatmapPair?.before : heatmapPair?.after;
    const visual = heatmapPair?.visual;
    const caption =
      side === 'old'
        ? `配准前热力图 · SSIM ${visual?.ssimBefore ?? '—'}`
        : `配准后热力图 · SSIM ${visual?.ssimAfter ?? '—'} · 位移 ${visual?.shiftDx ?? 0},${visual?.shiftDy ?? 0}`;
    return (
      <section className="wb-bench-pane" aria-label={caption}>
        <div className="wb-pane-tools">
          <div className="min-w-0">
            <div className="wb-card-title text-[14px] text-ink-900 truncate">
              {side === 'old' ? '打印服务商 · 配准前' : '打印平台 · 配准后'}
            </div>
            <div className="wb-meta truncate">{caption}</div>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-3">
          {!visual ? (
            <div className="rounded-[3px] border border-border-strong/75 bg-surface-0/40 p-4 space-y-1.5">
              <p className="wb-data text-[13.5px] font-medium text-ink-800">
                当前页（旧 P.{currentPage} / 新 P.{shownRightPage}）无可配准热力图
              </p>
              <p className="wb-meta">
                跨页重排、分页不一致或非 1:1 匹配页面未生成像素热力图，请切回「双栏页对照」或「跨页重排流」核对。
              </p>
            </div>
          ) : src ? (
            <img src={src} alt={caption} className="w-full border border-border-subtle bg-surface-0" />
          ) : (
            <p className="wb-meta">当前页没有{side === 'old' ? '配准前' : '配准后'}热力图。</p>
          )}
        </div>
      </section>
    );
  };

  const renderReflowPane = (side: 'old' | 'new') => {
    const doc = side === 'old' ? oldPdf : newPdf;
    const activePage = side === 'old' ? currentPage : shownRightPage;
    const pageMeta = doc?.pages.find((p) => p.pageNumber === activePage);
    const rawText = (pageMeta?.fullText || pageMeta?.lines?.join('\n') || '').trim();
    const matches = (engineTask?.pageMatches || []).filter((m) =>
      side === 'old' ? m.oldPages.includes(activePage) || m.oldPage === activePage : m.newPages.includes(activePage) || m.newPage === activePage
    );
    return (
      <section className="wb-bench-pane" aria-label={side === 'old' ? '基准重排流视图' : '新版重排流视图'}>
        <div className="wb-pane-tools">
          <div className="min-w-0">
            <div className="wb-card-title text-[14px] text-ink-900 truncate">
              {side === 'old' ? '基准逻辑流 · 打印服务商' : '新版逻辑流 · 打印平台'} · P.{activePage}
            </div>
            <div className="wb-meta truncate">
              {matches.length > 0
                ? matches
                    .map((m) => `旧 P.${m.oldPages.join(',')} → 新 P.${m.newPages.join(',')} (${m.relation}, ${m.confident ? '已置信' : '需复核'})`)
                    .join('；')
                : '当前页未建立跨页映射或为孤立页'}
            </div>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-3.5 space-y-3">
          {side === 'old' && (engineTask?.pageMatches?.length || 0) > 0 && (
            <div className="wb-glass-well p-3 space-y-1.5">
              <div className="wb-meta font-medium text-ink-800">页面关联拓扑（点击跳转对应页）</div>
              <div className="flex flex-wrap gap-1.5">
                {engineTask?.pageMatches.map((m, idx) => (
                  <button
                    key={`${m.relation}-${idx}`}
                    type="button"
                    className={`wb-badge ${m.confident ? 'wb-badge-brand' : 'wb-badge-warning'}`}
                    onClick={() => {
                      if (m.oldPage) setCurrentPage(m.oldPage);
                      setRightPage(m.newPage ?? null);
                    }}
                    title={m.reason || ''}
                  >
                    旧 P.{m.oldPages.length ? m.oldPages.join('+') : '—'} → 新 P.{m.newPages.length ? m.newPages.join('+') : '—'}
                    {!m.confident ? ' · 待复核' : ''}
                  </button>
                ))}
              </div>
            </div>
          )}
          {side === 'new' && engineTask?.summary?.logicalTables && (
            <div className="wb-glass-well p-3 space-y-1">
              <div className="wb-meta font-medium text-ink-800">跨页逻辑表核验</div>
              <div className="wb-meta wb-num">
                已匹配逻辑表 {engineTask.summary.logicalTables.matchedLogicalCount ?? 0} 张（基准 {engineTask.summary.logicalTables.oldLogicalCount ?? 0} / 新版 {engineTask.summary.logicalTables.newLogicalCount ?? 0}）·
                状态 {COVERAGE_STATUS_LABEL[engineTask.summary.coverage?.tables || ''] || engineTask.summary.coverage?.tables || '未知'}
              </div>
            </div>
          )}
          <div className="rounded-[3px] border border-border-subtle bg-surface-0/75 p-3 text-[13px] leading-relaxed text-ink-800 whitespace-pre-wrap wb-data">
            {rawText || '当前页暂无可读文本流（可能为扫描件或纯图像页）。'}
          </div>
        </div>
      </section>
    );
  };

  return (
    <div className="space-y-8 sm:space-y-9">
      <section id="compare-workbench" aria-label="三栏语义对比工作台" className="dir-sheet wb-studio-frame">
        <div className="wb-bench-toolbar">
          <GlassRadioGroup
            ariaLabel="对比视图模式"
            tall
            value={viewMode}
            onChange={(val) => setViewMode(val)}
            options={[
              { value: 'side', label: '双栏页对照' },
              {
                value: 'reflow',
                label: '跨页重排流',
                disabled: !engineTask,
                title: reflowAvailable
                  ? '查看跨页重排窗口、非 1:1 页面映射拓扑与逻辑表核验状态'
                  : '查看页间匹配拓扑与页面文本流',
              },
              {
                value: 'heatmap',
                label: '视觉热力图',
                disabled: !heatmapReady,
                title: heatmapReady
                  ? '配准前热力图在左，配准后在右。仅针对当前页配对展示。'
                  : '当前任务还没有视觉热力图',
              },
            ]}
          />

          <div className="flex flex-wrap items-center justify-center gap-2 min-w-0">
            <div ref={pageMenuRef} className="relative min-w-[188px] max-w-[280px]">
              <button
                type="button"
                aria-label="选择PDF页码"
                aria-haspopup="listbox"
                aria-expanded={pageMenuOpen}
                className="wb-input inline-flex h-10 w-full items-center justify-between gap-2 px-3 text-left wb-num text-[13.5px]"
                onClick={() => setPageMenuOpen((open) => !open)}
              >
                <span className="truncate">
                  P.{currentPage} / {maxPages}
                  {currentPageMeta?.sectionName ? ` · ${currentPageMeta.sectionName}` : ''}
                </span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-ink-500" />
              </button>
              {pageMenuOpen && (
                <ul
                  role="listbox"
                  aria-label="PDF 页码列表"
                  className="wb-glass-modal absolute left-0 right-0 top-full z-30 mt-1.5 max-h-72 overflow-auto py-1"
                >
                  {allPageComparisons.map((cmp) => (
                    <li key={cmp.pageNumber}>
                      <button
                        type="button"
                        role="option"
                        aria-selected={cmp.pageNumber === currentPage}
                        className={`flex w-full items-center px-3 py-2 text-left wb-num text-[13px] ${
                          cmp.pageNumber === currentPage
                            ? 'bg-brand-50 text-brand-800'
                            : 'text-ink-800 hover:bg-brand-50/70'
                        }`}
                        onClick={() => {
                          goToPage(cmp.pageNumber);
                          setPageMenuOpen(false);
                        }}
                      >
                        P.{cmp.pageNumber} / {maxPages}
                        {cmp.sectionName ? ` · ${cmp.sectionName}` : ''}
                        {cmp.diffCount > 0 ? ` · ${cmp.diffCount} 项差异` : ''}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={ocrInProgress.active || Boolean(aiAuditMap[currentPage]?.loading)}
                onClick={() => void onVerifySinglePage(currentPage)}
                className="wb-btn-secondary h-10"
                title={`对当前第 ${currentPage} 页执行识别与核对`}
              >
                {aiAuditMap[currentPage]?.loading ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <ScanText className="w-3.5 h-3.5" />
                )}
                <span>本页核对</span>
              </button>
              <button
                type="button"
                disabled={ocrInProgress.active}
                onClick={() => void onOneClickVerify()}
                className={`h-10 ${verifyDone ? 'wb-btn-secondary' : 'wb-btn-primary'}`}
                title="对整份合同逐页识别并核对"
              >
                {ocrInProgress.active ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5" />
                )}
                <span>全部页核对</span>
              </button>
              <button
                type="button"
                onClick={() => onSaveVerificationRecord?.()}
                className={`h-10 ${verifyDone ? 'wb-btn-primary' : 'wb-btn-secondary'}`}
                title={
                  oldPdf && newPdf
                    ? '归档当前双版核对结果至验收台账'
                    : '上传合同 PDF 后可归档至验收台账'
                }
              >
                <BookmarkCheck className="w-3.5 h-3.5" />
                <span>归档至验收台账</span>
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2">
            <GlassSwitch
              label="同步缩放"
              checked={syncZoomOn}
              title="关闭时两侧画布可独立缩放；开启后两侧使用同一比例"
              onChange={(next) => {
                setSyncZoomOn(next);
                if (next) setRightZoom(leftZoom);
              }}
            />
            <GlassSwitch
              label="同步滚动"
              checked={syncScrollOn}
              title="开启后两侧画布滚动位置按比例联动；关闭后互不影响"
              onChange={(next) => {
                syncScrollOnRef.current = next;
                setSyncScrollOn(next);
              }}
            />
          </div>
        </div>

        {(enginePhase === 'running' || engineError || ocrInProgress.active || ocrError) && (
          <div className="px-4 sm:px-5 pb-3 flex flex-wrap items-center gap-2">
            {enginePhase === 'running' && (
              <span className="wb-meta text-ink-700">
                {engineProgressText || '全量对比引擎扫描中...'}
                {engineElapsedSec > 0 ? `（已用时 ${engineElapsedSec}s）` : ''}
              </span>
            )}
            {engineError && <span className="wb-meta text-danger">{engineError}</span>}
            {ocrInProgress.active && (
              <span className="wb-badge wb-badge-brand">
                {ocrInProgress.label || '正在识别'}
                {ocrInProgress.total > 0 ? ` ${ocrInProgress.current}/${ocrInProgress.total}` : ''}
              </span>
            )}
            {ocrError && (
              <span className="wb-meta text-danger inline-flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" />
                {ocrError}
              </span>
            )}
          </div>
        )}

        {engineTask && (
          <div className="px-4 sm:px-5 pb-3 space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-[12px]">
              {engineTask.documentType && (
                <span className="wb-badge wb-badge-brand">
                  文档类型：{DOCUMENT_TYPE_LABELS[engineTask.documentType] || engineTask.documentType}
                </span>
              )}
              {engineTask.documentIdentity?.documentKey && (
                <span className="wb-badge wb-num">
                  文档标识：{engineTask.documentIdentity.documentKey}
                </span>
              )}
              {(['text', 'tables', 'vectors', 'images', 'visual', 'ocr', 'qr', 'objects'] as const).map((channel) => {
                const rawStatus = engineTask.summary?.coverage?.[channel];
                if (!rawStatus) return null;
                const statusText = COVERAGE_STATUS_LABEL[rawStatus] || rawStatus;
                const tone =
                  rawStatus === 'verified'
                    ? 'wb-badge-success'
                    : rawStatus === 'partially_verified' ||
                        rawStatus === 'partial_gm' ||
                        rawStatus === 'partial' ||
                        rawStatus === 'degraded' ||
                        rawStatus === 'skipped_by_mode'
                      ? 'wb-badge-warning'
                      : rawStatus === 'failed' || rawStatus === 'error'
                        ? 'wb-badge-danger'
                        : '';
                const channelLabel: Record<string, string> = {
                  text: '正文',
                  tables: '表格',
                  vectors: '矢量',
                  images: '图像',
                  visual: '视觉',
                  ocr: 'OCR',
                  qr: '二维码',
                  objects: 'PDF对象',
                };
                return (
                  <span key={channel} className={`wb-badge ${tone}`}>
                    {channelLabel[channel]}：{statusText}
                  </span>
                );
              })}
              {engineTask.llmAssist && (
                <button
                  type="button"
                  className="wb-badge wb-badge-brand cursor-pointer"
                  aria-expanded={llmDrawerOpen}
                  onClick={() => setLlmDrawerOpen((open) => !open)}
                >
                  AI 辅助分析：{LLM_ASSIST_STATUS_LABEL[engineTask.llmAssist.status] || engineTask.llmAssist.status}
                  <ChevronDown className={`w-3 h-3 transition-transform ${llmDrawerOpen ? 'rotate-180' : ''}`} />
                </button>
              )}
            </div>

            {llmDrawerOpen && engineTask.llmAssist && (
              <div className="wb-glass-well p-3.5 space-y-2 text-[13px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-ink-900">
                    AI 辅助分析（只读建议，不改裁定）
                  </span>
                  <span className="wb-meta wb-num">
                    状态：{LLM_ASSIST_STATUS_LABEL[engineTask.llmAssist.status] || engineTask.llmAssist.status}
                    {typeof engineTask.llmAssist.elapsedMs === 'number' ? ` · ${engineTask.llmAssist.elapsedMs}ms` : ''}
                  </span>
                </div>
                {engineTask.llmAssist.fallbackReason && (
                  <p className="wb-meta text-ink-600">{engineTask.llmAssist.fallbackReason}</p>
                )}
                {engineTask.llmAssist.summary && (
                  <p className="text-ink-700 leading-relaxed">{engineTask.llmAssist.summary}</p>
                )}
                {(engineTask.llmAssist.clusters?.length || 0) > 0 && (
                  <div className="space-y-1">
                    {engineTask.llmAssist.clusters?.map((cl, idx) => (
                      <div key={cl.clusterId || idx} className="rounded-[2px] border border-border-subtle bg-surface-0/70 px-2.5 py-1.5">
                        <span className="wb-badge wb-badge-brand mr-2">{cl.theme || cl.clusterId || `聚类 ${idx + 1}`}</span>
                        <span className="text-ink-800">{cl.explanation || ''}</span>
                      </div>
                    ))}
                  </div>
                )}
                {(engineTask.llmAssist.suggestions?.length || 0) > 0 && (
                  <ul className="space-y-1.5">
                    {engineTask.llmAssist.suggestions?.map((item, idx) => (
                      <li key={idx} className="rounded-[2px] border border-border-subtle bg-surface-0/70 px-2.5 py-1.5">
                        <span className="wb-badge mr-1.5">{item.status || 'LLM_SUGGESTION'}</span>
                        <span className={`wb-badge mr-2 ${item.quoteVerified ? 'wb-badge-success' : 'wb-badge-warning'}`}>
                          {item.quoteVerified ? '原文已核验' : '原文未核验'}
                        </span>
                        <span className="text-ink-800">{item.claim || ''}</span>
                        {item.quote ? <span className="block wb-meta mt-0.5">原件引用：{item.quote}</span> : null}
                      </li>
                    ))}
                  </ul>
                )}
                {(engineTask.llmAssist.conflicts?.length || 0) > 0 && (
                  <div className="rounded-[2px] border border-warning-line bg-warning-soft/75 px-2.5 py-1.5 text-[12.5px] text-warning space-y-1">
                    <div>
                      存在 {engineTask.llmAssist.conflicts?.length} 条与确定性规则不一致的 AI 建议，系统已强制采信确定性裁定（deterministic_authoritative）。
                    </div>
                    {engineTask.llmAssist.conflicts?.slice(0, 3).map((cf, idx) => (
                      <div key={idx} className="text-[12px] opacity-90">
                        {cf.diffId ? `[${cf.diffId}] ` : ''}{cf.llmClaim || 'suggested_dismiss'} → 确定性风险：{cf.deterministicRisk || '—'}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        <div className="wb-bench">
          {viewMode === 'heatmap'
            ? renderHeatPane('old')
            : viewMode === 'reflow'
              ? renderReflowPane('old')
              : renderCanvasPane('old')}
          <div className="wb-bench-split" aria-hidden="true">
            ||
          </div>
          {viewMode === 'heatmap'
            ? renderHeatPane('new')
            : viewMode === 'reflow'
              ? renderReflowPane('new')
              : renderCanvasPane('new')}
          <div className="wb-bench-split" aria-hidden="true">
            ||
          </div>
          <aside className="wb-bench-list" aria-label="差异清单">
            <div className="wb-bench-list-head">
              <input
                type="search"
                value={diffQuery}
                onChange={(e) => setDiffQuery(e.target.value)}
                placeholder="搜索差异"
                aria-label="搜索差异"
                className="wb-input h-9 w-full px-3 text-[13.5px]"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <GlassRadioGroup
                  ariaLabel="差异分类"
                  value={diffKind}
                  onChange={(val) => setDiffKind(val)}
                  options={[
                    { value: 'all', label: '全部' },
                    { value: 'text', label: '文本' },
                    { value: 'table', label: '表格' },
                    { value: 'seal', label: '印章' },
                  ]}
                />
                <GlassSwitch
                  label="高亮差异"
                  checked={highlightOn}
                  title="在左右 PDF 画布上显示/隐藏语义差异定位框"
                  onChange={setHighlightOn}
                />
              </div>
            </div>
            <div ref={listRef} className="wb-bench-list-body">
              {visibleCards.length === 0 ? (
                <p className="px-3 py-8 text-center wb-meta">
                  {changeCards.length === 0
                    ? '当前没有可列出的语义差异。核对完成后，文本、表格与印章差异会显示在这里。'
                    : '没有符合当前搜索或分类的差异。'}
                </p>
              ) : (
                visibleCards.map((card) => {
                  const selected =
                    card.id === pulseId || (card.engineId != null && card.engineId === selectedDiffId);
                  const collapsed = card.exempted && !openExempted[card.id];
                  if (collapsed) {
                    return (
                      <button
                        key={card.id}
                        type="button"
                        data-diff-id={card.engineId || card.id}
                        className="wb-diff-card is-exempted"
                        onClick={() => {
                          setOpenExempted((prev) => ({ ...prev, [card.id]: true }));
                          focusCard(card);
                        }}
                      >
                        <span className="wb-badge">已豁免</span>
                        <span className="wb-meta">
                          {card.typeLabel} · P.{card.page}
                          {card.exemptNote ? ` · ${card.exemptNote}` : ''}
                        </span>
                      </button>
                    );
                  }
                  return (
                    <div
                      key={card.id}
                      role="button"
                      tabIndex={0}
                      data-diff-id={card.engineId || card.id}
                      className={`wb-diff-card ${selected ? 'is-selected' : ''} ${card.exempted ? 'is-exempted' : ''}`}
                      onClick={() => focusCard(card)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault();
                          focusCard(card);
                        }
                      }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className={card.severityClass}>{card.severityLabel}</span>
                          {card.informational && <span className="wb-badge">提示项</span>}
                          <span className="wb-badge">{card.typeLabel}</span>
                          <span className="wb-num text-[12.5px] text-ink-600">P.{card.page}</span>
                        </div>
                        {card.exempted && (
                          <button
                            type="button"
                            className="wb-btn-ghost h-7 px-2 text-[12.5px]"
                            onClick={(event) => {
                              event.stopPropagation();
                              setOpenExempted((prev) => ({ ...prev, [card.id]: false }));
                            }}
                          >
                            收起
                          </button>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <div className="wb-diff-block">
                          <span className="wb-meta block">基准</span>
                          <p className="wb-data text-ink-900 break-all">{card.oldText || '（无对应内容）'}</p>
                        </div>
                        <div className="wb-diff-block">
                          <span className="wb-meta block">候选</span>
                          <p className="wb-data text-ink-900 break-all">{card.newText || '（无对应内容）'}</p>
                        </div>
                      </div>
                      {card.aiHint && <p className="wb-meta text-ink-700">AI 核验建议：{card.aiHint}</p>}
                      {card.exempted ? (
                        <p className="wb-meta">已标记 exempted{card.exemptNote ? ` · ${card.exemptNote}` : ''}</p>
                      ) : null}
                    </div>
                  );
                })
              )}
            </div>
          </aside>
        </div>
      </section>

      <section id="core-field-matrix" className="glass-panel wb-sheet-pad space-y-4" aria-label="核心字段对照矩阵">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5 min-w-0">
            <h3 className="wb-subtitle whitespace-nowrap">核心字段对照矩阵</h3>
            <span className="wb-badge wb-badge-success">一致 {matrixStats.pass}</span>
            <span className="wb-badge wb-badge-danger">差异 {matrixStats.diff}</span>
            <span className="wb-badge">已豁免 {matrixStats.exempted}</span>
            {!(oldPdf && newPdf) && <span className="wb-badge wb-badge-warning">单边预核对</span>}
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <input
              type="search"
              value={matrixQuery}
              onChange={(e) => setMatrixQuery(e.target.value)}
              placeholder="搜索字段或取值"
              aria-label="搜索核心字段"
              className="wb-input h-9 w-full sm:w-48 px-3 text-[13.5px]"
            />
            <GlassRadioGroup
              ariaLabel="核心字段筛选"
              value={matrixFilter}
              onChange={(val) => setMatrixFilter(val)}
              options={[
                { value: 'ALL', label: '全部' },
                { value: 'DIFF', label: '仅看差异' },
                { value: 'EXEMPTED', label: '已豁免' },
              ]}
            />
            {onGoToRecords && (
              <button type="button" className="wb-btn-secondary" onClick={onGoToRecords}>
                前往验收台账
              </button>
            )}
          </div>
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
                  const isErr = !isExempt && isFieldDiff(chk);
                  const isFocusChecked = focusFields ? focusFields.includes(chk.fieldKey) : true;
                  return (
                    <tr
                      key={chk.id}
                      className={`${isErr ? 'is-mismatch' : ''} cursor-pointer`}
                      onClick={() => locateField(chk)}
                    >
                      <td>
                        <div className="flex items-start gap-2.5">
                          {focusFields && onToggleFocusField && (
                            <input
                              type="checkbox"
                              checked={isFocusChecked}
                              onClick={(event) => event.stopPropagation()}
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
                        <div className="wb-matrix-value text-ink-900">
                          {oldPdf ? (
                            chk.oldPdfValue || <span className="italic text-ink-500">[未检出]</span>
                          ) : (
                            <span className="text-ink-600">未上传旧PDF</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <div className={`wb-matrix-value ${isErr ? 'text-danger font-semibold' : 'text-ink-900'}`}>
                          {newPdf ? (
                            chk.newPdfValue || (
                              <span className={`italic ${isErr ? 'text-danger' : 'text-ink-500'}`}>[未检出]</span>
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
                              <span className="wb-badge wb-badge-success">双方一致</span>
                            ) : chk.status === 'OLD_MATCH_XML_ONLY' ? (
                              <span className="wb-badge wb-badge-brand">旧版已提取（待新PDF）</span>
                            ) : chk.status === 'NEW_MATCH_XML_ONLY' ? (
                              <span className="wb-badge wb-badge-brand">新版已提取（待旧PDF）</span>
                            ) : chk.status === 'NEW_PLATFORM_ERR' || chk.status === 'BOTH_DIFF' ? (
                              <span className="wb-badge wb-badge-danger">双方不一致</span>
                            ) : chk.status === 'OLD_PLATFORM_DIFF' ? (
                              <span className="wb-badge wb-badge-warning">
                                {/未检出/.test(chk.note || '') ? '单侧未检出' : '格式/字典差异'}
                              </span>
                            ) : chk.status === 'XML_ONLY' ? (
                              <span className="wb-badge">待上传PDF</span>
                            ) : (
                              <span className="wb-badge wb-badge-warning">均未检出</span>
                            )}
                          </div>
                        </div>
                        {chk.note ? <div className="wb-matrix-note">{chk.note}</div> : null}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        {diffs.length > 0 && <p className="wb-meta text-ink-600">当前有效字段差异 {diffs.length} 项，豁免后会从阻断结论中扣除并保留审计。</p>}
      </section>
    </div>
  );
};
