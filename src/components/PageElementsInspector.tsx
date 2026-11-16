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
  onBatchRecognizePending: () => void;
  onRunAiPageAudit: (pageNumber: number) => void;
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
        AI 视觉全识别
      </span>
    );
  }
  if (mode === 'LOCAL_OCR') {
    return (
      <span className="wb-badge-brand inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-bold">
        <ScanText className="w-3 h-3" />
        本地 OCR 已识别
      </span>
    );
  }
  if (mode === 'HYBRID') {
    return (
      <span className="wb-badge-brand inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-bold">
        <Layers className="w-3 h-3" />
        矢量 + 视觉双增强
      </span>
    );
  }
  if (mode === 'HYBRID_PENDING') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-brand-50 text-brand-800 border border-brand-100 text-[10px] font-bold">
        <Stamp className="w-3 h-3" />
        图文混合 · 含印章待核验
      </span>
    );
  }
  if (needsOcr || mode === 'PENDING_OCR') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-warning-soft text-warning border border-warning-line text-[10px] font-bold">
        <ScanText className="w-3 h-3" />
        纯图片页 · 待 OCR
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
            className={`px-1.5 py-0.2 rounded text-[9px] font-mono shrink-0 ${
              item.source === 'ocr'
                ? 'bg-brand-100 text-brand-800'
                : 'bg-surface-2 text-ink-500'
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
  visionProviders,
  ocrInProgress,
  ocrError,
  aiAudit,
  onRecognizeSinglePage,
  onBatchRecognizePending,
  onRunAiPageAudit,
}) => {
  const [activeGroup, setActiveGroup] = useState<
    'overview' | 'kv' | 'tables' | 'visuals' | 'fulltext'
  >('overview');
  const armedProviders = visionProviders.filter((p) => p.configured);

  // Compute global recognition coverage stats
  const allDocPages = [
    ...(oldPdf?.pages || []),
    ...(newPdf?.pages || []),
  ];
  const pendingPagesCount = allDocPages.filter(
    (p) => p.elements?.needsVisionOcr
  ).length;
  const hybridPendingCount = allDocPages.filter(
    (p) => p.elements?.recognitionMode === 'HYBRID_PENDING'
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

  return (
    <div className="space-y-4">
      {/* Recognition Coverage & AI/Local OCR Control Bar */}
      <div className="bg-surface-0 rounded-xl p-3.5 border border-border-subtle shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <Cpu className="w-4 h-4 text-brand-600" />
            <span className="text-xs font-bold text-ink-900">
              全合同文字可读率：{recognizedPagesCount} / {totalUploadedPages} 页可直接对比
            </span>
            {pendingPagesCount === 0 ? (
              <span className="px-2 py-0.5 rounded-full bg-success text-white text-[10px] font-bold">
                100% 页面文本已识别
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded-full bg-brand-50 text-brand-800 border border-brand-100 text-[10px] font-bold">
                {pendingPagesCount} 页纯图片待 OCR
                {hybridPendingCount > 0
                  ? ` · ${hybridPendingCount} 页含印章待核验`
                  : ''}
              </span>
            )}
          </div>
          <p className="text-[11px] text-ink-500">
            第 {currentPage} 页归属章节：
            <strong className="text-ink-900 ml-1">
              {comparison.sectionName}
            </strong>
            {activeSingle?.pageCode && (
              <span className="ml-2 font-mono text-brand-600">
                [{activeSingle.pageCode}]
              </span>
            )}
            <span className="mx-2">•</span>
            本页可比要素数：
            <strong className="text-success ml-1">
              {comparison.comparableCount}
            </strong>
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={ocrInProgress.active || pendingPagesCount === 0}
            onClick={onBatchRecognizePending}
            className="wb-btn-secondary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold disabled:opacity-60"
            title={
              pendingPagesCount === 0
                ? '当前没有标记为待识别的纯图片页；可先点「本页 AI 识别」强制识别本页'
                : modelPlatformConfigured
                  ? `将 ${pendingPagesCount} 页待识别图片交给 AI 基座`
                  : '未配置大模型时，将使用本地 OCR 识别这些图片页'
            }
          >
            {ocrInProgress.active ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-600" />
                <span>
                  {ocrInProgress.label}
                  {ocrInProgress.total > 0
                    ? ` (${ocrInProgress.current}/${ocrInProgress.total})`
                    : ''}
                </span>
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5 text-brand-600" />
                <span>
                  一键 AI 识别全部图片页
                  {pendingPagesCount > 0 ? ` (${pendingPagesCount}页)` : ''}
                </span>
              </>
            )}
          </button>

          <button
            type="button"
            disabled={ocrInProgress.active}
            onClick={() => onRecognizeSinglePage(currentPage)}
            className="wb-btn-primary inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium disabled:opacity-50"
            title={
              modelPlatformConfigured
                ? `本地渲成页图后交给 AI 基座（${modelPlatformModel}）识别，不上传 PDF 文件`
                : visionConfigured
                  ? '调用已配置的视觉大模型识别本页'
                  : '大模型未配置：本页将使用内置本地 OCR；配置 AI 基座后自动改走基座'
            }
          >
            {ocrInProgress.active ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <ScanText className="w-3.5 h-3.5" />
            )}
            <span>本页 AI 识别</span>
          </button>

          <button
            type="button"
            disabled={aiAudit?.loading || !dualMode}
            onClick={() => onRunAiPageAudit(currentPage)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-xs font-bold transition-colors shadow-xs"
            title={
              !dualMode
                ? '需同时具备本页旧版与新版要素后才能语义核对'
                : modelPlatformConfigured
                  ? `把本页新旧识别结果交给 AI 基座（${modelPlatformModel}）核对`
                  : '大模型未配置：本页将走本地规则预审；配置 AI 基座后自动改走基座语义核对'
            }
          >
            {aiAudit?.loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            <span>本页 AI 语义核对</span>
          </button>
        </div>
      </div>

      {/* Domestic Multimodal Failover Chain + Built-in Local OCR Status Strip */}
      <div className="bg-surface-0 rounded-xl border border-border-subtle px-3.5 py-2.5 text-xs space-y-2 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-bold text-ink-900 flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5 text-brand-600" />
            <span>
              图片页视觉识别引擎：国产多模态大模型多级降级链路 + 内置本地 OCR 引擎
            </span>
          </div>
          <span
            className={`px-2 py-0.5 rounded font-mono text-[10px] font-bold ${
              modelPlatformConfigured || visionConfigured
                ? 'bg-success-soft text-success border border-success-line'
                : 'bg-brand-50 text-brand-800 border border-brand-100'
            }`}
          >
            {modelPlatformConfigured
              ? `识别/对比：AI 基座（${modelPlatformModel}）`
              : visionConfigured
                ? `已就绪 ${armedProviders.length} 级国产视觉大模型（优先AI识别）`
                : '内置本地 OCR 引擎已就绪（免密钥可直接识别图片文字）'}
          </span>
        </div>

        {visionProviders.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {visionProviders.map((p, idx) => (
              <React.Fragment key={p.id}>
                <div
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-mono ${
                    p.configured
                      ? 'bg-brand-50 border-brand-200 text-brand-900 font-bold'
                      : 'bg-surface-2 border-border-subtle text-ink-500'
                  }`}
                  title={`${p.role} | 环境变量: ${p.envKey}`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      p.configured ? 'bg-success' : 'bg-surface-3'
                    }`}
                  />
                  <span>
                    T{p.tier}: {p.model}
                  </span>
                </div>
                <span className="text-ink-400 text-[10px]">→</span>
                {idx === visionProviders.length - 1 && (
                  <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded border bg-brand-50 border-brand-200 text-brand-900 font-bold text-[10px] font-mono">
                    <span className="w-1.5 h-1.5 rounded-full bg-brand-600" />
                    <span>兜底: 本地 Tesseract 中文OCR</span>
                  </div>
                )}
              </React.Fragment>
            ))}
          </div>
        )}

        {modelPlatformConfigured && (
          <div className="text-[11px] text-ink-700 bg-success-soft border border-success-line rounded-lg px-2.5 py-1.5">
            AI 基座平台（{modelPlatformModel}）已接入。识别：本地把 PDF
            渲成页图后上传页图（不传 PDF 文件）；对比：把本页结构化要素以文本交给基座。
            基座失败时直接报错，不会回退其他外部大模型。
          </div>
        )}

        {!visionConfigured && !modelPlatformConfigured && (
          <div className="text-[11px] text-ink-700 bg-brand-50 border border-brand-100 rounded-lg px-2.5 py-1.5">
            上方「本页 AI 识别 / 一键 AI 识别 / 本页 AI 语义核对」按钮已可用。
            当前尚未配置大模型：识别会走<strong>内置本地 OCR</strong>，语义核对会走<strong>本地规则预审</strong>。
            接入 AI 基座后无需改界面，同一组按钮自动改走基座（
            <code className="mx-0.5 font-mono bg-surface-0 px-1 rounded border border-border-subtle">MODEL_BASE_URL</code>
            <code className="mx-0.5 font-mono bg-surface-0 px-1 rounded border border-border-subtle">MODEL_TOKEN_URL</code>
            <code className="mx-0.5 font-mono bg-surface-0 px-1 rounded border border-border-subtle">MODEL_DOMAIN</code>
            <code className="mx-0.5 font-mono bg-surface-0 px-1 rounded border border-border-subtle">MODEL_CLIENT_KEY</code>
            <code className="mx-0.5 font-mono bg-surface-0 px-1 rounded border border-border-subtle">MODEL_CLIENT_SEC</code>
            ，默认 GLM-5.3-Flash）。
          </div>
        )}
      </div>

      {ocrError && (
        <div
          role="alert"
          className="px-3.5 py-2 rounded-md bg-danger-soft border border-danger-line text-xs text-danger flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 text-danger shrink-0" />
          <span>{ocrError}</span>
        </div>
      )}

      {/* AI Semantic Audit Output Banner if executed */}
      {aiAudit?.result && aiAudit.result.pageNumber === currentPage && (
        <div className="bg-brand-50 border border-brand-100 rounded-xl p-3.5 space-y-2 text-xs">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 font-bold text-ink-900">
              <Sparkles className="w-4 h-4 text-brand-600" />
              <span>AI 第 {currentPage} 页语义对比审查报告</span>
              {aiAudit.result.modelUsed && (
                <span className="px-1.5 py-0.5 rounded bg-surface-0 border border-border-subtle font-mono text-[10px] text-brand-700">
                  {aiAudit.result.providerUsed} / {aiAudit.result.modelUsed}
                </span>
              )}
            </div>
            <span
              className={`px-2 py-0.5 rounded font-mono text-[10px] font-bold ${
                aiAudit.result.verdict === 'CONSISTENT'
                  ? 'bg-success-soft text-success'
                  : aiAudit.result.verdict === 'MINOR_DIFF'
                  ? 'bg-warning-soft text-warning'
                  : 'bg-danger-soft text-danger'
              }`}
            >
              {aiAudit.result.verdict}
            </span>
          </div>
          <p className="text-ink-800">{aiAudit.result.summary}</p>
          {aiAudit.result.keyFindings?.length > 0 && (
            <ul className="list-disc pl-5 text-ink-700 space-y-0.5">
              {aiAudit.result.keyFindings.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          )}
          <div className="text-[11px] text-brand-900 bg-surface-0 rounded-lg p-2 border border-brand-100">
            <strong>模板建议：</strong>
            {aiAudit.result.templateFixSuggestion}
          </div>
        </div>
      )}

      {/* Sub-navigation for element categories on the current page */}
      <div className="bg-surface-0 border border-border-subtle rounded-xl shadow-sm overflow-hidden">
        <div className="px-4 py-2.5 bg-brand-50 border-b border-border-subtle flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 flex-wrap text-xs">
            <button
              type="button"
              onClick={() => setActiveGroup('overview')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'overview'
                  ? 'wb-chip-active font-bold'
                  : 'text-ink-700 hover:bg-brand-50'
              }`}
            >
              本页差异与概览 ({comparison.diffCount})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('kv')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'kv'
                  ? 'wb-chip-active font-bold'
                  : 'text-ink-700 hover:bg-brand-50'
              }`}
            >
              键值对要素 ({kvLabels.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('tables')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'tables'
                  ? 'wb-chip-active font-bold'
                  : 'text-ink-700 hover:bg-brand-50'
              }`}
            >
              表格数据 ({Math.max(oldElements?.tables.length ?? 0, newElements?.tables.length ?? 0)})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('visuals')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'visuals'
                  ? 'wb-chip-active font-bold'
                  : 'text-ink-700 hover:bg-brand-50'
              }`}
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
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'fulltext'
                  ? 'wb-chip-active font-bold'
                  : 'text-ink-700 hover:bg-brand-50'
              }`}
            >
              完整识别文本与段落
            </button>
          </div>

          <div className="flex items-center gap-2">
            {oldElements && (
              <div className="flex items-center gap-1 text-[10px]">
                <span className="text-ink-500">旧:</span>
                <RecognitionBadge
                  mode={oldElements.recognitionMode}
                  needsOcr={oldElements.needsVisionOcr}
                />
              </div>
            )}
            {newElements && (
              <div className="flex items-center gap-1 text-[10px]">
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
          <div className="p-4 space-y-4">
            {/* Summary metric cards */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-surface-2 border border-border-subtle">
                <div className="text-[11px] text-ink-500">本页结构化字段</div>
                <div className="text-lg font-bold text-ink-900 font-mono mt-0.5">
                  {kvLabels.length} 项
                </div>
              </div>
              <div className="p-3 rounded-xl bg-surface-2 border border-border-subtle">
                <div className="text-[11px] text-ink-500">表格提取</div>
                <div className="text-lg font-bold text-ink-900 font-mono mt-0.5">
                  {Math.max(
                    oldElements?.tables.length ?? 0,
                    newElements?.tables.length ?? 0
                  )}{' '}
                  张
                </div>
              </div>
              <div className="p-3 rounded-xl bg-surface-2 border border-border-subtle">
                <div className="text-[11px] text-ink-500">视觉/表单控件</div>
                <div className="text-lg font-bold text-ink-900 font-mono mt-0.5">
                  {Math.max(
                    oldElements?.visualElements.length ?? 0,
                    newElements?.visualElements.length ?? 0
                  )}{' '}
                  个
                </div>
              </div>
              <div
                className={`p-3 rounded-lg border ${
                  comparison.diffCount > 0
                    ? 'bg-danger-soft border-danger-line'
                    : 'bg-success-soft border-success-line'
                }`}
              >
                <div className="text-[11px] text-ink-500">本页要素差异</div>
                <div
                  className={`text-lg font-bold font-mono mt-0.5 ${
                    comparison.diffCount > 0
                      ? 'text-danger'
                      : 'text-success'
                  }`}
                >
                  {comparison.diffCount} 项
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

            {/* Hybrid page prompt if vector text exists + critical seal/QR/signature images */}
            {activeSingle?.recognitionMode === 'HYBRID_PENDING' && (
              <div className="p-3 rounded-xl bg-brand-50 border border-brand-200 flex flex-wrap items-center justify-between gap-2 text-xs text-brand-900">
                <div className="flex items-center gap-2 flex-1 min-w-[240px]">
                  <Stamp className="w-4 h-4 text-brand-700 shrink-0" />
                  <span>
                    第 {currentPage} 页（{comparison.sectionName}）的矢量文字（{activeSingle.vectorCharCount} 字）已提取完成，同时检测到 {activeSingle.imageOpCount} 个电子印章 / 二维码 / 签名图像。可点击右侧按钮追加图像核验。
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
              <div className="p-2.5 rounded-xl bg-brand-50 border border-brand-100 text-xs text-brand-900 flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-brand-600 shrink-0 mt-0.5" />
                <div className="space-y-1 min-w-0">
                  {(activeSingle.providerUsed || activeSingle.modelUsed) && (
                    <div className="font-mono text-[11px] font-bold text-brand-900">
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
              <div className="border border-danger-line rounded-lg overflow-hidden">
                <div className="px-3 py-2 bg-danger-soft border-b border-danger-line text-xs font-bold text-danger flex items-center gap-1.5">
                  <XCircle className="w-4 h-4 text-danger" />
                  第 {currentPage} 页检出 {comparison.diffs.length} 项元素级差异
                </div>
                <div className="divide-y divide-danger-soft text-xs">
                  {comparison.diffs.map((d) => (
                    <div key={d.id} className="p-3 space-y-1 bg-white">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-ink-900">
                          {d.elementLabel}
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-surface-2 text-ink-700 border border-border-subtle font-mono text-[10px]">
                          {d.category}
                        </span>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[11px]">
                        <div className="p-2 rounded bg-success-soft border border-success-line text-success break-all">
                          旧版: {d.oldValue}
                        </div>
                        <div className="p-2 rounded bg-danger-soft border border-danger-line text-danger break-all">
                          新版: {d.newValue}
                        </div>
                      </div>
                      <div className="text-[11px] text-ink-500">{d.note}</div>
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
                  <tr className="bg-brand-50 text-ink-900 text-[11px] border-b border-border-strong">
                    <th className="py-2 px-3 font-bold">要素名称 / 标签</th>
                    <th className="py-2 px-3 font-bold text-success bg-success-soft">
                      旧平台识别值
                    </th>
                    <th className="py-2 px-3 font-bold text-danger bg-danger-soft">
                      新平台识别值
                    </th>
                    <th className="py-2 px-3 w-24">状态</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {kvLabels.map((label, idx) => {
                    const o = findKvVal(oldElements, label);
                    const n = findKvVal(newElements, label);
                    const isDiff =
                      dualMode &&
                      (o?.value || '(缺失)') !== (n?.value || '(缺失)');

                    return (
                      <tr
                        key={`${label}-${idx}`}
                        className={isDiff ? 'bg-danger-soft' : 'hover:bg-surface-2'}
                      >
                        <td className="py-2 px-3 font-medium text-ink-900">
                          {label}
                          {(o?.critical || n?.critical) && (
                            <span className="ml-1.5 px-1 py-0.2 rounded bg-danger-soft text-danger text-[9px] font-bold">
                              关键
                            </span>
                          )}
                        </td>
                        <td className="py-2 px-3 font-mono text-success break-all">
                          {oldElements ? (
                            o?.value || (
                              <span className="text-ink-400 italic">(无)</span>
                            )
                          ) : (
                            <span className="text-ink-400">未上传旧PDF</span>
                          )}
                        </td>
                        <td className="py-2 px-3 font-mono text-danger break-all">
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
                    <div className="px-3 py-2 bg-surface-2 border-b border-border-subtle flex items-center justify-between text-xs font-bold text-ink-900">
                      <span className="flex items-center gap-1.5">
                        <Table2 className="w-4 h-4 text-brand-600" />
                        {title}
                      </span>
                      <span className="font-mono text-[11px] text-ink-500">
                        共 {activeTable?.rows.length || 0} 行
                      </span>
                    </div>
                    <div className="overflow-x-auto max-h-96">
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="bg-brand-50 text-ink-900 text-[11px] border-b border-border-strong">
                            <th className="py-1.5 px-2.5 w-12">#</th>
                            {(activeTable?.headers || []).map((h, hi) => (
                              <th key={hi} className="py-1.5 px-2.5">
                                {h}
                              </th>
                            ))}
                            {dualMode && (
                              <th className="py-1.5 px-2.5">新版对照行</th>
                            )}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border-subtle font-mono">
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
                                        : 'text-success'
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
              <div className="text-xs font-bold text-success bg-success-soft px-2.5 py-1.5 rounded border border-success-line">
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
              <div className="text-xs font-bold text-danger bg-danger-soft px-2.5 py-1.5 rounded border border-danger-line">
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
          <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="space-y-1.5">
              <div className="font-bold text-ink-900">
                旧版第 {currentPage} 页完整识别文本
              </div>
              <pre className="p-3 rounded-xl bg-surface-2 border border-border-subtle text-ink-900 font-mono text-[11px] whitespace-pre-wrap max-h-96 overflow-auto leading-relaxed">
                {oldElements?.fullText || '(未上传或暂无识别文本)'}
              </pre>
            </div>
            <div className="space-y-1.5">
              <div className="font-bold text-ink-900">
                新版第 {currentPage} 页完整识别文本
              </div>
              <pre className="p-3 rounded-xl bg-surface-2 border border-border-subtle text-ink-900 font-mono text-[11px] whitespace-pre-wrap max-h-96 overflow-auto leading-relaxed">
                {newElements?.fullText || '(未上传或暂无识别文本)'}
              </pre>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
