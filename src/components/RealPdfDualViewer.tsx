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
  Wrench,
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
      className={`bg-white rounded-md border border-slate-300 shadow-sm overflow-hidden relative flex flex-col ${
        compact ? 'min-h-[380px] max-h-[520px]' : 'min-h-[540px]'
      }`}
    >
      {pageNumber > doc.pageCount && (
        <div className="px-3 py-1.5 bg-amber-50 border-b border-amber-200 text-[11px] text-amber-800">
          注意：该 PDF 共 {doc.pageCount} 页，当前展示末页（第 {clampedPage} 页）
        </div>
      )}
      {renderError ? (
        <div className="p-8 text-center text-xs text-rose-700">
          {renderError}
        </div>
      ) : (
        <div className="relative flex-1 bg-slate-50 flex items-start justify-center p-2 overflow-auto">
          {rendering && (
            <div className="absolute inset-0 bg-white/60 flex items-center justify-center text-xs text-slate-600 z-10">
              正在渲染 {label} 第 {clampedPage} 页...
            </div>
          )}
          <canvas
            ref={canvasRef}
            aria-label={`${label} 第 ${clampedPage} 页画布`}
            className="max-w-full h-auto shadow-xs border border-slate-200 bg-white"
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
  onNavigateToFix: (id: string) => void;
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
  onNavigateToFix,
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
      {/* Toolbar */}
      <div className="bg-blue-700 text-white rounded-lg p-3 sm:p-4 shadow-md flex flex-wrap items-center justify-between gap-3 border border-blue-800">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs text-blue-100 font-medium">
            PDF页码 (共 {maxPages} 页):
          </span>
          <div className="flex items-center bg-blue-800 rounded-md border border-blue-600 p-0.5">
            <button
              type="button"
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="p-1.5 hover:bg-blue-600 disabled:opacity-30 rounded text-blue-100"
              aria-label="上一页"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>

            <select
              aria-label="选择PDF页码"
              value={currentPage}
              onChange={(e) => setCurrentPage(Number(e.target.value))}
              className="bg-blue-800 text-white text-xs font-medium px-2 py-1 focus:outline-hidden cursor-pointer"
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
              className="p-1.5 hover:bg-blue-600 disabled:opacity-30 rounded text-blue-100"
              aria-label="下一页"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowPageMap((s) => !s)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded bg-blue-800 hover:bg-blue-600 border border-blue-600 text-xs text-white"
          >
            <LayoutGrid className="w-3.5 h-3.5 text-blue-200" />
            <span>{showPageMap ? '收起全部页码索引' : '展开全部页码索引'}</span>
          </button>
        </div>

        {/* Sub view switcher */}
        <div className="flex items-center bg-blue-800 rounded-md border border-blue-600 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setSubView('elements')}
            className={`flex items-center gap-1.5 px-3 py-1 rounded transition-colors ${
              subView === 'elements'
                ? 'bg-white text-blue-700 font-bold shadow-xs'
                : 'text-blue-100 hover:text-white hover:bg-blue-600/60'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>逐页要素识别与对比</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('canvas')}
            className={`flex items-center gap-1.5 px-3 py-1 rounded transition-colors ${
              subView === 'canvas'
                ? 'bg-white text-blue-700 font-bold shadow-xs'
                : 'text-blue-100 hover:text-white hover:bg-blue-600/60'
            }`}
          >
            <Columns2 className="w-3.5 h-3.5" />
            <span>双屏画布对照</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('textDiff')}
            className={`flex items-center gap-1.5 px-3 py-1 rounded transition-colors ${
              subView === 'textDiff'
                ? 'bg-white text-blue-700 font-bold shadow-xs'
                : 'text-blue-100 hover:text-white hover:bg-blue-600/60'
            }`}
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
            className="p-1.5 bg-blue-800 hover:bg-blue-600 rounded border border-blue-600 text-white"
            aria-label="缩小"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <span className="w-12 text-center font-mono text-blue-100">
            {zoom}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(145, z + 15))}
            className="p-1.5 bg-blue-800 hover:bg-blue-600 rounded border border-blue-600 text-white"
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
          <div className="bg-white rounded-lg border border-blue-200 p-3 shadow-xs space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-bold text-blue-950">
                全合同逐页章节索引与识别状态（点击页码定位对比；识别状态与差异角标独立显示）
              </span>
              <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600">
                <span className="inline-flex items-center gap-1" title="文本与表格已从PDF矢量层无损抽取，无需OCR，可直接对比">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 inline-block" />
                  矢量全文已解析
                </span>
                <span className="inline-flex items-center gap-1" title="图片/混合页已完成AI视觉或内置本地OCR识别并入库">
                  <span className="w-2 h-2 rounded-full bg-blue-500 inline-block" />
                  视觉/OCR已识别
                </span>
                <span className="inline-flex items-center gap-1" title="矢量文字已有，但含电子印章/二维码/签名图像，建议点击本页核验">
                  <span className="w-2 h-2 rounded-full bg-violet-500 inline-block" />
                  图文混合·含印章待核验
                </span>
                <span className="inline-flex items-center gap-1" title="正文为纯图片/扫描页，点击该页的「立即识别」或「一键识别全部图片页」">
                  <span className="w-2 h-2 rounded-full bg-amber-500 inline-block" />
                  纯图片页·待OCR
                </span>
                <span className="inline-flex items-center gap-1" title="独立差异角标：表示双版在该页检出差异">
                  <span className="px-1 rounded bg-rose-600 text-white text-[9px] font-bold">
                    N差
                  </span>
                  含差异角标
                </span>
              </div>
            </div>

            {/* Filter & Action Guide Row */}
            <div className="flex flex-wrap items-center justify-between gap-2 bg-blue-50/70 border border-blue-100 rounded-md px-2.5 py-1.5 text-[11px]">
              <div className="flex items-center gap-1.5 flex-wrap">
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
                    className={`px-2 py-0.5 rounded font-medium transition-colors ${
                      pageFilter === f.id
                        ? 'bg-blue-600 text-white font-bold'
                        : 'bg-white text-blue-900 border border-blue-200 hover:bg-blue-100'
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <span className="text-slate-600">
                操作指引：
                <strong className="text-amber-700">橙点页</strong>点下方「立即识别」或「一键识别全部」；
                <strong className="text-violet-700">紫点页</strong>可选验印章；
                <strong className="text-emerald-700">绿/蓝点页</strong>已就绪直接比对
              </span>
            </div>

            <div className="grid grid-cols-3 sm:grid-cols-6 md:grid-cols-8 lg:grid-cols-10 gap-1.5 max-h-48 overflow-y-auto pr-1">
              {visibleEntries.map(({ cmp, statusGroup }) => {
                const isActive = cmp.pageNumber === currentPage;
                const dotColor =
                  statusGroup === 'PENDING_OCR'
                    ? 'bg-amber-500'
                    : statusGroup === 'HYBRID_PENDING'
                    ? 'bg-violet-500'
                    : statusGroup === 'OCR_DONE'
                    ? 'bg-blue-500'
                    : 'bg-emerald-500';

                const tileStyle = isActive
                  ? 'bg-blue-600 text-white border-blue-700 ring-2 ring-blue-300'
                  : cmp.diffCount > 0
                  ? 'bg-rose-50/70 border-rose-300 text-rose-950 hover:bg-rose-100'
                  : statusGroup === 'PENDING_OCR'
                  ? 'bg-amber-50/70 border-amber-200 text-slate-800 hover:bg-amber-100/70'
                  : statusGroup === 'HYBRID_PENDING'
                  ? 'bg-violet-50/60 border-violet-200 text-slate-800 hover:bg-violet-100/70'
                  : statusGroup === 'OCR_DONE'
                  ? 'bg-sky-50/60 border-sky-200 text-slate-800 hover:bg-sky-100/70'
                  : 'bg-emerald-50/40 border-emerald-200 text-slate-800 hover:bg-emerald-50';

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
                              ? 'bg-rose-500 text-white'
                              : 'bg-rose-600 text-white'
                          }`}
                        >
                          {cmp.diffCount}差
                        </span>
                      )}
                    </div>
                    <div
                      className={`truncate mt-0.5 ${
                        isActive ? 'text-blue-100' : 'text-slate-600'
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
          <div className="bg-blue-50/40 rounded-lg border border-blue-200 overflow-hidden">
            <div className="px-3.5 py-2 bg-blue-50 border-b border-blue-200 flex items-center justify-between text-xs">
              <span className="font-bold text-blue-950">
                第 {currentPage} 页原件画面预览（{currentComparison.sectionName}）
              </span>
              <button
                type="button"
                onClick={() => setShowCanvasPreview((s) => !s)}
                className="inline-flex items-center gap-1 text-xs text-blue-700 hover:text-blue-950 font-medium"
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
                  <div className="flex items-center justify-between px-2.5 py-1 bg-emerald-50 text-emerald-900 border border-emerald-300 rounded text-xs font-semibold">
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
                    <div className="h-[380px] rounded border border-dashed border-slate-300 bg-white flex items-center justify-center text-xs text-slate-400">
                      未上传旧平台 PDF
                    </div>
                  )}
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between px-2.5 py-1 bg-rose-50 text-rose-900 border border-rose-300 rounded text-xs font-semibold">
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
                    <div className="h-[380px] rounded border border-dashed border-slate-300 bg-white flex flex-col items-center justify-center text-xs text-slate-500 p-6 text-center gap-2">
                      <FileText className="w-8 h-8 text-slate-300" />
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
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 bg-slate-100 p-4 rounded-lg border border-slate-300">
          {/* Left: Old PDF */}
          <div className="space-y-2">
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-emerald-50 text-emerald-900 border border-emerald-300 rounded text-xs font-semibold">
              <div className="flex items-center gap-1.5 truncate">
                <FileCheck2 className="w-4 h-4 text-emerald-700 shrink-0" />
                <span className="truncate">
                  【旧打印平台 PDF】
                  {oldPdf ? ` ${oldPdf.fileName}` : ' (未上传，暂示模拟基准)'}
                </span>
              </div>
              <span className="text-[10px] bg-emerald-200/80 px-2 py-0.5 rounded font-mono shrink-0">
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
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-rose-50 text-rose-900 border border-rose-300 rounded text-xs font-semibold">
              <div className="flex items-center gap-1.5 truncate">
                <AlertTriangle className="w-4 h-4 text-rose-700 shrink-0" />
                <span className="truncate">
                  【新打印平台 PDF】
                  {newPdf ? ` ${newPdf.fileName}` : ' (未上传，暂示模拟缺陷)'}
                </span>
              </div>
              <span className="text-[10px] bg-rose-200/80 px-2 py-0.5 rounded font-mono shrink-0">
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
        <div className="bg-white rounded-lg border border-blue-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 bg-blue-700 text-white flex items-center justify-between text-xs">
            <span className="font-bold">
              第 {currentPage} 页（{currentComparison.sectionName}）完整识别文本逐行比对（差异行数：
              {currentPageLineDiffs.length}）
            </span>
            <span className="text-blue-100 font-mono">
              旧页行数: {currentOldLines.length} | 新页行数: {currentNewLines.length}
            </span>
          </div>

          {currentPageLineDiffs.length > 0 ? (
            <div className="divide-y divide-slate-200 text-xs">
              {currentPageLineDiffs.map((ld, i) => (
                <div
                  key={i}
                  className="grid grid-cols-1 md:grid-cols-12 gap-2 p-3 hover:bg-slate-50"
                >
                  <div className="md:col-span-2 flex items-center gap-2 font-mono">
                    <span className="px-1.5 py-0.5 bg-slate-100 border border-slate-200 rounded text-[10px] text-slate-700">
                      行 #{ld.lineIndex}
                    </span>
                    {ld.xmlMatched && (
                      <span className="px-1.5 py-0.5 bg-indigo-100 text-indigo-800 rounded text-[10px] font-bold">
                        XML命中
                      </span>
                    )}
                  </div>
                  <div className="md:col-span-5 bg-emerald-50/70 border border-emerald-200 rounded p-2 font-mono text-emerald-950 break-all">
                    <span className="text-[10px] text-emerald-700 block mb-0.5">
                      旧平台PDF:
                    </span>
                    {ld.oldLine || <em className="text-slate-400">(空行)</em>}
                  </div>
                  <div className="md:col-span-5 bg-rose-50/70 border border-rose-200 rounded p-2 font-mono text-rose-950 break-all">
                    <span className="text-[10px] text-rose-700 block mb-0.5">
                      新平台PDF:
                    </span>
                    {ld.newLine || <em className="text-slate-400">(空行)</em>}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-8 text-center text-xs text-slate-500">
              {oldPdf && newPdf
                ? `第 ${currentPage} 页文本行级比对完全一致（无差异行）`
                : '需同时上传旧平台PDF与新平台PDF后方可进行逐页文本行 Diff（单侧上传请在「逐页要素识别与对比」查看识别结果）。'}
            </div>
          )}
        </div>
      )}

      {/* Three-Way Field Matrix Summary right below the viewer */}
      <div className="bg-white rounded-lg border border-blue-200 shadow-sm overflow-hidden">
        <div className="px-4 py-3 bg-blue-50/70 border-b border-blue-200 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-wrap">
            <FileText className="w-4 h-4 text-blue-600" />
            <h3 className="text-sm font-bold text-blue-950">
              XML × 旧平台PDF × 新平台PDF 三方核心字段自动核对矩阵
            </h3>
            {oldPdf && newPdf ? (
              <span className="px-2 py-0.5 rounded bg-blue-600 text-white text-[10px] font-bold">
                三方全量对比中
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-300 text-[10px] font-bold">
                {newPdf
                  ? '单边预核对 (新PDF × XML，旧PDF未上传)'
                  : '单边预核对 (旧PDF × XML，新PDF未上传)'}
              </span>
            )}
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-600">
            <span>
              共核对 <strong className="text-blue-900">{checks.length}</strong> 项核心字段 ·{' '}
              {oldPdf && newPdf ? (
                <>
                  检出 <strong className="text-rose-600">{diffs.length}</strong> 项差异
                </>
              ) : (
                <>
                  与XML不一致{' '}
                  <strong className="text-rose-600">
                    {
                      checks.filter(
                        (c) =>
                          c.status === 'NEW_PLATFORM_ERR' ||
                          c.status === 'OLD_PLATFORM_DIFF' ||
                          c.status === 'BOTH_DIFF'
                      ).length
                    }
                  </strong>{' '}
                  项
                </>
              )}
            </span>
            {onSaveVerificationRecord && (
              <button
                type="button"
                onClick={onSaveVerificationRecord}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-bold shadow-xs transition-colors"
              >
                <BookmarkCheck className="w-3.5 h-3.5" />
                <span>保存为验证记录</span>
              </button>
            )}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-blue-700 text-white text-[11px]">
                <th className="py-2 px-3">核对字段</th>
                <th className="py-2 px-3">承保中心 XML 真实值</th>
                <th className="py-2 px-3 bg-blue-800/70 text-emerald-200">
                  旧平台 PDF 抽取值
                </th>
                <th className="py-2 px-3 bg-blue-800/70 text-sky-200">
                  新平台 PDF 抽取值
                </th>
                <th className="py-2 px-3">比对结论</th>
                <th className="py-2 px-3 w-24 text-center">定位修复</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {checks.map((chk) => {
                const matchedDiff = diffs.find((d) => d.fieldKey === chk.fieldKey);
                const isErr =
                  chk.status === 'NEW_PLATFORM_ERR' ||
                  chk.status === 'BOTH_DIFF' ||
                  chk.status === 'OLD_PLATFORM_DIFF';

                return (
                  <tr
                    key={chk.id}
                    className={isErr ? 'bg-rose-50/40' : 'hover:bg-blue-50/40'}
                  >
                    <td className="py-2.5 px-3">
                      <div className="font-bold text-slate-900">{chk.fieldLabel}</div>
                      <div className="font-mono text-[10px] text-slate-400">
                        {chk.xmlXPath}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 font-mono text-slate-800 break-all max-w-[200px]">
                      {chk.xmlValue || '(空)'}
                    </td>
                    <td className="py-2.5 px-3 font-mono text-emerald-900 bg-emerald-50/30 break-all max-w-[200px]">
                      {oldPdf ? (
                        chk.oldPdfValue || (
                          <span className="italic text-slate-400">[未检出]</span>
                        )
                      ) : (
                        <span className="text-slate-400">未上传旧PDF</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 font-mono text-rose-900 bg-rose-50/30 break-all max-w-[200px]">
                      {newPdf ? (
                        chk.newPdfValue || (
                          <span className="italic text-rose-400">[未检出]</span>
                        )
                      ) : (
                        <span className="text-slate-400">未上传新PDF</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3">
                      {chk.status === 'MATCH' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                          <CheckCircle2 className="w-3 h-3" />
                          三方一致
                        </span>
                      ) : chk.status === 'OLD_MATCH_XML_ONLY' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-200 text-[10px] font-bold">
                          <CheckCircle2 className="w-3 h-3" />
                          旧PDF与XML一致 (待传新PDF)
                        </span>
                      ) : chk.status === 'NEW_MATCH_XML_ONLY' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-200 text-[10px] font-bold">
                          <CheckCircle2 className="w-3 h-3" />
                          新PDF与XML一致 (待传旧PDF)
                        </span>
                      ) : chk.status === 'NEW_PLATFORM_ERR' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px] font-bold">
                          <XCircle className="w-3 h-3" />
                          {oldPdf ? '新平台错误' : '新PDF与XML不符'}
                        </span>
                      ) : chk.status === 'OLD_PLATFORM_DIFF' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-bold">
                          <AlertTriangle className="w-3 h-3" />
                          {newPdf ? '字典/格式差异' : '旧PDF与XML不符 (待传新PDF)'}
                        </span>
                      ) : chk.status === 'XML_ONLY' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-bold">
                          仅加载XML
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px] font-bold">
                          <AlertTriangle className="w-3 h-3" />
                          双向均不符
                        </span>
                      )}
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        {chk.note}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-center">
                      {matchedDiff ? (
                        <button
                          type="button"
                          onClick={() => onNavigateToFix(matchedDiff.id)}
                          className="inline-flex items-center gap-1 px-2 py-1 bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 rounded text-[11px] font-medium"
                        >
                          <Wrench className="w-3 h-3" />
                          <span>修复</span>
                        </button>
                      ) : (
                        <span className="text-[11px] text-slate-400">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
