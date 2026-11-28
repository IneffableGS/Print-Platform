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
  Copy,
  Check,
  Eye,
} from 'lucide-react';

interface ContractViewerProps {
  data: ParsedXmlDataset;
  diffs: ContractFieldDiff[];
  selectedDiffId: string | null;
  onSelectDiff: (diffId: string) => void;
}

export const ContractViewer: React.FC<ContractViewerProps> = ({
  data,
  diffs,
  selectedDiffId,
  onSelectDiff,
}) => {
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [viewMode, setViewMode] = useState<'split' | 'overlay'>('split');
  const [zoomLevel, setZoomLevel] = useState<number>(100);
  const [showHighlights, setShowHighlights] = useState<boolean>(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const pageDiffs = diffs.filter((d) => d.page === currentPage);

  const handleCopy = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="space-y-4">
      {/* Viewer Toolbar */}
      <div className="bg-surface-0 rounded-none p-3 sm:p-4 shadow-sm flex flex-wrap items-center justify-between gap-3 border border-border-subtle">
        {/* Left: Page Navigator */}
        <div className="flex items-center gap-2">
          <span className="text-xs text-ink-500 font-medium">保单页码:</span>
          <div className="flex items-center bg-surface-2 rounded-[3px] border border-border-subtle p-0.5">
            <button
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="p-1.5 hover:bg-brand-50 disabled:opacity-30 rounded-[2px] text-ink-700 transition-colors"
              aria-label="Previous Page"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            {[1, 2, 3, 4].map((page) => (
              <button
                key={page}
                onClick={() => setCurrentPage(page)}
                className={`px-2.5 py-1 text-xs font-medium rounded-[2px] transition-colors ${
                  currentPage === page
                    ? 'wb-chip-active font-bold shadow-xs'
                    : 'text-ink-700 hover:bg-brand-50'
                }`}
              >
                第{page}页
                {diffs.some((d) => d.page === page) && (
                  <span
                    className={`ml-1 px-1 py-0.2 rounded-[2px] text-[9px] ${
                      currentPage === page
                        ? 'bg-danger text-white'
                        : 'bg-danger text-white'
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
              className="p-1.5 hover:bg-brand-50 disabled:opacity-30 rounded-[2px] text-ink-700 transition-colors"
              aria-label="Next Page"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Center: View Mode & Highlights */}
        <div className="flex items-center gap-2">
          <div className="flex items-center bg-surface-2 rounded-[3px] border border-border-subtle p-0.5 text-xs">
            <button
              onClick={() => setViewMode('split')}
              className={`flex items-center gap-1.5 px-3 py-1 rounded-md transition-colors ${
                viewMode === 'split'
                  ? 'wb-chip-active font-semibold'
                  : 'text-ink-600 hover:bg-brand-50 hover:text-brand-800'
              }`}
            >
              <Columns2 className="w-3.5 h-3.5" />
              <span>左右双屏对比 (Split)</span>
            </button>
            <button
              onClick={() => setViewMode('overlay')}
              className={`flex items-center gap-1.5 px-3 py-1 rounded-md transition-colors ${
                viewMode === 'overlay'
                  ? 'wb-chip-active font-semibold'
                  : 'text-ink-600 hover:bg-brand-50 hover:text-brand-800'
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
                ? 'bg-brand-50 text-brand-800 border-brand-200 font-semibold'
                : 'bg-surface-0 text-ink-500 border-border-subtle hover:bg-surface-2'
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
            className="p-1.5 bg-surface-0 hover:bg-brand-50 rounded-md border border-border-subtle text-ink-700"
            title="Zoom Out"
            aria-label="Zoom out"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <span className="w-12 text-center font-mono text-ink-700">
            {zoomLevel}%
          </span>
          <button
            onClick={() => setZoomLevel((z) => Math.min(130, z + 15))}
            className="p-1.5 bg-surface-0 hover:bg-brand-50 rounded-md border border-border-subtle text-ink-700"
            title="Zoom In"
            aria-label="Zoom in"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Main Canvas Area */}
      <div
        className="w-full overflow-x-auto p-4 bg-surface-2 rounded-none border border-border-subtle min-h-[600px]"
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
              <div className="flex items-center justify-between px-2 py-1 bg-success-soft text-success border border-success-line rounded text-xs font-semibold">
                <div className="flex items-center gap-1.5">
                  <FileCheck2 className="w-4 h-4 text-success" />
                  <span>【打印服务商基准版】(当前生产运行正常·第三方打印回传)</span>
                </div>
                <span className="text-[10px] bg-success-line px-2 py-0.5 rounded font-mono">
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
              <div className="flex items-center justify-between px-2 py-1 bg-danger-soft text-danger border border-danger-line rounded text-xs font-semibold">
                <div className="flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4 text-danger" />
                  <span>【新外采打印平台候选版】(待修复·存在保单号/字段错误)</span>
                </div>
                <span className="text-[10px] bg-danger-line px-2 py-0.5 rounded font-mono text-danger">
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
            <div className="px-3 py-1.5 bg-brand-50 border border-brand-100 rounded-none text-xs text-brand-900 flex justify-between items-center">
              <span className="font-semibold">
                差异热力透视模式：红色框表示打印平台错误字段，点击可聚焦诊断
              </span>
              <span className="text-[11px] font-mono text-brand-700">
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
    </div>
  );
};
