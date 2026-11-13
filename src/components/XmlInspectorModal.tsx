import React, { useState } from 'react';
import { SAMPLE_XML_RAW } from '../data/sampleXml';
import { X, Search, Copy, Check, FileCode } from 'lucide-react';

interface XmlInspectorModalProps {
  isOpen: boolean;
  onClose: () => void;
  highlightKeyword?: string;
  xmlContent?: string;
  fileName?: string;
}

export const XmlInspectorModal: React.FC<XmlInspectorModalProps> = ({
  isOpen,
  onClose,
  highlightKeyword = '',
  xmlContent = SAMPLE_XML_RAW,
  fileName = '/public/assets/aistudio/2026155082668088___faker_-____2fc388cc.xml',
}) => {
  const [searchTerm, setSearchTerm] = useState<string>(highlightKeyword);
  const [copied, setCopied] = useState<boolean>(false);

  if (!isOpen) return null;

  const handleCopy = () => {
    navigator.clipboard.writeText(xmlContent);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const xmlLines = xmlContent.split('\n');

  return (
    <div className="fixed inset-0 z-50 bg-blue-950/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white border border-blue-200 text-slate-800 rounded-xl shadow-2xl w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3.5 bg-blue-700 border-b border-blue-800 text-white">
          <div className="flex items-center gap-2">
            <FileCode className="w-5 h-5 text-blue-100" />
            <div>
              <h3 className="text-sm font-bold text-white">
                承保中心原始XML数据源浏览器 (Ground Truth)
              </h3>
              <p className="text-[11px] text-blue-100 font-mono">
                文件: {fileName}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleCopy}
              className="flex items-center gap-1.5 px-3 py-1 bg-white hover:bg-blue-50 text-blue-700 font-semibold rounded text-xs transition-colors"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-600" />
                  <span className="text-emerald-700">已复制XML全文</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>复制XML全文</span>
                </>
              )}
            </button>
            <button
              onClick={onClose}
              className="p-1.5 hover:bg-blue-600 rounded text-blue-100 hover:text-white transition-colors"
              aria-label="Close"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Search bar */}
        <div className="px-5 py-2.5 bg-blue-50/70 border-b border-blue-200 flex items-center gap-3">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-blue-500 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="在XML中搜索节点名或数值 (例如: ContNo, 2026155082668088, Content1, Prem)..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-xs bg-white border border-blue-200 rounded-md text-slate-800 placeholder-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500"
            />
          </div>
          {searchTerm && (
            <button
              onClick={() => setSearchTerm('')}
              className="text-xs text-blue-700 hover:text-blue-900 font-medium"
            >
              清空
            </button>
          )}
        </div>

        {/* Content Lines */}
        <div className="flex-1 overflow-y-auto p-4 font-mono text-xs leading-relaxed bg-white">
          <div className="space-y-0.5">
            {xmlLines.map((line, idx) => {
              const isMatch =
                searchTerm.trim() !== '' &&
                line.toLowerCase().includes(searchTerm.toLowerCase());

              return (
                <div
                  key={idx}
                  className={`flex items-start px-2 py-0.5 rounded transition-colors ${
                    isMatch
                      ? 'bg-blue-100 text-blue-950 border-l-2 border-blue-600 font-bold'
                      : 'hover:bg-blue-50/50 text-slate-700'
                  }`}
                >
                  <span className="w-10 shrink-0 text-right pr-3 select-none text-slate-400 text-[10px]">
                    {idx + 1}
                  </span>
                  <span className="whitespace-pre-wrap break-all">{line}</span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-2.5 bg-blue-50 border-t border-blue-200 text-[11px] text-blue-700 flex justify-between">
          <span>编码格式: GB2312 / XML 1.0</span>
          <span>根节点: &lt;DATASET&gt; | 模板: SinglePersonMelon.vts</span>
        </div>
      </div>
    </div>
  );
};
