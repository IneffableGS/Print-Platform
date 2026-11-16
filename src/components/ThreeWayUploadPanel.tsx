import React, { useState } from 'react';
import { UploadedPdfDoc } from '../types/contract';
import {
  Upload,
  FileCode2,
  FileText,
  CheckCircle2,
  AlertCircle,
  Trash2,
  RotateCcw,
  ArrowLeftRight,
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
  onLoadSampleRealPdf: (target: 'old' | 'new') => void;
  onClearOldPdf: () => void;
  onClearNewPdf: () => void;
  onResetToDemo: () => void;
  samplePdfAvailable: boolean | null;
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
  onLoadSampleRealPdf,
  onClearOldPdf,
  onClearNewPdf,
  onResetToDemo,
  samplePdfAvailable,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [dragTarget, setDragTarget] = useState<'xml' | 'old' | 'new' | null>(null);

  const isRealThreeWay = Boolean(oldPdf && newPdf);
  const hasAnyCustomPdf = Boolean(oldPdf || newPdf);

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
    <section
      aria-label="三方文件上传与对比源配置"
      className="bg-white border border-blue-200 rounded-xl shadow-sm overflow-hidden"
    >
      {/* Top Status Bar */}
      <div className="px-4 py-3 bg-blue-50/70 border-b border-blue-100 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="flex items-center gap-1.5 text-xs font-bold text-blue-950">
            <ArrowLeftRight className="w-4 h-4 text-blue-600" />
            <span>三方数据源比对中心 (XML + 旧平台PDF + 新平台PDF)</span>
          </div>

          {isRealThreeWay ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
              真实三方 PDF + XML 对比已激活
            </span>
          ) : hasAnyCustomPdf ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-blue-100 text-blue-800 border border-blue-300">
              <AlertCircle className="w-3.5 h-3.5 text-blue-600" />
              单边 PDF 逐页要素识别中（可上传另一侧 PDF 完成三方比对）
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-white text-blue-800 border border-blue-200">
              当前为内置样例演示模式 · 支持上传真实 XML 与多页保单 PDF 逐页解析
            </span>
          )}

          {isParsing && (
            <span className="inline-flex items-center gap-1.5 text-xs text-blue-700 font-medium">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              {parseProgress
                ? `正在解析 PDF 第 ${parseProgress.current} / ${parseProgress.total} 页要素...`
                : '正在解析 PDF 页面、图像指令与文本坐标...'}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={isParsing || samplePdfAvailable !== true}
            onClick={() => onLoadSampleRealPdf('old')}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 border border-blue-700 rounded-md disabled:opacity-50 disabled:cursor-not-allowed transition-colors shadow-xs"
            title={
              samplePdfAvailable
                ? '加载随应用提供的 46 页瑞众聚宝盆电子保单，作为旧平台基准'
                : '仓库未包含 46 页样本 PDF。请自行上传旧平台导出的合同。'
            }
          >
            <FileText className="w-3.5 h-3.5" />
            <span>
              {samplePdfAvailable === true
                ? '加载46页真实合同 (基准)'
                : samplePdfAvailable === false
                  ? '46页样本 PDF 未提供'
                  : '正在检查内置样本'}
            </span>
          </button>

          {(isCustomXml || hasAnyCustomPdf) && (
            <button
              type="button"
              onClick={onResetToDemo}
              className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 bg-white border border-slate-300 rounded-md hover:bg-slate-100 transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>恢复内置示例</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 bg-white border border-slate-300 rounded-md hover:bg-slate-100 transition-colors"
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
          className="px-4 py-2.5 bg-rose-50 border-b border-rose-200 text-xs text-rose-800 flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
          <span>{parseError}</span>
        </div>
      )}

      {!collapsed && (
        <div className="p-4 grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Slot 1: Source XML */}
          <div className="border border-blue-200 rounded-lg p-3 bg-blue-50/40 flex flex-col justify-between gap-2">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-md bg-blue-100 text-blue-700 flex items-center justify-center shrink-0">
                  <FileCode2 className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-bold text-slate-900">
                    1. 上游承保中心 XML (黄金标准)
                  </div>
                  <div className="text-[11px] text-slate-500 truncate max-w-[210px]" title={xmlFileName}>
                    {xmlFileName} ({formatFileSize(xmlSize)})
                  </div>
                </div>
              </div>
              <span className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-blue-100 text-blue-800 shrink-0">
                {isCustomXml ? '已上传' : '内置样例'}
              </span>
            </div>

            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragTarget('xml');
              }}
              onDragLeave={() => setDragTarget(null)}
              onDrop={(e) => handleDrop(e, 'xml')}
              className={`relative mt-1 flex items-center justify-center gap-1.5 px-3 py-2 border border-dashed rounded-md text-xs font-medium cursor-pointer transition-colors ${
                dragTarget === 'xml'
                  ? 'border-blue-500 bg-blue-50 text-blue-700'
                  : 'border-blue-300 bg-white text-blue-700 hover:border-blue-500 hover:bg-blue-50/50'
              }`}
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

          {/* Slot 2: Old Platform PDF */}
          <div
            className={`border rounded-lg p-3 flex flex-col justify-between gap-2 ${
              oldPdf
                ? 'border-emerald-300 bg-emerald-50/40'
                : 'border-slate-200 bg-slate-50/70'
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <div
                  className={`w-8 h-8 rounded-md flex items-center justify-center shrink-0 ${
                    oldPdf
                      ? 'bg-emerald-100 text-emerald-700'
                      : 'bg-slate-200 text-slate-600'
                  }`}
                >
                  <FileText className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-bold text-slate-900">
                    2. 旧打印平台合同 PDF (基准版)
                  </div>
                  {oldPdf ? (
                    <div
                      className="text-[11px] text-emerald-800 truncate max-w-[200px]"
                      title={oldPdf.fileName}
                    >
                      {oldPdf.fileName} · {oldPdf.pageCount} 页 ({formatFileSize(oldPdf.fileSize)})
                    </div>
                  ) : (
                    <div className="text-[11px] text-slate-500">
                      未上传（当前使用模拟基准视图）
                    </div>
                  )}
                </div>
              </div>
              {oldPdf ? (
                <button
                  type="button"
                  onClick={onClearOldPdf}
                  className="p-1 text-slate-400 hover:text-rose-600 rounded hover:bg-rose-50 transition-colors"
                  aria-label="移除旧平台PDF"
                  title="移除旧平台PDF"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              ) : (
                <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-slate-200 text-slate-600 shrink-0">
                  待上传
                </span>
              )}
            </div>

            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragTarget('old');
              }}
              onDragLeave={() => setDragTarget(null)}
              onDrop={(e) => handleDrop(e, 'old')}
              className={`relative mt-1 flex items-center justify-center gap-1.5 px-3 py-2 border border-dashed rounded-md text-xs font-medium cursor-pointer transition-colors ${
                dragTarget === 'old'
                  ? 'border-emerald-500 bg-emerald-50 text-emerald-700'
                  : 'border-slate-300 bg-white text-slate-700 hover:border-emerald-500 hover:bg-emerald-50/40'
              }`}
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

          {/* Slot 3: New Platform PDF */}
          <div
            className={`border rounded-lg p-3 flex flex-col justify-between gap-2 ${
              newPdf
                ? 'border-rose-300 bg-rose-50/40'
                : 'border-slate-200 bg-slate-50/70'
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <div
                  className={`w-8 h-8 rounded-md flex items-center justify-center shrink-0 ${
                    newPdf
                      ? 'bg-rose-100 text-rose-700'
                      : 'bg-slate-200 text-slate-600'
                  }`}
                >
                  <FileText className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-bold text-slate-900">
                    3. 新打印平台合同 PDF (候选版)
                  </div>
                  {newPdf ? (
                    <div
                      className="text-[11px] text-rose-800 truncate max-w-[200px]"
                      title={newPdf.fileName}
                    >
                      {newPdf.fileName} · {newPdf.pageCount} 页 ({formatFileSize(newPdf.fileSize)})
                    </div>
                  ) : (
                    <div className="text-[11px] text-slate-500">
                      未上传（当前使用模拟缺陷视图）
                    </div>
                  )}
                </div>
              </div>
              {newPdf ? (
                <button
                  type="button"
                  onClick={onClearNewPdf}
                  className="p-1 text-slate-400 hover:text-rose-600 rounded hover:bg-rose-50 transition-colors"
                  aria-label="移除新平台PDF"
                  title="移除新平台PDF"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              ) : (
                <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-slate-200 text-slate-600 shrink-0">
                  待上传
                </span>
              )}
            </div>

            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragTarget('new');
              }}
              onDragLeave={() => setDragTarget(null)}
              onDrop={(e) => handleDrop(e, 'new')}
              className={`relative mt-1 flex items-center justify-center gap-1.5 px-3 py-2 border border-dashed rounded-md text-xs font-medium cursor-pointer transition-colors ${
                dragTarget === 'new'
                  ? 'border-rose-500 bg-rose-50 text-rose-700'
                  : 'border-slate-300 bg-white text-slate-700 hover:border-rose-500 hover:bg-rose-50/40'
              }`}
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
    </section>
  );
};
