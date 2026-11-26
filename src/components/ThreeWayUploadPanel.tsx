import React, { useState } from 'react';
import { UploadedPdfDoc } from '../types/contract';
import { GlassIconBadge } from './DirectoryPrimitives';
import {
  Upload,
  AlertCircle,
  Trash2,
  RotateCcw,
  Loader2,
  ChevronDown,
  ChevronUp,
  FileText,
} from 'lucide-react';

export type PdfSlotProgress = {
  phase: 'uploading' | 'done' | 'failed';
  percent: number;
  message?: string;
};

interface ThreeWayUploadPanelProps {
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  isParsing: boolean;
  parseProgress?: { current: number; total: number } | null;
  parseError: string | null;
  oldProgress?: PdfSlotProgress | null;
  newProgress?: PdfSlotProgress | null;
  engineNote?: string | null;
  onUploadOldPdf: (file: File) => void;
  onUploadNewPdf: (file: File) => void;
  onRetryOldPdf?: () => void;
  onRetryNewPdf?: () => void;
  onClearOldPdf: () => void;
  onClearNewPdf: () => void;
  onResetWorkspace: () => void;
}

function UploadProgress({
  progress,
  onRetry,
}: {
  progress: PdfSlotProgress;
  onRetry?: () => void;
}) {
  const label =
    progress.phase === 'done'
      ? '上传完成'
      : progress.phase === 'failed'
        ? '上传失败'
        : '正在上传';
  const percent = Math.max(0, Math.min(100, Math.round(progress.percent)));

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-3">
        <span className="wb-meta">{label}</span>
        <span className="wb-num text-[12px] font-medium text-ink-900">{percent}%</span>
      </div>
      <div
        className="wb-upload-track h-2 overflow-hidden rounded-full"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label={label}
      >
        <span
          className="wb-upload-fill block h-full rounded-full transition-[width] duration-200"
          style={{ width: `${percent}%` }}
        />
      </div>
      {progress.phase === 'failed' && (
        <div className="flex items-center justify-between gap-2">
          <span className="wb-meta text-danger">{progress.message || '上传失败，请重试'}</span>
          {onRetry && (
            <button type="button" onClick={onRetry} className="wb-btn-ghost">
              重试
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const ThreeWayUploadPanel: React.FC<ThreeWayUploadPanelProps> = ({
  oldPdf,
  newPdf,
  isParsing,
  parseProgress,
  parseError,
  oldProgress,
  newProgress,
  engineNote,
  onUploadOldPdf,
  onUploadNewPdf,
  onRetryOldPdf,
  onRetryNewPdf,
  onClearOldPdf,
  onClearNewPdf,
  onResetWorkspace,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [dragTarget, setDragTarget] = useState<'old' | 'new' | null>(null);

  const isDualReady = Boolean(oldPdf && newPdf);
  const hasAnyCustomPdf = Boolean(oldPdf || newPdf);

  const handleDrop = (
    e: React.DragEvent<HTMLLabelElement>,
    target: 'old' | 'new'
  ) => {
    e.preventDefault();
    setDragTarget(null);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (target === 'old') onUploadOldPdf(file);
    else onUploadNewPdf(file);
  };

  return (
    <section aria-label="数据源上传" className="space-y-5">
      <h2 className="wb-title">数据源上传</h2>

      <div className="glass-panel wb-sheet-pad space-y-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-2.5">
            <p className="wb-body text-ink-600">
              {isDualReady
                ? '打印服务商与打印平台 PDF 都已就绪，可以做双版本比对。'
                : hasAnyCustomPdf
                  ? '目前只有一侧 PDF。上传另一侧之后才能判定打印服务商与打印平台是否一致。'
                  : '请上传打印服务商 PDF 与打印平台 PDF，上传后才会出现双屏对比。'}
            </p>
            {engineNote && (
              <div className="wb-glass-well inline-flex items-center gap-2 rounded-xl px-4 py-2 wb-meta font-medium text-ink-900">
                {engineNote}
              </div>
            )}
            {isParsing && (
              <p className="inline-flex items-center gap-2 text-[14px] font-medium text-brand-700 wb-num">
                <Loader2 className="w-4 h-4 animate-spin" />
                {parseProgress
                  ? `正在解析 PDF 第 ${parseProgress.current} / ${parseProgress.total} 页`
                  : '正在解析 PDF 页面、图像指令与文本坐标'}
              </p>
            )}
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            {hasAnyCustomPdf && (
              <button
                type="button"
                onClick={onResetWorkspace}
                className="wb-btn-ghost"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>清空工作台</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              className="wb-btn-ghost"
              aria-expanded={!collapsed}
            >
              {collapsed ? (
                <>
                  <span>展开上传区</span>
                  <ChevronDown className="w-3.5 h-3.5" />
                </>
              ) : (
                <>
                  <span>收起上传区</span>
                  <ChevronUp className="w-3.5 h-3.5" />
                </>
              )}
            </button>
          </div>
        </div>

        {parseError && (
          <div
            role="alert"
            className="px-4 py-3 rounded-xl border border-danger-line bg-danger-soft/85 text-[14px] font-medium text-danger flex items-center gap-2.5"
          >
            <AlertCircle className="w-4 h-4 text-danger shrink-0" />
            <span>{parseError}</span>
          </div>
        )}

        {!collapsed && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 sm:gap-6">
            <div className={`glass-subcard wb-glass-kpi flex flex-col justify-between gap-6 min-h-[188px] ${dragTarget === 'old' ? 'is-hot' : ''}`}>
              <div className="space-y-3">
                <div className="inline-flex items-baseline gap-1.5 text-ink-500">
                  <span className="wb-mono text-[12.5px] font-medium text-brand-600">01</span>
                  <span aria-hidden="true">·</span>
                  <span className="wb-serif-en text-[14.5px] text-ink-600">Baseline PDF</span>
                </div>
                <div className="flex items-center justify-between gap-2.5">
                  <div className="flex items-center gap-2.5 min-w-0 wb-card-title text-ink-900">
                    <GlassIconBadge tone={oldPdf ? 'brand' : 'neutral'} size="sm">
                      <FileText className="w-4 h-4" strokeWidth={1.6} />
                    </GlassIconBadge>
                    <span className="truncate">打印服务商 PDF</span>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {oldPdf ? (
                      <>
                        <span className="wb-badge wb-badge-brand">已上传</span>
                        <button
                          type="button"
                          onClick={onClearOldPdf}
                          className="p-1.5 text-ink-400 hover:text-danger rounded-lg hover:bg-danger-soft transition-colors"
                          aria-label="移除打印服务商PDF"
                          title="移除打印服务商PDF"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </>
                    ) : (
                      <span className="wb-badge">待上传</span>
                    )}
                  </div>
                </div>
                {oldPdf ? (
                  <p
                    className="wb-data text-[13.5px] text-ink-700 truncate"
                    title={oldPdf.fileName}
                  >
                    {oldPdf.fileName} · {oldPdf.pageCount} 页 · {formatFileSize(oldPdf.fileSize)}
                  </p>
                ) : (
                  <p className="wb-meta">尚未上传，支持点击选择或直接拖拽 PDF 文件至此</p>
                )}
              </div>
              {oldProgress && <UploadProgress progress={oldProgress} onRetry={onRetryOldPdf} />}
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragTarget('old');
                }}
                onDragLeave={() => setDragTarget(null)}
                onDrop={(e) => handleDrop(e, 'old')}
                className={`glass-button wb-drop ${dragTarget === 'old' ? 'is-hot' : ''}`}
              >
                <Upload className="w-4 h-4 text-brand-600" />
                <span>{oldPdf ? '替换打印服务商 PDF' : '上传打印服务商合同 PDF (.pdf)'}</span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  aria-label="上传打印服务商合同PDF"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadOldPdf(f);
                    e.target.value = '';
                  }}
                  className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
                />
              </label>
            </div>

            <div className={`glass-subcard wb-glass-kpi flex flex-col justify-between gap-6 min-h-[188px] ${dragTarget === 'new' ? 'is-hot' : ''}`}>
              <div className="space-y-3">
                <div className="inline-flex items-baseline gap-1.5 text-ink-500">
                  <span className="wb-mono text-[12.5px] font-medium text-brand-600">02</span>
                  <span aria-hidden="true">·</span>
                  <span className="wb-serif-en text-[14.5px] text-ink-600">Candidate PDF</span>
                </div>
                <div className="flex items-center justify-between gap-2.5">
                  <div className="flex items-center gap-2.5 min-w-0 wb-card-title text-ink-900">
                    <GlassIconBadge tone={newPdf ? 'brand' : 'neutral'} size="sm">
                      <FileText className="w-4 h-4" strokeWidth={1.6} />
                    </GlassIconBadge>
                    <span className="truncate">打印平台 PDF</span>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {newPdf ? (
                      <>
                        <span className="wb-badge wb-badge-brand">已上传</span>
                        <button
                          type="button"
                          onClick={onClearNewPdf}
                          className="p-1.5 text-ink-400 hover:text-danger rounded-lg hover:bg-danger-soft transition-colors"
                          aria-label="移除打印平台PDF"
                          title="移除打印平台PDF"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </>
                    ) : (
                      <span className="wb-badge">待上传</span>
                    )}
                  </div>
                </div>
                {newPdf ? (
                  <p
                    className="wb-data text-[13.5px] text-ink-700 truncate"
                    title={newPdf.fileName}
                  >
                    {newPdf.fileName} · {newPdf.pageCount} 页 · {formatFileSize(newPdf.fileSize)}
                  </p>
                ) : (
                  <p className="wb-meta">尚未上传，支持点击选择或直接拖拽 PDF 文件至此</p>
                )}
              </div>
              {newProgress && <UploadProgress progress={newProgress} onRetry={onRetryNewPdf} />}
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragTarget('new');
                }}
                onDragLeave={() => setDragTarget(null)}
                onDrop={(e) => handleDrop(e, 'new')}
                className={`glass-button wb-drop ${dragTarget === 'new' ? 'is-hot' : ''}`}
              >
                <Upload className="w-4 h-4 text-brand-600" />
                <span>{newPdf ? '替换打印平台 PDF' : '上传打印平台合同 PDF (.pdf)'}</span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  aria-label="上传打印平台合同PDF"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadNewPdf(f);
                    e.target.value = '';
                  }}
                  className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
                />
              </label>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
