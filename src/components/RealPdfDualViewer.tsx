import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ContractFieldDiff,
  DomesticVisionProviderInfo,
  PageComparisonSummary,
  PageLineDiff,
  ParsedXmlDataset,
  ThreeWayFieldCheck,
  UploadedPdfDoc,
} from '../types/contract';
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

interface PdfCanvasViewProps {
  doc: UploadedPdfDoc;
  pageNumber: number;
  zoom: number;
  label: string;
  compact?: boolean;
}

const PdfCanvasView: React.FC<PdfCanvasViewProps> = ({
  doc,
  pageNumber,
  zoom,
  label,
  compact = false,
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
      className={`bg-surface-0 rounded-xl border border-border-subtle shadow-sm overflow-hidden relative flex flex-col ${
        compact ? 'min-h-[380px] max-h-[520px]' : 'min-h-[540px]'
      }`}
    >
      {pageNumber > doc.pageCount && (
        <div className="px-3 py-1.5 bg-warning-soft border-b border-warning-line text-[11px] text-warning">
          注意：该 PDF 共 {doc.pageCount} 页，当前展示末页（第 {clampedPage} 页）
        </div>
      )}
      {renderError ? (
        <div className="p-8 text-center text-xs text-danger">
          {renderError}
        </div>
      ) : (
        <div className="relative flex-1 bg-surface-2 flex items-start justify-center p-2 overflow-auto">
          {rendering && (
            <div className="absolute inset-0 bg-white/60 flex items-center justify-center text-xs text-ink-500 z-10">
              正在渲染 {label} 第 {clampedPage} 页...
            </div>
          )}
          <canvas
            ref={canvasRef}
            aria-label={`${label} 第 ${clampedPage} 页画布`}
            className="max-w-full h-auto shadow-xs border border-border-subtle bg-surface-0"
          />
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
  onBatchRecognizePending: () => void;
  onRunAiPageAudit: (pageNumber: number) => void;
  onSaveVerificationRecord?: () => void;
}

export const RealPdfDualViewer: React.FC<RealPdfDualViewerProps> = ({
  parsedXml,
  oldPdf,
  newPdf,
  checks,
  diffs,
  lineDiffs,
  selectedDiffId,
  visionConfigured,
  modelPlatformConfigured,
  modelPlatformModel,
  visionProviders,
  ocrInProgress,
  ocrError,
  aiAuditMap,
  onSelectDiff,
  onRecognizeSinglePage,
  onBatchRecognizePending,
  onRunAiPageAudit,
  onSaveVerificationRecord,
}) => {
  const maxPages = Math.max(
    oldPdf?.pageCount ?? 0,
    newPdf?.pageCount ?? 0,
    1
  );
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [zoom, setZoom] = useState<number>(100);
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

  // Precompute per-page summaries across all 1..maxPages
  const allPageComparisons: PageComparisonSummary[] = useMemo(() => {
    const list: PageComparisonSummary[] = [];
    for (let p = 1; p <= maxPages; p++) {
      const oldEl = oldPdf?.pages.find((pg) => pg.pageNumber === p)?.elements;
      const newEl = newPdf?.pages.find((pg) => pg.pageNumber === p)?.elements;
      list.push(comparePageElements(p, oldEl, newEl, parsedXml));
    }
    return list;
  }, [maxPages, oldPdf, newPdf, parsedXml]);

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

  return (
    <div className="space-y-4">
      {/* Toolbar — page controls share the same 36px control height as「本页 AI 识别」 */}
      <div className="rounded-md bg-surface-2 p-3 sm:p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="wb-meta whitespace-nowrap">
            PDF页码 (共 {maxPages} 页):
          </span>
          <div className="wb-seg h-9 items-stretch">
            <button
              type="button"
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="wb-chip h-full min-w-9 px-2"
              aria-label="上一页"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>

            <select
              aria-label="选择PDF页码"
              value={currentPage}
              onChange={(e) => setCurrentPage(Number(e.target.value))}
              className="h-full min-w-[220px] max-w-[min(100%,420px)] bg-transparent text-ink-900 text-[15px] font-medium px-3 focus:outline-hidden cursor-pointer"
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
              onClick={() => setCurrentPage((p) => Math.min(maxPages, p + 1))}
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
            <LayoutGrid className="w-3.5 h-3.5 text-brand-600" />
            <span>{showPageMap ? '收起全部页码索引' : '展开全部页码索引'}</span>
          </button>
        </div>

        {/* Sub view switcher */}
        <div className="wb-seg h-9 items-stretch">
          <button
            type="button"
            onClick={() => setSubView('elements')}
            className={`wb-chip h-full ${subView === 'elements' ? 'wb-chip-active' : ''}`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>逐页要素识别与对比</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('canvas')}
            className={`wb-chip h-full ${subView === 'canvas' ? 'wb-chip-active' : ''}`}
          >
            <Columns2 className="w-3.5 h-3.5" />
            <span>双屏画布对照</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('textDiff')}
            className={`wb-chip h-full ${subView === 'textDiff' ? 'wb-chip-active' : ''}`}
          >
            <AlignLeft className="w-3.5 h-3.5" />
            <span>文本行 Diff</span>
          </button>
        </div>

        {/* Zoom */}
        <div className="flex items-center gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(70, z - 15))}
            className="p-1.5 bg-surface-0 hover:bg-brand-50 rounded-md border border-border-subtle text-ink-700"
            aria-label="缩小"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <span className="w-12 text-center font-mono text-ink-700">
            {zoom}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(145, z + 15))}
            className="p-1.5 bg-surface-0 hover:bg-brand-50 rounded-md border border-border-subtle text-ink-700"
            aria-label="放大"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* All-Pages Section Navigator Strip (works smoothly for 46+ pages) */}
      {showPageMap && (() => {
        const pageEntries = allPageComparisons.map((cmp) => {
          const oEl = oldPdf?.pages.find((p) => p.pageNumber === cmp.pageNumber)?.elements;
          const nEl = newPdf?.pages.find((p) => p.pageNumber === cmp.pageNumber)?.elements;
          const anyPendingOcr = Boolean(oEl?.needsVisionOcr || nEl?.needsVisionOcr);
          const anyHybridPending = Boolean(
            oEl?.recognitionMode === 'HYBRID_PENDING' ||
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
          const statusGroup: 'PENDING_OCR' | 'HYBRID_PENDING' | 'OCR_DONE' | 'VECTOR_TEXT' =
            anyPendingOcr
              ? 'PENDING_OCR'
              : anyHybridPending
              ? 'HYBRID_PENDING'
              : anyAiDone
              ? 'OCR_DONE'
              : 'VECTOR_TEXT';

          return { cmp, statusGroup };
        });

        const counts = {
          all: pageEntries.length,
          pendingOcr: pageEntries.filter((e) => e.statusGroup === 'PENDING_OCR').length,
          hybridPending: pageEntries.filter((e) => e.statusGroup === 'HYBRID_PENDING').length,
          done: pageEntries.filter(
            (e) => e.statusGroup === 'VECTOR_TEXT' || e.statusGroup === 'OCR_DONE'
          ).length,
          diff: pageEntries.filter((e) => e.cmp.diffCount > 0).length,
        };

        const visibleEntries = pageEntries.filter((e) => {
          if (pageFilter === 'PENDING_OCR') return e.statusGroup === 'PENDING_OCR';
          if (pageFilter === 'HYBRID_PENDING') return e.statusGroup === 'HYBRID_PENDING';
          if (pageFilter === 'DONE')
            return e.statusGroup === 'VECTOR_TEXT' || e.statusGroup === 'OCR_DONE';
          if (pageFilter === 'DIFF') return e.cmp.diffCount > 0;
          return true;
        });

        return (
          <div className="rounded-md bg-surface-2 p-4 sm:p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="wb-title">
                全合同逐页章节索引与识别状态
              </h3>
              <div className="flex flex-wrap items-center gap-3 wb-meta">
                <span className="inline-flex items-center gap-1.5" title="文本与表格已从PDF矢量层无损抽取，无需OCR，可直接对比">
                  <span className="w-2 h-2 rounded-full bg-success inline-block" />
                  矢量全文已解析
                </span>
                <span className="inline-flex items-center gap-1.5" title="图片/混合页已完成AI视觉或内置本地OCR识别并入库">
                  <span className="w-2 h-2 rounded-full bg-brand-600 inline-block" />
                  视觉/OCR已识别
                </span>
                <span className="inline-flex items-center gap-1.5" title="矢量文字已有，但含电子印章/二维码/签名图像，建议点击本页核验">
                  <span className="w-2 h-2 rounded-full bg-brand-400 inline-block" />
                  图文混合·含印章待核验
                </span>
                <span className="inline-flex items-center gap-1.5" title="正文为纯图片/扫描页，点击该页的「立即识别」或「一键识别全部合同页」">
                  <span className="w-2 h-2 rounded-full bg-warning inline-block" />
                  纯图片页·待OCR
                </span>
                <span className="inline-flex items-center gap-1.5" title="独立差异角标：表示双版在该页检出差异">
                  <span className="wb-badge wb-badge-danger">N差</span>
                  含差异角标
                </span>
              </div>
            </div>

            <p className="wb-meta">
              点击页码定位对比；识别状态与差异角标独立显示。
            </p>

            {/* Filter & Action Guide Row */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-brand-50 px-3 py-2">
              <div className="wb-seg">
                {[
                  { id: 'ALL' as const, label: `全部 (${counts.all})` },
                  { id: 'PENDING_OCR' as const, label: `纯图片待OCR (${counts.pendingOcr})` },
                  { id: 'HYBRID_PENDING' as const, label: `含印章待核验 (${counts.hybridPending})` },
                  { id: 'DONE' as const, label: `可直接对比 (${counts.done})` },
                  { id: 'DIFF' as const, label: `含差异页 (${counts.diff})` },
                ].map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setPageFilter(f.id)}
                    className={
                      pageFilter === f.id ? 'wb-chip wb-chip-active' : 'wb-chip'
                    }
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <span className="wb-meta">
                操作指引：
                <strong className="text-warning">橙点页</strong>点「立即识别」或「一键识别全部合同页」；
                <strong className="text-brand-700">蓝点页</strong>可选验印章；
                <strong className="text-success">绿点页</strong>已就绪直接比对
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-2 max-h-56 overflow-y-auto pr-1">
              {visibleEntries.map(({ cmp, statusGroup }) => {
                const isActive = cmp.pageNumber === currentPage;
                const dotColor =
                  statusGroup === 'PENDING_OCR'
                    ? 'bg-warning'
                    : statusGroup === 'HYBRID_PENDING'
                    ? 'bg-brand-400'
                    : statusGroup === 'OCR_DONE'
                    ? 'bg-brand-600'
                    : 'bg-success';

                const tileStyle = isActive
                  ? 'bg-surface-0 text-ink-900 ring-2 ring-brand-600'
                  : cmp.diffCount > 0
                  ? 'bg-danger-soft border-danger-line text-danger hover:bg-danger-soft'
                  : statusGroup === 'PENDING_OCR'
                  ? 'bg-warning-soft border-warning-line text-ink-900 hover:bg-warning-soft'
                  : statusGroup === 'HYBRID_PENDING'
                  ? 'bg-brand-50 border-brand-100 text-ink-900 hover:bg-brand-100/70'
                  : statusGroup === 'OCR_DONE'
                  ? 'bg-brand-50/80 border-brand-100 text-ink-900 hover:bg-brand-100/70'
                  : 'bg-success-soft border-success-line text-ink-900 hover:bg-success-soft';

                return (
                  <button
                    key={cmp.pageNumber}
                    type="button"
                    onClick={() => setCurrentPage(cmp.pageNumber)}
                    className={`p-1.5 rounded border text-left transition-all text-[10px] ${tileStyle}`}
                  >
                    <div className="flex items-center justify-between gap-1 font-mono font-bold">
                      <span className="inline-flex items-center gap-1">
                        <span className={`w-2 h-2 rounded-full shrink-0 ${dotColor}`} />
                        <span>P.{cmp.pageNumber}</span>
                      </span>
                      {cmp.diffCount > 0 && (
                        <span
                          className={`px-1 rounded text-[9px] font-bold ${
                            isActive
                              ? 'bg-danger text-white'
                              : 'bg-danger text-white'
                          }`}
                        >
                          {cmp.diffCount}差
                        </span>
                      )}
                    </div>
                    <div
                      className={`truncate mt-0.5 ${
                        isActive ? 'text-brand-700' : 'text-ink-600'
                      }`}
                      title={cmp.sectionName}
                    >
                      {cmp.sectionName}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        );
      })()}

      {/* Main Content */}
      {subView === 'elements' && (
        <div className="space-y-4">
          {/* Collapsible Dual Canvas Preview */}
          <div className="bg-surface-0 rounded-xl border border-border-subtle overflow-hidden shadow-sm">
            <div className="px-3.5 py-2 bg-brand-50 border-b border-border-subtle flex items-center justify-between text-xs">
              <span className="font-bold text-ink-900">
                第 {currentPage} 页原件画面预览（{currentComparison.sectionName}）
              </span>
              <button
                type="button"
                onClick={() => setShowCanvasPreview((s) => !s)}
                className="inline-flex items-center gap-1 text-xs text-brand-700 hover:text-brand-900 font-medium"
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
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 p-3">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between px-2.5 py-1 bg-success-soft text-success border border-success-line rounded text-xs font-semibold">
                    <span className="truncate">
                      【旧打印平台 PDF】
                      {oldPdf ? ` ${oldPdf.fileName}` : ' (未上传)'}
                    </span>
                    <span className="text-[10px] font-mono">
                      {oldPdf ? `P.${currentPage}/${oldPdf.pageCount}` : 'DEMO'}
                    </span>
                  </div>
                  {oldPdf ? (
                    <PdfCanvasView
                      doc={oldPdf}
                      pageNumber={currentPage}
                      zoom={zoom}
                      label="旧平台PDF"
                      compact={true}
                    />
                  ) : (
                    <div className="h-[380px] rounded-xl border border-dashed border-border-strong bg-surface-0 flex items-center justify-center text-xs text-ink-400">
                      未上传旧平台 PDF
                    </div>
                  )}
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between px-2.5 py-1 bg-danger-soft text-danger border border-danger-line rounded text-xs font-semibold">
                    <span className="truncate">
                      【新打印平台 PDF】
                      {newPdf ? ` ${newPdf.fileName}` : ' (未上传 · 可上传对照)'}
                    </span>
                    <span className="text-[10px] font-mono">
                      {newPdf ? `P.${currentPage}/${newPdf.pageCount}` : '待上传'}
                    </span>
                  </div>
                  {newPdf ? (
                    <PdfCanvasView
                      doc={newPdf}
                      pageNumber={currentPage}
                      zoom={zoom}
                      label="新平台PDF"
                      compact={true}
                    />
                  ) : (
                    <div className="h-[380px] rounded-xl border border-dashed border-border-strong bg-surface-0 flex flex-col items-center justify-center text-xs text-ink-500 p-6 text-center gap-2">
                      <FileText className="w-8 h-8 text-ink-400" />
                      <p>
                        请在上方「3. 新打印平台合同 PDF」上传新平台生成的合同进行双屏画布与逐页要素级比对；
                        <br />
                        当前可直接下方查看【旧版基准】第 {currentPage} 页已识别的全部结构化对比要素。
                      </p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Full Per-Page Elements Inspector */}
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
            onBatchRecognizePending={onBatchRecognizePending}
            onRunAiPageAudit={onRunAiPageAudit}
          />
        </div>
      )}

      {subView === 'canvas' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 bg-surface-2 p-4 rounded-xl border border-border-subtle">
          {/* Left: Old PDF */}
          <div className="space-y-2">
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-success-soft text-success border border-success-line rounded text-xs font-semibold">
              <div className="flex items-center gap-1.5 truncate">
                <FileCheck2 className="w-4 h-4 text-success shrink-0" />
                <span className="truncate">
                  【旧打印平台 PDF】
                  {oldPdf ? ` ${oldPdf.fileName}` : ' (未上传，暂示模拟基准)'}
                </span>
              </div>
              <span className="text-[10px] bg-success-line px-2 py-0.5 rounded font-mono shrink-0">
                {oldPdf ? `${oldPdf.pageCount}P` : 'DEMO'}
              </span>
            </div>

            {oldPdf ? (
              <PdfCanvasView
                doc={oldPdf}
                pageNumber={currentPage}
                zoom={zoom}
                label="旧平台PDF"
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
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-danger-soft text-danger border border-danger-line rounded text-xs font-semibold">
              <div className="flex items-center gap-1.5 truncate">
                <AlertTriangle className="w-4 h-4 text-danger shrink-0" />
                <span className="truncate">
                  【新打印平台 PDF】
                  {newPdf ? ` ${newPdf.fileName}` : ' (未上传，暂示模拟缺陷)'}
                </span>
              </div>
              <span className="text-[10px] bg-danger-line px-2 py-0.5 rounded font-mono shrink-0">
                {newPdf ? `${newPdf.pageCount}P` : 'DEMO'}
              </span>
            </div>

            {newPdf ? (
              <PdfCanvasView
                doc={newPdf}
                pageNumber={currentPage}
                zoom={zoom}
                label="新平台PDF"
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
        <div className="bg-surface-0 rounded-xl border border-border-subtle shadow-sm overflow-hidden">
          <div className="px-4 py-3 bg-brand-50 border-b border-border-subtle flex items-center justify-between text-xs">
            <span className="font-bold text-ink-900">
              第 {currentPage} 页（{currentComparison.sectionName}）完整识别文本逐行比对（差异行数：
              {currentPageLineDiffs.length}）
            </span>
            <span className="text-ink-500 font-mono">
              旧页行数: {currentOldLines.length} | 新页行数: {currentNewLines.length}
            </span>
          </div>

          {currentPageLineDiffs.length > 0 ? (
            <div className="divide-y divide-border-subtle text-xs">
              {currentPageLineDiffs.map((ld, i) => (
                <div
                  key={i}
                  className="grid grid-cols-1 md:grid-cols-12 gap-2 p-3 hover:bg-surface-2"
                >
                  <div className="md:col-span-2 flex items-center gap-2 font-mono">
                    <span className="px-1.5 py-0.5 bg-surface-2 border border-border-subtle rounded text-[10px] text-ink-700">
                      行 #{ld.lineIndex}
                    </span>
                    {ld.xmlMatched && (
                      <span className="wb-badge-brand px-1.5 py-0.5 text-[10px] font-bold">
                        XML命中
                      </span>
                    )}
                  </div>
                  <div className="md:col-span-5 bg-success-soft border border-success-line rounded p-2 font-mono text-success break-all">
                    <span className="text-[10px] text-success block mb-0.5">
                      旧平台PDF:
                    </span>
                    {ld.oldLine || <em className="text-ink-400">(空行)</em>}
                  </div>
                  <div className="md:col-span-5 bg-danger-soft border border-danger-line rounded p-2 font-mono text-danger break-all">
                    <span className="text-[10px] text-danger block mb-0.5">
                      新平台PDF:
                    </span>
                    {ld.newLine || <em className="text-ink-400">(空行)</em>}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-8 text-center text-xs text-ink-500">
              {oldPdf && newPdf
                ? `第 ${currentPage} 页文本行级比对完全一致（无差异行）`
                : '需同时上传旧平台PDF与新平台PDF后方可进行逐页文本行 Diff（单侧上传请在「逐页要素识别与对比」查看识别结果）。'}
            </div>
          )}
        </div>
      )}

      {/* Three-Way Field Matrix Summary right below the viewer */}
      <section className="mt-8 space-y-4" aria-label="三方核心字段自动核对矩阵">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 flex-wrap min-w-0">
              <FileText className="w-4 h-4 text-brand-600 shrink-0" />
              <h3 className="wb-title">
                XML × 旧平台PDF × 新平台PDF 三方核心字段自动核对矩阵
              </h3>
              {oldPdf && newPdf ? (
                <span className="wb-badge wb-badge-brand">三方全量对比中</span>
              ) : (
                <span className="wb-badge wb-badge-brand">
                  {newPdf
                    ? '单边预核对（新PDF × XML）'
                    : '单边预核对（旧PDF × XML）'}
                </span>
              )}
            </div>
            <div className="flex items-center gap-3 wb-meta">
              <span>
                共核对{' '}
                <strong className="font-mono tabular-nums text-brand-900">
                  {checks.length}
                </strong>{' '}
                项 ·{' '}
                {oldPdf && newPdf ? (
                  <>
                    差异{' '}
                    <strong className="font-mono tabular-nums text-danger">
                      {diffs.length}
                    </strong>
                  </>
                ) : (
                  <>
                    与 XML 不一致{' '}
                    <strong className="font-mono tabular-nums text-danger">
                      {
                        checks.filter(
                          (c) =>
                            c.status === 'NEW_PLATFORM_ERR' ||
                            c.status === 'OLD_PLATFORM_DIFF' ||
                            c.status === 'BOTH_DIFF'
                        ).length
                      }
                    </strong>
                  </>
                )}
              </span>
              {onSaveVerificationRecord && (
                <button
                  type="button"
                  onClick={onSaveVerificationRecord}
                  className="wb-btn-primary"
                >
                  <BookmarkCheck className="w-3.5 h-3.5" />
                  <span>保存为验证记录</span>
                </button>
              )}
            </div>
          </div>

          <div className="wb-matrix-wrap">
            <table className="wb-matrix">
              <thead>
                <tr>
                  <th>核对字段</th>
                  <th>承保中心 XML 真实值</th>
                  <th className="wb-matrix-col-old">旧平台 PDF 抽取值</th>
                  <th className="wb-matrix-col-new">新平台 PDF 抽取值</th>
                  <th>比对结论</th>
                </tr>
              </thead>
              <tbody>
                {checks.map((chk) => {
                  const isErr =
                    chk.status === 'NEW_PLATFORM_ERR' ||
                    chk.status === 'BOTH_DIFF' ||
                    chk.status === 'OLD_PLATFORM_DIFF';

                  return (
                    <tr
                      key={chk.id}
                      className={isErr ? 'is-mismatch' : undefined}
                    >
                      <td>
                        <div className="wb-matrix-field">{chk.fieldLabel}</div>
                        <div className="wb-matrix-xpath">{chk.xmlXPath}</div>
                      </td>
                      <td>
                        <div className="wb-matrix-value text-ink-800">
                          {chk.xmlValue || '(空)'}
                        </div>
                      </td>
                      <td>
                        <div className="wb-matrix-value text-success">
                          {oldPdf ? (
                            chk.oldPdfValue || (
                              <span className="italic text-ink-600">[未检出]</span>
                            )
                          ) : (
                            <span className="text-ink-600">未上传旧PDF</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <div className="wb-matrix-value text-danger">
                          {newPdf ? (
                            chk.newPdfValue || (
                              <span className="italic text-danger">[未检出]</span>
                            )
                          ) : (
                            <span className="text-ink-600">未上传新PDF</span>
                          )}
                        </div>
                      </td>
                      <td>
                        {chk.status === 'MATCH' ? (
                          <span className="wb-badge wb-badge-success">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            三方一致
                          </span>
                        ) : chk.status === 'OLD_MATCH_XML_ONLY' ? (
                          <span className="wb-badge wb-badge-brand">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            旧PDF与XML一致
                          </span>
                        ) : chk.status === 'NEW_MATCH_XML_ONLY' ? (
                          <span className="wb-badge wb-badge-brand">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            新PDF与XML一致
                          </span>
                        ) : chk.status === 'NEW_PLATFORM_ERR' ? (
                          <span className="wb-badge wb-badge-danger">
                            <XCircle className="w-3.5 h-3.5" />
                            {oldPdf ? '新平台错误' : '新PDF与XML不符'}
                          </span>
                        ) : chk.status === 'OLD_PLATFORM_DIFF' ? (
                          <span className="wb-badge wb-badge-warning">
                            <AlertTriangle className="w-3.5 h-3.5" />
                            {newPdf ? '字典/格式差异' : '旧PDF与XML不符'}
                          </span>
                        ) : chk.status === 'XML_ONLY' ? (
                          <span className="wb-badge">仅加载XML</span>
                        ) : (
                          <span className="wb-badge wb-badge-danger">
                            <AlertTriangle className="w-3.5 h-3.5" />
                            双向均不符
                          </span>
                        )}
                        {chk.note ? (
                          <div className="wb-matrix-note">{chk.note}</div>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
      </section>
    </div>
  );
};
