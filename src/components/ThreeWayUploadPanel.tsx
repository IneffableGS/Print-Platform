import React, { useState } from 'react';
import { UploadedPdfDoc } from '../types/contract';
import {
  Upload,
  AlertCircle,
  Trash2,
  RotateCcw,
  Loader2,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';

interface ThreeWayUploadPanelProps {
  xmlFileName: string;
  xmlSize: number;
  isCustomXml: boolean;
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  isParsing: boolean;
  parseProgress?: { current: number; total: number } | null;
  parseError: string | null;
  onUploadXml: (file: File) => void;
  onUploadOldPdf: (file: File) => void;
  onUploadNewPdf: (file: File) => void;
  onClearOldPdf: () => void;
  onClearNewPdf: () => void;
  onResetWorkspace: () => void;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const ThreeWayUploadPanel: React.FC<ThreeWayUploadPanelProps> = ({
  xmlFileName,
  xmlSize,
  isCustomXml,
  oldPdf,
  newPdf,
  isParsing,
  parseProgress,
  parseError,
  onUploadXml,
  onUploadOldPdf,
  onUploadNewPdf,
  onClearOldPdf,
  onClearNewPdf,
  onResetWorkspace,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [dragTarget, setDragTarget] = useState<'xml' | 'old' | 'new' | null>(null);

  const isRealThreeWay = Boolean(oldPdf && newPdf);
  const hasAnyCustomPdf = Boolean(oldPdf || newPdf);
  const hasWorkspaceFiles = isCustomXml || hasAnyCustomPdf;

  const handleDrop = (
    e: React.DragEvent<HTMLLabelElement>,
    target: 'xml' | 'old' | 'new'
  ) => {
    e.preventDefault();
    setDragTarget(null);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (target === 'xml') onUploadXml(file);
    else if (target === 'old') onUploadOldPdf(file);
    else onUploadNewPdf(file);
  };

  return (
    <section aria-label="数据源上传" className="space-y-4">
      <h2 className="wb-title">数据源上传</h2>
      <div className="dir-tray">
      <div className="dir-sheet p-5 sm:p-7 space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-2">
            <p className="wb-meta">
              {isRealThreeWay
                ? 'XML 与两侧 PDF 都已就绪，可以做三方比对。'
                : hasAnyCustomPdf
                  ? '目前只有一侧 PDF。上传另一侧之后才能判定新旧平台是否一致。'
                  : '请上传承保 XML、旧平台 PDF 与新平台 PDF，上传后才会出现双屏对比。'}
            </p>
            {isParsing && (
              <p className="inline-flex items-center gap-1.5 text-[13px] font-medium text-brand-700">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                {parseProgress
                  ? `正在解析 PDF 第 ${parseProgress.current} / ${parseProgress.total} 页`
                  : '正在解析 PDF 页面、图像指令与文本坐标'}
              </p>
            )}
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {hasWorkspaceFiles && (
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
            className="px-3 py-2 rounded-md bg-danger-soft text-[13px] font-medium text-danger flex items-center gap-2"
          >
            <AlertCircle className="w-4 h-4 text-danger shrink-0" />
            <span>{parseError}</span>
          </div>
        )}

        {!collapsed && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="rounded-lg bg-surface-2 p-5 flex flex-col justify-between gap-5 min-h-[148px]">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[15px] font-medium text-ink-900">承保 XML</div>
                  {isCustomXml && xmlFileName ? (
                    <div
                      className="mt-0.5 text-[12px] font-medium text-ink-600 truncate"
                      title={xmlFileName}
                    >
                      {xmlFileName} · {formatFileSize(xmlSize)}
                    </div>
                  ) : (
                    <div className="mt-0.5 text-[12px] font-medium text-ink-600">
                      未上传
                    </div>
                  )}
                </div>
                <span className={`wb-badge shrink-0 ${isCustomXml ? 'wb-badge-brand' : ''}`}>
                  {isCustomXml ? '已上传' : '待上传'}
                </span>
              </div>
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragTarget('xml');
                }}
                onDragLeave={() => setDragTarget(null)}
                onDrop={(e) => handleDrop(e, 'xml')}
                className={`wb-drop ${dragTarget === 'xml' ? 'is-hot' : ''}`}
              >
                <Upload className="w-3.5 h-3.5" />
                <span>上传或替换 XML 文件 (.xml)</span>
                <input
                  type="file"
                  accept=".xml,text/xml,application/xml"
                  aria-label="上传上游承保中心XML文件"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadXml(f);
                    e.target.value = '';
                  }}
                  className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
                />
              </label>
            </div>

            <div className="rounded-lg bg-surface-2 p-5 flex flex-col justify-between gap-5 min-h-[148px]">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[15px] font-medium text-ink-900">旧平台 PDF</div>
                  {oldPdf ? (
                    <div
                      className="mt-0.5 text-[12px] font-medium text-success truncate"
                      title={oldPdf.fileName}
                    >
                      {oldPdf.fileName} · {oldPdf.pageCount} 页 · {formatFileSize(oldPdf.fileSize)}
                    </div>
                  ) : (
                    <div className="mt-0.5 text-[12px] font-medium text-ink-600">未上传</div>
                  )}
                </div>
                {oldPdf ? (
                  <button
                    type="button"
                    onClick={onClearOldPdf}
                    className="p-1 text-ink-400 hover:text-danger rounded hover:bg-danger-soft transition-colors"
                    aria-label="移除旧平台PDF"
                    title="移除旧平台PDF"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                ) : (
                  <span className="wb-badge shrink-0">待上传</span>
                )}
              </div>
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragTarget('old');
                }}
                onDragLeave={() => setDragTarget(null)}
                onDrop={(e) => handleDrop(e, 'old')}
                className={`wb-drop ${dragTarget === 'old' ? 'is-hot' : ''}`}
              >
                <Upload className="w-3.5 h-3.5" />
                <span>{oldPdf ? '替换旧平台 PDF' : '上传旧平台合同 PDF (.pdf)'}</span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  aria-label="上传旧打印平台合同PDF"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadOldPdf(f);
                    e.target.value = '';
                  }}
                  className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
                />
              </label>
            </div>

            <div className="rounded-lg bg-surface-2 p-5 flex flex-col justify-between gap-5 min-h-[148px]">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[15px] font-medium text-ink-900">新平台 PDF</div>
                  {newPdf ? (
                    <div
                      className="mt-0.5 text-[12px] font-medium text-danger truncate"
                      title={newPdf.fileName}
                    >
                      {newPdf.fileName} · {newPdf.pageCount} 页 · {formatFileSize(newPdf.fileSize)}
                    </div>
                  ) : (
                    <div className="mt-0.5 text-[12px] font-medium text-ink-600">未上传</div>
                  )}
                </div>
                {newPdf ? (
                  <button
                    type="button"
                    onClick={onClearNewPdf}
                    className="p-1 text-ink-400 hover:text-danger rounded hover:bg-danger-soft transition-colors"
                    aria-label="移除新平台PDF"
                    title="移除新平台PDF"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                ) : (
                  <span className="wb-badge shrink-0">待上传</span>
                )}
              </div>
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragTarget('new');
                }}
                onDragLeave={() => setDragTarget(null)}
                onDrop={(e) => handleDrop(e, 'new')}
                className={`wb-drop ${dragTarget === 'new' ? 'is-hot' : ''}`}
              >
                <Upload className="w-3.5 h-3.5" />
                <span>{newPdf ? '替换新平台 PDF' : '上传新平台合同 PDF (.pdf)'}</span>
                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  aria-label="上传新打印平台合同PDF"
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
      </div>
    </section>
  );
};
