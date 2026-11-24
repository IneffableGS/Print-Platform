import React, { useState } from 'react';
import {
  DomesticVisionProviderInfo,
  PageComparableElements,
  PageComparisonSummary,
  PageVisualElement,
  ParsedXmlDataset,
  UploadedPdfDoc,
} from '../types/contract';
import {
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Loader2,
  ScanText,
  Table2,
  Stamp,
  QrCode,
  Barcode,
  CheckSquare,
  Square,
  FileText,
  Layers,
  Cpu,
  ShieldAlert,
} from 'lucide-react';

export interface AiPageAuditState {
  loading: boolean;
  error?: string;
  result?: {
    pageNumber: number;
    verdict: 'CONSISTENT' | 'MINOR_DIFF' | 'CRITICAL_DIFF';
    summary: string;
    keyFindings: string[];
    templateFixSuggestion: string;
    providerUsed?: string;
    modelUsed?: string;
  };
}

interface PageElementsInspectorProps {
  currentPage: number;
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  oldElements?: PageComparableElements;
  newElements?: PageComparableElements;
  comparison: PageComparisonSummary;
  parsedXml: ParsedXmlDataset;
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
  aiAudit?: AiPageAuditState;
  onRecognizeSinglePage: (pageNumber: number) => void;
  onVerifySinglePage: (pageNumber: number) => void;
  onOneClickVerify: () => void;
}

function RecognitionBadge({
  mode,
  needsOcr,
}: {
  mode: PageComparableElements['recognitionMode'];
  needsOcr: boolean;
}) {
  if (mode === 'VISION_OCR') {
    return (
      <span className="wb-badge-brand inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-bold">
        <Sparkles className="w-3 h-3" />
        图片页 · AI视觉已识别
      </span>
    );
  }
  if (mode === 'LOCAL_OCR') {
    return (
      <span className="wb-badge-brand inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-bold">
        <ScanText className="w-3 h-3" />
        图片页 · 已OCR识别
      </span>
    );
  }
  if (mode === 'HYBRID') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-warning-soft text-warning border border-warning-line text-[10px] font-bold">
        <Stamp className="w-3 h-3" />
        印章页 · 已核验
      </span>
    );
  }
  if (mode === 'SEAL_PAGE' || mode === 'HYBRID_PENDING') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-warning-soft text-warning border border-warning-line text-[10px] font-bold">
        <Stamp className="w-3 h-3" />
        印章页
      </span>
    );
  }
  if (needsOcr || mode === 'PENDING_OCR') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-warning-soft text-warning border border-warning-line text-[10px] font-bold">
        <ScanText className="w-3 h-3" />
        图片页 · 自动OCR中
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-success-soft text-success border border-success-line text-[10px] font-bold">
      <CheckCircle2 className="w-3 h-3" />
      矢量全文已解析
    </span>
  );
}

function VisualTypeBadge({ item }: { item: PageVisualElement }) {
  const iconMap = {
    SEAL: <Stamp className="w-3.5 h-3.5 text-danger" />,
    QR_CODE: <QrCode className="w-3.5 h-3.5 text-ink-700" />,
    BARCODE: <Barcode className="w-3.5 h-3.5 text-ink-700" />,
    SIGNATURE: <FileText className="w-3.5 h-3.5 text-brand-600" />,
    CHECKBOX: item.checked ? (
      <CheckSquare className="w-3.5 h-3.5 text-success" />
    ) : (
      <Square className="w-3.5 h-3.5 text-ink-400" />
    ),
    WATERMARK: <ShieldAlert className="w-3.5 h-3.5 text-warning" />,
    LOGO: <Layers className="w-3.5 h-3.5 text-brand-600" />,
  };

  return (
    <div className="flex items-start gap-2 p-2 rounded-lg border border-border-subtle bg-surface-0 text-xs">
      <div className="mt-0.5 shrink-0">{iconMap[item.type]}</div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-1.5">
          <span className="font-bold text-ink-900 truncate">{item.label}</span>
          <span
            className={`px-1.5 py-0.2 rounded text-[11px] wb-num shrink-0 ${
              item.source === 'ocr'
                ? 'bg-brand-100 text-brand-800'
                : 'bg-surface-2 text-ink-600'
            }`}
          >
            {item.source === 'ocr' ? 'AI OCR' : '矢量层'}
          </span>
        </div>
        <div className="text-[11px] text-ink-500 mt-0.5 break-all">
          {item.detail}
        </div>
      </div>
    </div>
  );
}

export const PageElementsInspector: React.FC<PageElementsInspectorProps> = ({
  currentPage,
  oldPdf,
  newPdf,
  oldElements,
  newElements,
  comparison,
  visionConfigured,
  modelPlatformConfigured,
  modelPlatformModel,
  visionProviders: _visionProviders,
  ocrInProgress,
  ocrError,
  aiAudit,
  onRecognizeSinglePage,
  onVerifySinglePage,
  onOneClickVerify,
}) => {
  const [activeGroup, setActiveGroup] = useState<
    'overview' | 'kv' | 'tables' | 'visuals' | 'fulltext'
  >('overview');

  // Compute global recognition coverage stats
  const allDocPages = [
    ...(oldPdf?.pages || []),
    ...(newPdf?.pages || []),
  ];
  const pendingPagesCount = allDocPages.filter(
    (p) => p.elements?.needsVisionOcr
  ).length;
  const hybridPendingCount = allDocPages.filter(
    (p) =>
      p.elements?.recognitionMode === 'SEAL_PAGE' ||
      p.elements?.recognitionMode === 'HYBRID_PENDING'
  ).length;
  const totalUploadedPages = allDocPages.length;
  const recognizedPagesCount = totalUploadedPages - pendingPagesCount;

  const activeSingle = oldElements || newElements;
  const dualMode = Boolean(oldElements && newElements);

  // Build aligned KV rows
  const kvLabels = Array.from(
    new Set([
      ...(oldElements?.keyValues.map((k) => k.label) || []),
      ...(newElements?.keyValues.map((k) => k.label) || []),
    ])
  );

  const findKvVal = (
    el: PageComparableElements | undefined,
    label: string
  ): { value: string; source: 'vector' | 'ocr'; critical: boolean } | null => {
    if (!el) return null;
    const hit = el.keyValues.find((k) => k.label === label);
    if (!hit) return null;
    return {
      value: hit.value,
      source: hit.source,
      critical: hit.importance === 'critical',
    };
  };

  const kvCount = kvLabels.length;
  const tableCount = Math.max(
    oldElements?.tables.length ?? 0,
    newElements?.tables.length ?? 0
  );
  const visualCount = Math.max(
    oldElements?.visualElements.length ?? 0,
    newElements?.visualElements.length ?? 0
  );
  const identifiedElementsCount = kvCount + tableCount + visualCount;

  const readabilityPct =
    totalUploadedPages > 0
      ? Math.round((recognizedPagesCount / totalUploadedPages) * 100)
      : 0;
  const ringRadius = 17;
  const ringCircumference = 2 * Math.PI * ringRadius;
  const ringOffset = ringCircumference * (1 - readabilityPct / 100);

  return (
    <div className="space-y-4">
      {/* Per-Page Diff & Elements Overview Control Bar */}
      <div className="wb-glass-well p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5 min-w-0">
          {totalUploadedPages > 0 && (
            <div
              className="relative size-11 shrink-0 grid place-items-center"
              title={`全合同文字可读率 ${readabilityPct}%`}
            >
              <svg viewBox="0 0 44 44" className="size-11 -rotate-90" aria-hidden="true">
                <circle
                  cx="22"
                  cy="22"
                  r={ringRadius}
                  fill="none"
                  stroke="var(--color-surface-3)"
                  strokeWidth="4"
                />
                <circle
                  cx="22"
                  cy="22"
                  r={ringRadius}
                  fill="none"
                  stroke="var(--color-brand-600)"
                  strokeWidth="4"
                  strokeLinecap="round"
                  strokeDasharray={ringCircumference}
                  strokeDashoffset={ringOffset}
                  className="wb-ring-draw"
                  style={{ '--ring-circumference': ringCircumference } as React.CSSProperties}
                />
              </svg>
              <span className="wb-num absolute text-[11px] font-semibold text-ink-900">
                {readabilityPct}%
              </span>
            </div>
          )}
          <div className="space-y-1.5 min-w-0">
            <div className="flex items-center gap-2.5 flex-wrap">
              <Cpu className="w-4 h-4 text-brand-600 shrink-0" />
              <h3 className="wb-subtitle">本页差异与概览</h3>
              <span className="wb-badge wb-num">
                第 {currentPage} 页 · {comparison.sectionName}
                {activeSingle?.pageCode ? ` [${activeSingle.pageCode}]` : ''}
              </span>
            </div>
            <div className="flex items-center gap-3 flex-wrap wb-meta">
              <span className="inline-flex items-center gap-1.5">
                <span className="text-ink-600">差异数</span>
                <span
                  className={
                    comparison.diffCount > 0
                      ? 'wb-badge wb-badge-danger wb-num'
                      : 'wb-badge wb-badge-success wb-num'
                  }
                >
                  {comparison.diffCount} 项
                </span>
              </span>
              <span className="text-border-strong">|</span>
              <span className="inline-flex items-center gap-1.5 text-ink-700">
                <span className="text-ink-600">已识别元素</span>
                <strong className="wb-num font-semibold text-ink-900">
                  {identifiedElementsCount} 项
                </strong>
                <span className="text-ink-500 wb-num">
                  （键值 {kvCount} · 表格 {tableCount} · 视觉/印章 {visualCount}）
                </span>
              </span>
              {hybridPendingCount > 0 && (
                <>
                  <span className="text-border-strong">|</span>
                  <span className="wb-badge wb-badge-warning wb-num">
                    印章页 {hybridPendingCount} 页
                  </span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={ocrInProgress.active || aiAudit?.loading || totalUploadedPages === 0}
            onClick={() => onVerifySinglePage(currentPage)}
            className="wb-btn-secondary"
            title={
              totalUploadedPages === 0
                ? '请先上传合同 PDF'
                : modelPlatformConfigured
                  ? `对第 ${currentPage} 页执行识别与语义核对（${modelPlatformModel}）`
                  : `对第 ${currentPage} 页执行识别与规则核对`
            }
          >
            {aiAudit?.loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <ScanText className="w-3.5 h-3.5" />
            )}
            <span>本页核对</span>
          </button>

          <button
            type="button"
            disabled={ocrInProgress.active || totalUploadedPages === 0}
            onClick={onOneClickVerify}
            className="wb-btn-primary"
            title={
              totalUploadedPages === 0
                ? '请先上传合同 PDF'
                : modelPlatformConfigured
                  ? '对全部合同页依次执行识别与语义核对'
                  : '对全部合同页依次执行识别与核对'
            }
          >
            {ocrInProgress.active ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>
                  {ocrInProgress.label}
                  {ocrInProgress.total > 0
                    ? ` (${ocrInProgress.current}/${ocrInProgress.total})`
                    : ''}
                </span>
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5" />
                <span>全部页核对</span>
              </>
            )}
          </button>
        </div>
      </div>

      {ocrError && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-lg bg-danger-soft border border-danger-line text-[13px] text-danger flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 text-danger shrink-0" />
          <span>{ocrError}</span>
        </div>
      )}

      {/* AI Semantic Audit Output Banner if executed */}
      {aiAudit?.result && aiAudit.result.pageNumber === currentPage && (
        <div className="wb-glass-panel border-brand-200 p-4 space-y-2.5 text-[13px]">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 wb-card-title text-ink-900">
              <Sparkles className="w-4 h-4 text-brand-600" />
              <span>AI 第 <span className="wb-num">{currentPage}</span> 页语义对比审查报告</span>
              {aiAudit.result.modelUsed && (
                <span className="wb-badge wb-badge-brand wb-data">
                  {aiAudit.result.providerUsed} / {aiAudit.result.modelUsed}
                </span>
              )}
            </div>
            <span
              className={`wb-badge wb-num font-semibold ${
                aiAudit.result.verdict === 'CONSISTENT'
                  ? 'wb-badge-success'
                  : aiAudit.result.verdict === 'MINOR_DIFF'
                  ? 'wb-badge-warning'
                  : 'wb-badge-danger'
              }`}
            >
              {aiAudit.result.verdict}
            </span>
          </div>
          <p className="wb-body text-[14px] text-ink-800">{aiAudit.result.summary}</p>
          {aiAudit.result.keyFindings?.length > 0 && (
            <ul className="list-disc pl-5 text-ink-700 space-y-1">
              {aiAudit.result.keyFindings.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          )}
          <div className="text-[13px] text-brand-900 bg-surface-0/75 rounded-lg p-3 border border-brand-100">
            <strong>模板建议：</strong>
            {aiAudit.result.templateFixSuggestion}
          </div>
        </div>
      )}

      {/* Sub-navigation for element categories on the current page */}
      <div className="wb-glass-card overflow-hidden">
        <div className="px-4 py-2.5 bg-surface-0/70 border-b border-border-subtle flex flex-wrap items-center justify-between gap-2.5">
          <div className="wb-seg">
            <button
              type="button"
              onClick={() => setActiveGroup('overview')}
              className={`wb-chip wb-num ${activeGroup === 'overview' ? 'wb-chip-active' : ''}`}
            >
              本页差异与概览 ({comparison.diffCount})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('kv')}
              className={`wb-chip wb-num ${activeGroup === 'kv' ? 'wb-chip-active' : ''}`}
            >
              键值对要素 ({kvLabels.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('tables')}
              className={`wb-chip wb-num ${activeGroup === 'tables' ? 'wb-chip-active' : ''}`}
            >
              表格数据 ({Math.max(oldElements?.tables.length ?? 0, newElements?.tables.length ?? 0)})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('visuals')}
              className={`wb-chip wb-num ${activeGroup === 'visuals' ? 'wb-chip-active' : ''}`}
            >
              印章/二维码/勾选框 (
              {Math.max(
                oldElements?.visualElements.length ?? 0,
                newElements?.visualElements.length ?? 0
              )}
              )
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('fulltext')}
              className={`wb-chip ${activeGroup === 'fulltext' ? 'wb-chip-active' : ''}`}
            >
              完整识别文本与段落
            </button>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {oldElements && (
              <div className="flex items-center gap-1 text-[12px]">
                <span className="text-ink-500">旧:</span>
                <RecognitionBadge
                  mode={oldElements.recognitionMode}
                  needsOcr={oldElements.needsVisionOcr}
                />
              </div>
            )}
            {newElements && (
              <div className="flex items-center gap-1 text-[12px]">
                <span className="text-ink-500">新:</span>
                <RecognitionBadge
                  mode={newElements.recognitionMode}
                  needsOcr={newElements.needsVisionOcr}
                />
              </div>
            )}
          </div>
        </div>

        {/* Group 1: Overview & Diffs */}
        {activeGroup === 'overview' && (
          <div className="p-4 sm:p-5 space-y-4">
            {/* Summary metric cards */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
              <div className="wb-glass-kpi">
                <div className="wb-meta">本页结构化字段</div>
                <div className="wb-kpi-value mt-1">
                  {kvLabels.length} <span className="text-[14px] font-medium text-ink-600">项</span>
                </div>
              </div>
              <div className="wb-glass-kpi">
                <div className="wb-meta">表格提取</div>
                <div className="wb-kpi-value mt-1">
                  {Math.max(
                    oldElements?.tables.length ?? 0,
                    newElements?.tables.length ?? 0
                  )}{' '}
                  <span className="text-[14px] font-medium text-ink-600">张</span>
                </div>
              </div>
              <div className="wb-glass-kpi">
                <div className="wb-meta">视觉/表单控件</div>
                <div className="wb-kpi-value mt-1">
                  {Math.max(
                    oldElements?.visualElements.length ?? 0,
                    newElements?.visualElements.length ?? 0
                  )}{' '}
                  <span className="text-[14px] font-medium text-ink-600">个</span>
                </div>
              </div>
              <div
                className={`wb-glass-kpi ${
                  comparison.diffCount > 0 ? 'wb-glass-kpi-danger' : 'wb-glass-kpi-success'
                }`}
              >
                <div className="wb-meta">本页要素差异</div>
                <div
                  className={`wb-kpi-value mt-1 ${
                    comparison.diffCount > 0 ? 'text-danger' : 'text-success'
                  }`}
                >
                  {comparison.diffCount} <span className="text-[14px] font-medium">项</span>
                </div>
              </div>
            </div>

            {/* Image page prompt if pending OCR */}
            {activeSingle?.needsVisionOcr && (
              <div className="p-3 rounded-lg bg-warning-soft border border-warning-line flex flex-wrap items-center justify-between gap-2 text-xs text-warning">
                <div className="flex items-center gap-2 flex-1 min-w-[240px]">
                  <ScanText className="w-4 h-4 text-warning shrink-0" />
                  <span>
                    检测到第 {currentPage} 页（{comparison.sectionName}）正文为纯图片/扫描排版（矢量字符仅 {activeSingle.vectorCharCount} 字）。
                    {visionConfigured
                      ? '点击右侧按钮立即调用国产多模态视觉大模型提取文字与要素。'
                      : '点击右侧按钮立即启动内置本地 OCR（中文+英文）提取画面文字并纳入比对。'}
                  </span>
                </div>
                <button
                  type="button"
                  disabled={ocrInProgress.active}
                  onClick={() => onRecognizeSinglePage(currentPage)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-warning hover:bg-warning disabled:opacity-60 text-white font-bold text-xs shrink-0"
                >
                  {ocrInProgress.active ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>{ocrInProgress.label || `正在识别第 ${currentPage} 页...`}</span>
                    </>
                  ) : (
                    <span>
                      立即识别第 {currentPage} 页{visionConfigured ? '' : ' (内置OCR)'}
                    </span>
                  )}
                </button>
              </div>
            )}

            {/* Seal page prompt if vector text exists + critical seal/QR/signature images */}
            {(activeSingle?.recognitionMode === 'SEAL_PAGE' ||
              activeSingle?.recognitionMode === 'HYBRID_PENDING') && (
              <div className="p-3 rounded-xl bg-warning-soft border border-warning-line flex flex-wrap items-center justify-between gap-2 text-xs text-ink-900">
                <div className="flex items-center gap-2 flex-1 min-w-[240px]">
                  <Stamp className="w-4 h-4 text-warning shrink-0" />
                  <span>
                    第 {currentPage} 页（{comparison.sectionName}）为印章页：矢量文字（{activeSingle.vectorCharCount} 字）已提取完成，同时检测到 {activeSingle.imageOpCount} 个电子印章 / 二维码 / 签名图像。可点击右侧按钮追加图像核验。
                  </span>
                </div>
                <button
                  type="button"
                  disabled={ocrInProgress.active}
                  onClick={() => onRecognizeSinglePage(currentPage)}
                  className="wb-btn-primary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold shrink-0 disabled:opacity-60"
                >
                  {ocrInProgress.active ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>{ocrInProgress.label || '正在核验...'}</span>
                    </>
                  ) : (
                    <span>核验印章/图像 (第 {currentPage} 页)</span>
                  )}
                </button>
              </div>
            )}

            {/* OCR engine provenance banner if this page has been OCR'd */}
            {(activeSingle?.ocrNote || activeSingle?.providerUsed || activeSingle?.modelUsed) && (
              <div className="wb-glass-well p-3 border-brand-100 text-[13px] text-brand-900 flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-brand-600 shrink-0 mt-0.5" />
                <div className="space-y-1 min-w-0">
                  {(activeSingle.providerUsed || activeSingle.modelUsed) && (
                    <div className="wb-data font-semibold text-brand-900">
                      实际识别引擎：
                      {[activeSingle.providerUsed, activeSingle.modelUsed]
                        .filter(Boolean)
                        .join(' / ')}
                    </div>
                  )}
                  {activeSingle.ocrNote && <div>{activeSingle.ocrNote}</div>}
                </div>
              </div>
            )}

            {/* Diffs list */}
            {comparison.diffs.length > 0 ? (
              <div className="wb-glass-card border-danger-line overflow-hidden">
                <div className="px-3.5 py-2.5 bg-danger-soft/90 border-b border-danger-line text-[13px] font-semibold text-danger flex items-center gap-1.5">
                  <XCircle className="w-4 h-4 text-danger" />
                  第 <span className="wb-num">{currentPage}</span> 页检出 <span className="wb-num">{comparison.diffCount === comparison.diffs.length ? comparison.diffs.length : comparison.diffs.length}</span> 项元素级差异
                </div>
                <div className="divide-y divide-danger-soft text-[13px]">
                  {comparison.diffs.map((d) => (
                    <div key={d.id} className="p-3.5 space-y-1.5 bg-surface-0/75">
                      <div className="flex items-center justify-between gap-2">
                        <span className="wb-card-title text-ink-900">
                          {d.elementLabel}
                        </span>
                        <span className="wb-badge wb-num">
                          {d.category}
                        </span>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 wb-data">
                        <div className="p-2.5 rounded-lg bg-surface-2/80 border border-border-subtle text-ink-900 break-all">
                          旧版: {d.oldValue}
                        </div>
                        <div className="p-2.5 rounded-lg bg-danger-soft border border-danger-line text-danger break-all">
                          新版: {d.newValue}
                        </div>
                      </div>
                      <div className="wb-meta">{d.note}</div>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="p-4 rounded-lg bg-success-soft border border-success-line text-xs text-success flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
                <span>
                  {dualMode
                    ? `第 ${currentPage} 页全部 ${comparison.comparableCount} 个可比要素（键值/表格/视觉/角标）双版完全一致。`
                    : `第 ${currentPage} 页已完成要素提取（共 ${comparison.comparableCount} 个可比要素），可切换上方标签页逐项查看或上传另一侧 PDF 对比。`}
                </span>
              </div>
            )}
          </div>
        )}

        {/* Group 2: Key-Value Pairs */}
        {activeGroup === 'kv' && (
          <div className="overflow-x-auto">
            {kvLabels.length > 0 ? (
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="bg-surface-2 text-ink-900 text-[11px] border-b border-border-strong">
                    <th className="py-2 px-3 font-bold">要素名称 / 标签</th>
                    <th className="py-2 px-3 font-bold text-ink-900 bg-surface-2">
                      旧平台识别值
                    </th>
                    <th className="py-2 px-3 font-bold text-ink-900 bg-surface-2">
                      新平台识别值
                    </th>
                    <th className="py-2 px-3 w-24">状态</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {kvLabels.map((label, idx) => {
                    const o = findKvVal(oldElements, label);
                    const n = findKvVal(newElements, label);
                    const normKv = (v?: string) => {
                      const s = (v || '(缺失)').replace(/\s+/g, '').replace(/[。，、；.,;]+$/, '');
                      if (/交费方式|交费频率|缴费方式/.test(label)) {
                        if (['一次交清', '趸交', '一次缴清', '一次性交清'].includes(s)) return '一次交清';
                      }
                      if (/保险期间|保障期间/.test(label)) {
                        if (['终身', '被保险人终身', '保至终身', '至终身'].includes(s)) return '终身';
                      }
                      return s;
                    };
                    const isDiff =
                      dualMode &&
                      normKv(o?.value) !== normKv(n?.value);

                    return (
                      <tr
                        key={`${label}-${idx}`}
                        className={isDiff ? 'bg-danger-soft' : 'hover:bg-surface-2'}
                      >
                        <td className="py-2 px-3 font-medium text-ink-900">
                          {label}
                          {(o?.critical || n?.critical) && (
                            <span className="ml-1.5 px-1 py-0.2 rounded bg-surface-2 border border-border-subtle text-ink-700 text-[9px] font-bold">
                              关键
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-3 wb-data text-ink-900 break-all">
                          {oldElements ? (
                            o?.value || (
                              <span className="text-ink-400 italic">(无)</span>
                            )
                          ) : (
                            <span className="text-ink-400">未上传旧PDF</span>
                          )}
                        </td>
                        <td
                          className={`py-2.5 px-3 wb-data break-all ${
                            isDiff ? 'text-danger font-semibold' : 'text-ink-900'
                          }`}
                        >
                          {newElements ? (
                            n?.value || (
                              <span className="text-ink-400 italic">(无)</span>
                            )
                          ) : (
                            <span className="text-ink-400">未上传新PDF</span>
                          )}
                        </td>
                        <td className="py-2 px-3">
                          {!dualMode ? (
                            <span className="px-1.5 py-0.5 rounded bg-surface-2 text-ink-600 border border-border-subtle text-[10px]">
                              已提取
                            </span>
                          ) : isDiff ? (
                            <span className="px-1.5 py-0.5 rounded bg-danger-soft text-danger text-[10px] font-bold">
                              不一致
                            </span>
                          ) : (
                            <span className="px-1.5 py-0.5 rounded bg-success-soft text-success text-[10px] font-bold">
                              一致
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <div className="p-6 text-center text-xs text-ink-500">
                本页暂无键值对表单字段（可能为纯条款正文或图片页，可点击上方「本页 AI 全要素深度识别」）。
              </div>
            )}
          </div>
        )}

        {/* Group 3: Tables */}
        {activeGroup === 'tables' && (
          <div className="p-4 space-y-4">
            {Math.max(
              oldElements?.tables.length ?? 0,
              newElements?.tables.length ?? 0
            ) > 0 ? (
              Array.from({
                length: Math.max(
                  oldElements?.tables.length ?? 0,
                  newElements?.tables.length ?? 0
                ),
              }).map((_, tIdx) => {
                const ot = oldElements?.tables[tIdx];
                const nt = newElements?.tables[tIdx];
                const title = ot?.title || nt?.title || `表格 #${tIdx + 1}`;
                const activeTable = ot || nt;

                return (
                  <div
                    key={tIdx}
                    className="border border-border-subtle rounded-xl overflow-hidden shadow-sm"
                  >
                    <div className="px-3.5 py-2.5 bg-surface-0/75 border-b border-border-subtle flex items-center justify-between text-[13px] font-semibold text-ink-900">
                      <span className="flex items-center gap-1.5">
                        <Table2 className="w-4 h-4 text-brand-600" />
                        {title}
                      </span>
                      <span className="wb-num text-[12px] text-ink-600">
                        共 {activeTable?.rows.length || 0} 行
                      </span>
                    </div>
                    <div className="overflow-x-auto max-h-96">
                      <table className="wb-table w-full text-left text-[13px] border-collapse">
                        <thead>
                          <tr>
                            <th className="w-12">#</th>
                            {(activeTable?.headers || []).map((h, hi) => (
                              <th key={hi}>
                                {h}
                              </th>
                            ))}
                            {dualMode && (
                              <th>新版对照行</th>
                            )}
                          </tr>
                        </thead>
                        <tbody className="wb-num">
                          {(activeTable?.rows || []).map((row, rIdx) => {
                            const newRow = nt?.rows[rIdx];
                            const oldRow = ot?.rows[rIdx];
                            const rowDiff =
                              dualMode &&
                              (oldRow || []).join('|') !==
                                (newRow || []).join('|');

                            return (
                              <tr
                                key={rIdx}
                                className={
                                  rowDiff ? 'bg-danger-soft' : 'hover:bg-surface-2'
                                }
                              >
                                <td className="py-1.5 px-2.5 text-ink-400">
                                  {rIdx + 1}
                                </td>
                                {row.map((cell, cIdx) => (
                                  <td
                                    key={cIdx}
                                    className="py-1.5 px-2.5 text-ink-800"
                                  >
                                    {cell}
                                  </td>
                                ))}
                                {dualMode && (
                                  <td
                                    className={`py-1.5 px-2.5 ${
                                      rowDiff
                                        ? 'text-danger font-bold'
                                        : 'text-ink-900'
                                    }`}
                                  >
                                    {newRow ? newRow.join(' | ') : '(缺失)'}
                                  </td>
                                )}
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>
                );
              })
            ) : (
              <div className="p-6 text-center text-xs text-ink-500">
                本页未检出结构化表格。
              </div>
            )}
          </div>
        )}

        {/* Group 4: Visual Elements & Checkboxes */}
        {activeGroup === 'visuals' && (
          <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-2">
              <div className="text-xs font-bold text-ink-900 bg-surface-2 px-2.5 py-1.5 rounded border border-border-subtle">
                旧版 PDF 视觉与表单元素 ({oldElements?.visualElements.length ?? 0})
              </div>
              {oldElements?.visualElements.length ? (
                <div className="space-y-2">
                  {oldElements.visualElements.map((v) => (
                    <VisualTypeBadge key={v.id} item={v} />
                  ))}
                </div>
              ) : (
                <div className="p-4 rounded-xl border border-dashed border-border-strong text-xs text-ink-500 text-center">
                  {oldElements
                    ? '未检出印章/勾选框/二维码（可尝试点击本页 AI 全要素识别）'
                    : '未上传旧版 PDF'}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="text-xs font-bold text-ink-900 bg-surface-2 px-2.5 py-1.5 rounded border border-border-subtle">
                新版 PDF 视觉与表单元素 ({newElements?.visualElements.length ?? 0})
              </div>
              {newElements?.visualElements.length ? (
                <div className="space-y-2">
                  {newElements.visualElements.map((v) => (
                    <VisualTypeBadge key={v.id} item={v} />
                  ))}
                </div>
              ) : (
                <div className="p-4 rounded-xl border border-dashed border-border-strong text-xs text-ink-500 text-center">
                  {newElements
                    ? '未检出印章/勾选框/二维码（可尝试点击本页 AI 全要素识别）'
                    : '未上传新版 PDF'}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Group 5: Full Recognized Text */}
        {activeGroup === 'fulltext' && (
          <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4 text-[13px]">
            <div className="space-y-1.5">
              <div className="wb-card-title text-ink-900">
                旧版第 <span className="wb-num">{currentPage}</span> 页完整识别文本
              </div>
              <pre className="p-3.5 rounded-xl bg-surface-0/75 border border-border-subtle text-ink-900 font-sans text-[13px] whitespace-pre-wrap max-h-96 overflow-auto leading-[1.65]">
                {oldElements?.fullText || '(未上传或暂无识别文本)'}
              </pre>
            </div>
            <div className="space-y-1.5">
              <div className="wb-card-title text-ink-900">
                新版第 <span className="wb-num">{currentPage}</span> 页完整识别文本
              </div>
              <pre className="p-3.5 rounded-xl bg-surface-0/75 border border-border-subtle text-ink-900 font-sans text-[13px] whitespace-pre-wrap max-h-96 overflow-auto leading-[1.65]">
                {newElements?.fullText || '(未上传或暂无识别文本)'}
              </pre>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
