import React, { useState } from 'react';
import { ParsedXmlDataset, ContractFieldDiff } from '../types/contract';
import { ContractPageCanvas } from './ContractPageCanvas';
import {
  Columns2,
  Layers,
  ZoomIn,
  ZoomOut,
  ChevronLeft,
  ChevronRight,
  AlertTriangle,
  FileCheck2,
  Wrench,
  Copy,
  Check,
  Eye,
  Info
} from 'lucide-react';

interface ContractViewerProps {
  data: ParsedXmlDataset;
  diffs: ContractFieldDiff[];
  selectedDiffId: string | null;
  onSelectDiff: (diffId: string) => void;
  onNavigateToFix: (diffId: string) => void;
}

export const ContractViewer: React.FC<ContractViewerProps> = ({
  data,
  diffs,
  selectedDiffId,
  onSelectDiff,
  onNavigateToFix,
}) => {
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [viewMode, setViewMode] = useState<'split' | 'overlay'>('split');
  const [zoomLevel, setZoomLevel] = useState<number>(100);
  const [showHighlights, setShowHighlights] = useState<boolean>(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const selectedDiff = diffs.find((d) => d.id === selectedDiffId);
  const pageDiffs = diffs.filter((d) => d.page === currentPage);

  const handleCopy = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="space-y-4">
      {/* Viewer Toolbar */}
      <div className="bg-blue-700 text-white rounded-lg p-3 sm:p-4 shadow-md flex flex-wrap items-center justify-between gap-3 border border-blue-800">
        {/* Left: Page Navigator */}
        <div className="flex items-center gap-2">
          <span className="text-xs text-blue-100 font-medium">保单页码:</span>
          <div className="flex items-center bg-blue-800 rounded-md border border-blue-600 p-0.5">
            <button
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="p-1.5 hover:bg-blue-600 disabled:opacity-30 rounded text-blue-100 transition-colors"
              aria-label="Previous Page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            {[1, 2, 3, 4].map((page) => (
              <button
                key={page}
                onClick={() => setCurrentPage(page)}
                className={`px-2.5 py-1 text-xs font-medium rounded transition-colors ${
                  currentPage === page
                    ? 'bg-white text-blue-700 font-bold shadow-xs'
                    : 'text-blue-100 hover:bg-blue-600/70'
                }`}
              >
                第{page}页
                {diffs.some((d) => d.page === page) && (
                  <span
                    className={`ml-1 px-1 py-0.2 rounded-full text-[9px] ${
                      currentPage === page
                        ? 'bg-rose-600 text-white'
                        : 'bg-rose-500 text-white'
                    }`}
                  >
                    {diffs.filter((d) => d.page === page).length}
                  </span>
                )}
              </button>
            ))}
            <button
              onClick={() => setCurrentPage((p) => Math.min(4, p + 1))}
              disabled={currentPage === 4}
              className="p-1.5 hover:bg-blue-600 disabled:opacity-30 rounded text-blue-100 transition-colors"
              aria-label="Next Page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Center: View Mode & Highlights */}
        <div className="flex items-center gap-2">
          <div className="flex items-center bg-blue-800 rounded-md border border-blue-600 p-0.5 text-xs">
            <button
              onClick={() => setViewMode('split')}
              className={`flex items-center gap-1.5 px-3 py-1 rounded transition-colors ${
                viewMode === 'split'
                  ? 'bg-white text-blue-700 font-semibold'
                  : 'text-blue-100 hover:text-white'
              }`}
            >
              <Columns2 className="w-3.5 h-3.5" />
              <span>左右双屏对比 (Split)</span>
            </button>
            <button
              onClick={() => setViewMode('overlay')}
              className={`flex items-center gap-1.5 px-3 py-1 rounded transition-colors ${
                viewMode === 'overlay'
                  ? 'bg-white text-blue-700 font-semibold'
                  : 'text-blue-100 hover:text-white'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>差异透视热力 (Overlay)</span>
            </button>
          </div>

          <button
            onClick={() => setShowHighlights(!showHighlights)}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs border transition-colors ${
              showHighlights
                ? 'bg-white/20 text-white border-white/40 font-semibold'
                : 'bg-blue-800 text-blue-200 border-blue-600'
            }`}
          >
            <Eye className="w-3.5 h-3.5" />
            <span>高亮差异字段</span>
          </button>
        </div>

        {/* Right: Zoom Controls */}
        <div className="flex items-center gap-1.5 text-xs">
          <button
            onClick={() => setZoomLevel((z) => Math.max(75, z - 15))}
            className="p-1.5 bg-blue-800 hover:bg-blue-600 rounded border border-blue-600 text-white"
            title="Zoom Out"
            aria-label="Zoom out"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <span className="w-12 text-center font-mono text-blue-100">
            {zoomLevel}%
          </span>
          <button
            onClick={() => setZoomLevel((z) => Math.min(130, z + 15))}
            className="p-1.5 bg-blue-800 hover:bg-blue-600 rounded border border-blue-600 text-white"
            title="Zoom In"
            aria-label="Zoom in"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Main Canvas Area */}
      <div
        className="w-full overflow-x-auto p-4 bg-slate-100 rounded-lg border border-slate-300 min-h-[600px]"
        style={{
          transform: `scale(${zoomLevel / 100})`,
          transformOrigin: 'top center',
          transition: 'transform 0.15s ease-out',
        }}
      >
        {viewMode === 'split' ? (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 min-w-[750px]">
            {/* Left: Old Platform Baseline */}
            <div className="space-y-2">
              <div className="flex items-center justify-between px-2 py-1 bg-emerald-50 text-emerald-900 border border-emerald-300 rounded text-xs font-semibold">
                <div className="flex items-center gap-1.5">
                  <FileCheck2 className="w-4 h-4 text-emerald-700" />
                  <span>【旧打印平台基准版】(当前生产运行正常·第三方打印回传)</span>
                </div>
                <span className="text-[10px] bg-emerald-200/80 px-2 py-0.5 rounded font-mono">
                  BASELINE (V1)
                </span>
              </div>
              <ContractPageCanvas
                pageNumber={currentPage}
                isNewPlatform={false}
                data={data}
                diffs={diffs}
                selectedDiffId={selectedDiffId}
                onSelectDiff={onSelectDiff}
                showDiffHighlights={showHighlights}
              />
            </div>

            {/* Right: New Platform Candidate (With defects) */}
            <div className="space-y-2">
              <div className="flex items-center justify-between px-2 py-1 bg-rose-50 text-rose-900 border border-rose-300 rounded text-xs font-semibold">
                <div className="flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4 text-rose-700" />
                  <span>【新外采打印平台候选版】(待修复·存在保单号/字段错误)</span>
                </div>
                <span className="text-[10px] bg-rose-200/80 px-2 py-0.5 rounded font-mono text-rose-800">
                  CANDIDATE (DEFECTS)
                </span>
              </div>
              <ContractPageCanvas
                pageNumber={currentPage}
                isNewPlatform={true}
                data={data}
                diffs={diffs}
                selectedDiffId={selectedDiffId}
                onSelectDiff={onSelectDiff}
                showDiffHighlights={showHighlights}
              />
            </div>
          </div>
        ) : (
          /* Overlay Mode */
          <div className="max-w-3xl mx-auto space-y-2">
            <div className="px-3 py-1.5 bg-indigo-50 border border-indigo-200 rounded text-xs text-indigo-900 flex justify-between items-center">
              <span className="font-semibold">
                差异热力透视模式：红色框表示新打印平台错误字段，点击可聚焦诊断
              </span>
              <span className="text-[11px] font-mono text-indigo-700">
                本页差异数: {pageDiffs.length}
              </span>
            </div>
            <div className="relative">
              <ContractPageCanvas
                pageNumber={currentPage}
                isNewPlatform={true}
                data={data}
                diffs={diffs}
                selectedDiffId={selectedDiffId}
                onSelectDiff={onSelectDiff}
                showDiffHighlights={true}
              />
            </div>
          </div>
        )}
      </div>

      {/* Selected Diff Inspector Card */}
      {selectedDiff ? (
        <div className="bg-white border-2 border-blue-600 rounded-lg p-4 shadow-lg space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-blue-100 pb-2">
            <div className="flex items-center gap-2">
              <span
                className={`text-xs px-2 py-0.5 rounded font-bold uppercase font-mono ${
                  selectedDiff.severity === 'blocker'
                    ? 'bg-rose-600 text-white'
                    : selectedDiff.severity === 'major'
                    ? 'bg-amber-600 text-white'
                    : 'bg-blue-600 text-white'
                }`}
              >
                {selectedDiff.severity}
              </span>
              <h3 className="text-sm font-bold text-slate-900">
                [{selectedDiff.id}] {selectedDiff.fieldLabel} ({selectedDiff.fieldKey})
              </h3>
            </div>
            <button
              onClick={() => onNavigateToFix(selectedDiff.id)}
              className="flex items-center gap-1.5 px-3 py-1 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded shadow-xs transition-colors"
            >
              <Wrench className="w-3.5 h-3.5" />
              <span>跳转至模板修复代码</span>
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div className="bg-slate-50 p-2.5 rounded border border-slate-200 space-y-1">
              <div className="text-slate-500 font-mono text-[11px]">
                XML源节点与真实值
              </div>
              <div className="font-mono text-slate-700 break-all text-[11px]">
                {selectedDiff.xmlXPath}
              </div>
              <div className="font-semibold text-slate-900 bg-white p-1 rounded border border-slate-200">
                {selectedDiff.xmlValue}
              </div>
            </div>

            <div className="bg-emerald-50 p-2.5 rounded border border-emerald-200 space-y-1">
              <div className="text-emerald-700 font-medium text-[11px]">
                旧打印平台基准值 (正确)
              </div>
              <div className="font-mono text-emerald-950 font-bold bg-white p-1.5 rounded border border-emerald-300">
                {selectedDiff.oldPlatformValue || '(无)'}
              </div>
            </div>

            <div className="bg-rose-50 p-2.5 rounded border border-rose-200 space-y-1">
              <div className="text-rose-700 font-medium text-[11px]">
                新打印平台生成值 (异常)
              </div>
              <div className="font-mono text-rose-950 font-bold bg-white p-1.5 rounded border border-rose-300">
                {selectedDiff.newPlatformValue || '(空白未映射)'}
              </div>
            </div>
          </div>

          <div className="text-xs space-y-1 bg-slate-50 p-3 rounded border border-slate-200">
            <p>
              <strong className="text-slate-800">根本原因分析:</strong>{' '}
              <span className="text-slate-700">{selectedDiff.rootCause}</span>
            </p>
            <p>
              <strong className="text-slate-800">业务合规影响:</strong>{' '}
              <span className="text-slate-600">{selectedDiff.impactAnalysis}</span>
            </p>
          </div>
        </div>
      ) : (
        <div className="bg-slate-50 border border-dashed border-slate-300 rounded-lg p-3 text-center text-xs text-slate-500 flex items-center justify-center gap-2">
          <Info className="w-4 h-4 text-slate-400" />
          <span>点击上方保单中任意高亮区域（如保单号、首期保费、业务员工号），即可在此查看3方比对与排障定位</span>
        </div>
      )}
    </div>
  );
};
