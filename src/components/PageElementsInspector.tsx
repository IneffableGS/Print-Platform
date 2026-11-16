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
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-blue-100 text-blue-800 border border-blue-200 text-[10px] font-bold">
        <Sparkles className="w-3 h-3" />
        AI 视觉全识别
      </span>
    );
  }
  if (mode === 'LOCAL_OCR') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-200 text-[10px] font-bold">
        <ScanText className="w-3 h-3" />
        本地 OCR 已识别
      </span>
    );
  }
  if (mode === 'HYBRID') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-100 text-indigo-800 border border-indigo-200 text-[10px] font-bold">
        <Layers className="w-3 h-3" />
        矢量 + 视觉双增强
      </span>
    );
  }
  if (mode === 'HYBRID_PENDING') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-violet-100 text-violet-800 border border-violet-300 text-[10px] font-bold">
        <Stamp className="w-3 h-3" />
        图文混合 · 含印章待核验
      </span>
    );
  }
  if (needsOcr || mode === 'PENDING_OCR') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-300 text-[10px] font-bold">
        <ScanText className="w-3 h-3" />
        纯图片页 · 待 OCR
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 border border-emerald-200 text-[10px] font-bold">
      <CheckCircle2 className="w-3 h-3" />
      矢量全文已解析
    </span>
  );
}

function VisualTypeBadge({ item }: { item: PageVisualElement }) {
  const iconMap = {
    SEAL: <Stamp className="w-3.5 h-3.5 text-rose-600" />,
    QR_CODE: <QrCode className="w-3.5 h-3.5 text-slate-700" />,
    BARCODE: <Barcode className="w-3.5 h-3.5 text-slate-700" />,
    SIGNATURE: <FileText className="w-3.5 h-3.5 text-indigo-600" />,
    CHECKBOX: item.checked ? (
      <CheckSquare className="w-3.5 h-3.5 text-emerald-600" />
    ) : (
      <Square className="w-3.5 h-3.5 text-slate-400" />
    ),
    WATERMARK: <ShieldAlert className="w-3.5 h-3.5 text-amber-600" />,
    LOGO: <Layers className="w-3.5 h-3.5 text-blue-600" />,
  };

  return (
    <div className="flex items-start gap-2 p-2 rounded-md border border-slate-200 bg-white text-xs">
      <div className="mt-0.5 shrink-0">{iconMap[item.type]}</div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-1.5">
          <span className="font-bold text-slate-900 truncate">{item.label}</span>
          <span
            className={`px-1.5 py-0.2 rounded text-[9px] font-mono shrink-0 ${
              item.source === 'ocr'
                ? 'bg-indigo-100 text-indigo-800'
                : 'bg-slate-100 text-slate-600'
            }`}
          >
            {item.source === 'ocr' ? 'AI OCR' : '矢量层'}
          </span>
        </div>
        <div className="text-[11px] text-slate-600 mt-0.5 break-all">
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
      <div className="bg-gradient-to-r from-blue-700 to-blue-800 text-white rounded-lg p-3.5 border border-blue-900/20 shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <Cpu className="w-4 h-4 text-blue-200" />
            <span className="text-xs font-bold">
              全合同文字可读率：{recognizedPagesCount} / {totalUploadedPages} 页可直接对比
            </span>
            {pendingPagesCount === 0 ? (
              <span className="px-2 py-0.5 rounded-full bg-emerald-500 text-white text-[10px] font-bold">
                100% 页面文本已识别
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded-full bg-white text-blue-800 text-[10px] font-bold">
                {pendingPagesCount} 页纯图片待 OCR
                {hybridPendingCount > 0
                  ? ` · ${hybridPendingCount} 页含印章待核验`
                  : ''}
              </span>
            )}
          </div>
          <p className="text-[11px] text-blue-100">
            第 {currentPage} 页归属章节：
            <strong className="text-white ml-1">
              {comparison.sectionName}
            </strong>
            {activeSingle?.pageCode && (
              <span className="ml-2 font-mono text-sky-200">
                [{activeSingle.pageCode}]
              </span>
            )}
            <span className="mx-2">•</span>
            本页可比要素数：
            <strong className="text-emerald-300 ml-1">
              {comparison.comparableCount}
            </strong>
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {pendingPagesCount > 0 && (
            <button
              type="button"
              disabled={ocrInProgress.active}
              onClick={onBatchRecognizePending}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-white hover:bg-blue-50 disabled:opacity-60 text-blue-700 text-xs font-bold transition-colors shadow-xs"
            >
              {ocrInProgress.active ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-blue-600" />
                  <span>
                    {ocrInProgress.label}
                    {ocrInProgress.total > 0
                      ? ` (${ocrInProgress.current}/${ocrInProgress.total})`
                      : ''}
                  </span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5 text-blue-600" />
                  <span>
                    {modelPlatformConfigured
                      ? `一键 AI 基座识别全部图片页 (${pendingPagesCount}页)`
                      : visionConfigured
                        ? `一键 AI 识别全部图片页 (${pendingPagesCount}页)`
                        : `一键本地 OCR 识别全部图片页 (${pendingPagesCount}页)`}
                  </span>
                </>
              )}
            </button>
          )}

          <button
            type="button"
            disabled={ocrInProgress.active}
            onClick={() => onRecognizeSinglePage(currentPage)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white border border-blue-400/50 text-xs font-medium transition-colors"
            title={
              modelPlatformConfigured
                ? `本地渲成页图后交给 AI 基座（${modelPlatformModel}）识别，不上传 PDF 文件`
                : visionConfigured
                  ? '调用中国国产多模态视觉大模型深度识别本页文字、印章、二维码与表格'
                  : '调用内置本地离线 OCR 引擎（Tesseract 中文+英文）识别本页图像文字'
            }
          >
            {ocrInProgress.active ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-200" />
            ) : (
              <ScanText className="w-3.5 h-3.5 text-sky-200" />
            )}
            <span>
              {modelPlatformConfigured
                ? `本页 AI 基座识别（${modelPlatformModel}）`
                : visionConfigured
                  ? '本页 AI 全要素深度识别'
                  : '本页本地 OCR 识别'}
            </span>
          </button>

          {dualMode && (
            <button
              type="button"
              disabled={aiAudit?.loading}
              onClick={() => onRunAiPageAudit(currentPage)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-white text-xs font-bold transition-colors"
            >
              {aiAudit?.loading ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              <span>
                {modelPlatformConfigured
                  ? `AI 基座语义核对本页（${modelPlatformModel}）`
                  : visionConfigured
                    ? 'AI 语义核对本页'
                    : '规则预审本页'}
              </span>
            </button>
          )}
        </div>
      </div>

      {/* Domestic Multimodal Failover Chain + Built-in Local OCR Status Strip */}
      <div className="bg-white rounded-lg border border-blue-200 px-3.5 py-2.5 text-xs space-y-2 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-bold text-blue-950 flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5 text-blue-600" />
            <span>
              图片页视觉识别引擎：国产多模态大模型多级降级链路 + 内置本地 OCR 引擎
            </span>
          </div>
          <span
            className={`px-2 py-0.5 rounded font-mono text-[10px] font-bold ${
              modelPlatformConfigured || visionConfigured
                ? 'bg-emerald-100 text-emerald-800 border border-emerald-200'
                : 'bg-sky-100 text-sky-800 border border-sky-200'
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
                      ? 'bg-blue-50 border-blue-300 text-blue-900 font-bold'
                      : 'bg-slate-50 border-slate-200 text-slate-500'
                  }`}
                  title={`${p.role} | 环境变量: ${p.envKey}`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      p.configured ? 'bg-emerald-500' : 'bg-slate-300'
                    }`}
                  />
                  <span>
                    T{p.tier}: {p.model}
                  </span>
                </div>
                <span className="text-slate-300 text-[10px]">→</span>
                {idx === visionProviders.length - 1 && (
                  <div className="inline-flex items-center gap-1 px-2 py-0.5 rounded border bg-sky-50 border-sky-300 text-sky-900 font-bold text-[10px] font-mono">
                    <span className="w-1.5 h-1.5 rounded-full bg-sky-500" />
                    <span>兜底: 本地 Tesseract 中文OCR</span>
                  </div>
                )}
              </React.Fragment>
            ))}
          </div>
        )}

        {modelPlatformConfigured && (
          <div className="text-[11px] text-slate-700 bg-emerald-50/80 border border-emerald-200 rounded px-2.5 py-1.5">
            AI 基座平台（{modelPlatformModel}）已接入。识别：本地把 PDF
            渲成页图后上传页图（不传 PDF 文件）；对比：把本页结构化要素以文本交给基座。
            基座失败时直接报错，不会回退其他外部大模型。
          </div>
        )}

        {!visionConfigured && !modelPlatformConfigured && (
          <div className="text-[11px] text-slate-700 bg-sky-50/70 border border-sky-200 rounded px-2.5 py-1.5">
            当前未配置大模型。纯图片页使用<strong>内置本地离线 OCR（Tesseract 中文+英文）</strong>。
            接入 AI 基座平台做对比验证时，在 API 进程配置
            <code className="mx-1 font-mono bg-white px-1 rounded border border-sky-200">
              MODEL_BASE_URL
            </code>
            <code className="mx-1 font-mono bg-white px-1 rounded border border-sky-200">
              MODEL_TOKEN_URL
            </code>
            <code className="mx-1 font-mono bg-white px-1 rounded border border-sky-200">
              MODEL_DOMAIN
            </code>
            <code className="mx-1 font-mono bg-white px-1 rounded border border-sky-200">
              MODEL_CLIENT_KEY
            </code>
            <code className="mx-1 font-mono bg-white px-1 rounded border border-sky-200">
              MODEL_CLIENT_SEC
            </code>
            （模型名默认 GLM-5.3-Flash）。
          </div>
        )}
      </div>

      {ocrError && (
        <div
          role="alert"
          className="px-3.5 py-2 rounded-md bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0" />
          <span>{ocrError}</span>
        </div>
      )}

      {/* AI Semantic Audit Output Banner if executed */}
      {aiAudit?.result && aiAudit.result.pageNumber === currentPage && (
        <div className="bg-blue-50 border border-blue-200 rounded-lg p-3.5 space-y-2 text-xs">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 font-bold text-blue-950">
              <Sparkles className="w-4 h-4 text-blue-600" />
              <span>AI 第 {currentPage} 页语义对比审查报告</span>
              {aiAudit.result.modelUsed && (
                <span className="px-1.5 py-0.5 rounded bg-white border border-blue-200 font-mono text-[10px] text-blue-700">
                  {aiAudit.result.providerUsed} / {aiAudit.result.modelUsed}
                </span>
              )}
            </div>
            <span
              className={`px-2 py-0.5 rounded font-mono text-[10px] font-bold ${
                aiAudit.result.verdict === 'CONSISTENT'
                  ? 'bg-emerald-100 text-emerald-800'
                  : aiAudit.result.verdict === 'MINOR_DIFF'
                  ? 'bg-amber-100 text-amber-800'
                  : 'bg-rose-100 text-rose-800'
              }`}
            >
              {aiAudit.result.verdict}
            </span>
          </div>
          <p className="text-slate-800">{aiAudit.result.summary}</p>
          {aiAudit.result.keyFindings?.length > 0 && (
            <ul className="list-disc pl-5 text-slate-700 space-y-0.5">
              {aiAudit.result.keyFindings.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          )}
          <div className="text-[11px] text-indigo-900 bg-white/80 rounded p-2 border border-indigo-100">
            <strong>模板建议：</strong>
            {aiAudit.result.templateFixSuggestion}
          </div>
        </div>
      )}

      {/* Sub-navigation for element categories on the current page */}
      <div className="bg-white border border-blue-200 rounded-lg shadow-xs overflow-hidden">
        <div className="px-4 py-2.5 bg-blue-50/70 border-b border-blue-200 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 flex-wrap text-xs">
            <button
              type="button"
              onClick={() => setActiveGroup('overview')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'overview'
                  ? 'bg-blue-600 text-white font-bold'
                  : 'text-slate-700 hover:bg-blue-100/70'
              }`}
            >
              本页差异与概览 ({comparison.diffCount})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('kv')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'kv'
                  ? 'bg-blue-600 text-white font-bold'
                  : 'text-slate-700 hover:bg-blue-100/70'
              }`}
            >
              键值对要素 ({kvLabels.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('tables')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'tables'
                  ? 'bg-blue-600 text-white font-bold'
                  : 'text-slate-700 hover:bg-blue-100/70'
              }`}
            >
              表格数据 ({Math.max(oldElements?.tables.length ?? 0, newElements?.tables.length ?? 0)})
            </button>
            <button
              type="button"
              onClick={() => setActiveGroup('visuals')}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                activeGroup === 'visuals'
                  ? 'bg-blue-600 text-white font-bold'
                  : 'text-slate-700 hover:bg-blue-100/70'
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
                  ? 'bg-blue-600 text-white font-bold'
                  : 'text-slate-700 hover:bg-blue-100/70'
              }`}
            >
              完整识别文本与段落
            </button>
          </div>

          <div className="flex items-center gap-2">
            {oldElements && (
              <div className="flex items-center gap-1 text-[10px]">
                <span className="text-slate-500">旧:</span>
                <RecognitionBadge
                  mode={oldElements.recognitionMode}
                  needsOcr={oldElements.needsVisionOcr}
                />
              </div>
            )}
            {newElements && (
              <div className="flex items-center gap-1 text-[10px]">
                <span className="text-slate-500">新:</span>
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
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <div className="text-[11px] text-slate-500">本页结构化字段</div>
                <div className="text-lg font-bold text-slate-900 font-mono mt-0.5">
                  {kvLabels.length} 项
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <div className="text-[11px] text-slate-500">表格提取</div>
                <div className="text-lg font-bold text-slate-900 font-mono mt-0.5">
                  {Math.max(
                    oldElements?.tables.length ?? 0,
                    newElements?.tables.length ?? 0
                  )}{' '}
                  张
                </div>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <div className="text-[11px] text-slate-500">视觉/表单控件</div>
                <div className="text-lg font-bold text-slate-900 font-mono mt-0.5">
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
                    ? 'bg-rose-50 border-rose-200'
                    : 'bg-emerald-50 border-emerald-200'
                }`}
              >
                <div className="text-[11px] text-slate-600">本页要素差异</div>
                <div
                  className={`text-lg font-bold font-mono mt-0.5 ${
                    comparison.diffCount > 0
                      ? 'text-rose-700'
                      : 'text-emerald-700'
                  }`}
                >
                  {comparison.diffCount} 项
                </div>
              </div>
            </div>

            {/* Image page prompt if pending OCR */}
            {activeSingle?.needsVisionOcr && (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-300 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-950">
                <div className="flex items-center gap-2 flex-1 min-w-[240px]">
                  <ScanText className="w-4 h-4 text-amber-700 shrink-0" />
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
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-700 disabled:opacity-60 text-white font-bold text-xs shrink-0"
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
              <div className="p-3 rounded-lg bg-violet-50 border border-violet-300 flex flex-wrap items-center justify-between gap-2 text-xs text-violet-950">
                <div className="flex items-center gap-2 flex-1 min-w-[240px]">
                  <Stamp className="w-4 h-4 text-violet-700 shrink-0" />
                  <span>
                    第 {currentPage} 页（{comparison.sectionName}）的矢量文字（{activeSingle.vectorCharCount} 字）已提取完成，同时检测到 {activeSingle.imageOpCount} 个电子印章 / 二维码 / 签名图像。可点击右侧按钮追加图像核验。
                  </span>
                </div>
                <button
                  type="button"
                  disabled={ocrInProgress.active}
                  onClick={() => onRecognizeSinglePage(currentPage)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-violet-600 hover:bg-violet-700 disabled:opacity-60 text-white font-bold text-xs shrink-0"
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
              <div className="p-2.5 rounded-lg bg-sky-50 border border-sky-200 text-xs text-sky-900 flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-sky-600 shrink-0 mt-0.5" />
                <div className="space-y-1 min-w-0">
                  {(activeSingle.providerUsed || activeSingle.modelUsed) && (
                    <div className="font-mono text-[11px] font-bold text-sky-950">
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
              <div className="border border-rose-200 rounded-lg overflow-hidden">
                <div className="px-3 py-2 bg-rose-50 border-b border-rose-200 text-xs font-bold text-rose-900 flex items-center gap-1.5">
                  <XCircle className="w-4 h-4 text-rose-600" />
                  第 {currentPage} 页检出 {comparison.diffs.length} 项元素级差异
                </div>
                <div className="divide-y divide-rose-100 text-xs">
                  {comparison.diffs.map((d) => (
                    <div key={d.id} className="p-3 space-y-1 bg-white">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-slate-900">
                          {d.elementLabel}
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-mono text-[10px]">
                          {d.category}
                        </span>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[11px]">
                        <div className="p-2 rounded bg-emerald-50 border border-emerald-200 text-emerald-950 break-all">
                          旧版: {d.oldValue}
                        </div>
                        <div className="p-2 rounded bg-rose-50 border border-rose-200 text-rose-950 break-all">
                          新版: {d.newValue}
                        </div>
                      </div>
                      <div className="text-[11px] text-slate-600">{d.note}</div>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="p-4 rounded-lg bg-emerald-50/70 border border-emerald-200 text-xs text-emerald-900 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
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
                  <tr className="bg-blue-700 text-white text-[11px]">
                    <th className="py-2 px-3">要素名称 / 标签</th>
                    <th className="py-2 px-3 bg-blue-800/70 text-emerald-200">
                      旧平台识别值
                    </th>
                    <th className="py-2 px-3 bg-blue-800/70 text-sky-200">
                      新平台识别值
                    </th>
                    <th className="py-2 px-3 w-24">状态</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {kvLabels.map((label, idx) => {
                    const o = findKvVal(oldElements, label);
                    const n = findKvVal(newElements, label);
                    const isDiff =
                      dualMode &&
                      (o?.value || '(缺失)') !== (n?.value || '(缺失)');

                    return (
                      <tr
                        key={`${label}-${idx}`}
                        className={isDiff ? 'bg-rose-50/60' : 'hover:bg-slate-50'}
                      >
                        <td className="py-2 px-3 font-medium text-slate-900">
                          {label}
                          {(o?.critical || n?.critical) && (
                            <span className="ml-1.5 px-1 py-0.2 rounded bg-red-100 text-red-700 text-[9px] font-bold">
                              关键
                            </span>
                          )}
                        </td>
                        <td className="py-2 px-3 font-mono text-emerald-950 break-all">
                          {oldElements ? (
                            o?.value || (
                              <span className="text-slate-400 italic">(无)</span>
                            )
                          ) : (
                            <span className="text-slate-400">未上传旧PDF</span>
                          )}
                        </td>
                        <td className="py-2 px-3 font-mono text-rose-950 break-all">
                          {newElements ? (
                            n?.value || (
                              <span className="text-slate-400 italic">(无)</span>
                            )
                          ) : (
                            <span className="text-slate-400">未上传新PDF</span>
                          )}
                        </td>
                        <td className="py-2 px-3">
                          {!dualMode ? (
                            <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10px]">
                              已提取
                            </span>
                          ) : isDiff ? (
                            <span className="px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px] font-bold">
                              不一致
                            </span>
                          ) : (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">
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
              <div className="p-6 text-center text-xs text-slate-500">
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
                    className="border border-slate-200 rounded-lg overflow-hidden"
                  >
                    <div className="px-3 py-2 bg-slate-100 border-b border-slate-200 flex items-center justify-between text-xs font-bold text-slate-800">
                      <span className="flex items-center gap-1.5">
                        <Table2 className="w-4 h-4 text-indigo-600" />
                        {title}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500">
                        共 {activeTable?.rows.length || 0} 行
                      </span>
                    </div>
                    <div className="overflow-x-auto max-h-96">
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="bg-blue-700 text-white text-[11px]">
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
                        <tbody className="divide-y divide-slate-200 font-mono">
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
                                  rowDiff ? 'bg-rose-50' : 'hover:bg-slate-50'
                                }
                              >
                                <td className="py-1.5 px-2.5 text-slate-400">
                                  {rIdx + 1}
                                </td>
                                {row.map((cell, cIdx) => (
                                  <td
                                    key={cIdx}
                                    className="py-1.5 px-2.5 text-slate-800"
                                  >
                                    {cell}
                                  </td>
                                ))}
                                {dualMode && (
                                  <td
                                    className={`py-1.5 px-2.5 ${
                                      rowDiff
                                        ? 'text-rose-700 font-bold'
                                        : 'text-emerald-700'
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
              <div className="p-6 text-center text-xs text-slate-500">
                本页未检出结构化表格。
              </div>
            )}
          </div>
        )}

        {/* Group 4: Visual Elements & Checkboxes */}
        {activeGroup === 'visuals' && (
          <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-2">
              <div className="text-xs font-bold text-emerald-900 bg-emerald-50 px-2.5 py-1.5 rounded border border-emerald-200">
                旧版 PDF 视觉与表单元素 ({oldElements?.visualElements.length ?? 0})
              </div>
              {oldElements?.visualElements.length ? (
                <div className="space-y-2">
                  {oldElements.visualElements.map((v) => (
                    <VisualTypeBadge key={v.id} item={v} />
                  ))}
                </div>
              ) : (
                <div className="p-4 rounded border border-dashed border-slate-300 text-xs text-slate-500 text-center">
                  {oldElements
                    ? '未检出印章/勾选框/二维码（可尝试点击本页 AI 全要素识别）'
                    : '未上传旧版 PDF'}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="text-xs font-bold text-rose-900 bg-rose-50 px-2.5 py-1.5 rounded border border-rose-200">
                新版 PDF 视觉与表单元素 ({newElements?.visualElements.length ?? 0})
              </div>
              {newElements?.visualElements.length ? (
                <div className="space-y-2">
                  {newElements.visualElements.map((v) => (
                    <VisualTypeBadge key={v.id} item={v} />
                  ))}
                </div>
              ) : (
                <div className="p-4 rounded border border-dashed border-slate-300 text-xs text-slate-500 text-center">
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
              <div className="font-bold text-blue-900">
                旧版第 {currentPage} 页完整识别文本
              </div>
              <pre className="p-3 rounded-lg bg-blue-50/60 border border-blue-200 text-slate-900 font-mono text-[11px] whitespace-pre-wrap max-h-96 overflow-auto leading-relaxed">
                {oldElements?.fullText || '(未上传或暂无识别文本)'}
              </pre>
            </div>
            <div className="space-y-1.5">
              <div className="font-bold text-blue-900">
                新版第 {currentPage} 页完整识别文本
              </div>
              <pre className="p-3 rounded-lg bg-blue-50/60 border border-blue-200 text-slate-900 font-mono text-[11px] whitespace-pre-wrap max-h-96 overflow-auto leading-relaxed">
                {newElements?.fullText || '(未上传或暂无识别文本)'}
              </pre>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
