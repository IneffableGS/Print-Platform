import React, { useState } from 'react';
import { ContractFieldDiff } from '../types/contract';
import {
  Search,
  AlertCircle,
  AlertTriangle,
  Info,
  Download,
  Copy,
  Check,
  Wrench,
  Filter
} from 'lucide-react';

interface DiffTableProps {
  diffs: ContractFieldDiff[];
  selectedDiffId: string | null;
  onSelectDiff: (diffId: string) => void;
  onNavigateToFix: (diffId: string) => void;
}

export const DiffTable: React.FC<DiffTableProps> = ({
  diffs,
  selectedDiffId,
  onSelectDiff,
  onNavigateToFix,
}) => {
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [severityFilter, setSeverityFilter] = useState<string>('all');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const filteredDiffs = diffs.filter((diff) => {
    const matchesSearch =
      diff.fieldLabel.toLowerCase().includes(searchTerm.toLowerCase()) ||
      diff.fieldKey.toLowerCase().includes(searchTerm.toLowerCase()) ||
      diff.xmlXPath.toLowerCase().includes(searchTerm.toLowerCase()) ||
      diff.newPlatformValue.toLowerCase().includes(searchTerm.toLowerCase()) ||
      diff.oldPlatformValue.toLowerCase().includes(searchTerm.toLowerCase());

    const matchesSeverity =
      severityFilter === 'all' || diff.severity === severityFilter;

    const matchesCategory =
      categoryFilter === 'all' || diff.category === categoryFilter;

    return matchesSearch && matchesSeverity && matchesCategory;
  });

  const handleCopyXPath = (xpath: string, id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(xpath);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const exportAsCsv = () => {
    const headers = [
      '缺陷编号',
      '字段名称',
      '所在页码',
      '严重级别',
      '缺陷分类',
      'XML源路径(XPath)',
      '承保XML真实值',
      '旧平台基准值',
      '新平台错误值',
      '根本原因',
      '修复建议',
    ];

    const rows = filteredDiffs.map((d) => [
      d.id,
      `"${d.fieldLabel}"`,
      d.page,
      d.severity,
      d.category,
      `"${d.xmlXPath}"`,
      `"${d.xmlValue}"`,
      `"${d.oldPlatformValue}"`,
      `"${d.newPlatformValue}"`,
      `"${d.rootCause.replace(/"/g, '""')}"`,
      `"${d.fixRecommendation.replace(/"/g, '""')}"`,
    ]);

    const csvContent =
      'data:text/csv;charset=utf-8,\uFEFF' +
      [headers.join(','), ...rows.map((e) => e.join(','))].join('\n');

    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `新旧保单打印差异核对清单_${Date.now()}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="space-y-4">
      {/* Control bar */}
      <div className="bg-white p-4 rounded-lg border border-slate-200 shadow-xs flex flex-wrap items-center justify-between gap-3">
        {/* Search */}
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="搜索字段名、XPath、保单号、工号..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 text-xs border border-blue-200 rounded-md focus:outline-hidden focus:ring-2 focus:ring-blue-500"
          />
        </div>

        {/* Severity filter */}
        <div className="flex items-center gap-1 text-xs">
          <span className="text-slate-500 flex items-center gap-1">
            <Filter className="w-3.5 h-3.5 text-blue-600" /> 级别:
          </span>
          <button
            onClick={() => setSeverityFilter('all')}
            className={`px-2 py-1 rounded text-xs transition-colors ${
              severityFilter === 'all'
                ? 'bg-blue-600 text-white font-bold shadow-xs'
                : 'bg-blue-50 text-blue-700 hover:bg-blue-100'
            }`}
          >
            全部 ({diffs.length})
          </button>
          <button
            onClick={() => setSeverityFilter('blocker')}
            className={`px-2 py-1 rounded text-xs transition-colors ${
              severityFilter === 'blocker'
                ? 'bg-rose-600 text-white font-bold'
                : 'bg-rose-50 text-rose-700 hover:bg-rose-100'
            }`}
          >
            致命 ({diffs.filter((d) => d.severity === 'blocker').length})
          </button>
          <button
            onClick={() => setSeverityFilter('major')}
            className={`px-2 py-1 rounded text-xs transition-colors ${
              severityFilter === 'major'
                ? 'bg-amber-600 text-white font-bold'
                : 'bg-amber-50 text-amber-700 hover:bg-amber-100'
            }`}
          >
            严重 ({diffs.filter((d) => d.severity === 'major').length})
          </button>
          <button
            onClick={() => setSeverityFilter('minor')}
            className={`px-2 py-1 rounded text-xs transition-colors ${
              severityFilter === 'minor'
                ? 'bg-blue-600 text-white font-bold'
                : 'bg-blue-50 text-blue-700 hover:bg-blue-100'
            }`}
          >
            轻微 ({diffs.filter((d) => d.severity === 'minor').length})
          </button>
        </div>

        {/* Export CSV button */}
        <button
          onClick={exportAsCsv}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-md text-xs font-medium shadow-xs transition-colors"
        >
          <Download className="w-3.5 h-3.5" />
          <span>导出差异核对表 (CSV)</span>
        </button>
      </div>

      {/* Reconciliation Table */}
      <div className="bg-white rounded-lg border border-blue-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-blue-700 text-white border-b border-blue-800 text-[11px] uppercase tracking-wider font-semibold">
                <th className="py-2.5 px-3 w-20">编号 / 级别</th>
                <th className="py-2.5 px-3">字段名称及标识</th>
                <th className="py-2.5 px-2 w-14 text-center">页码</th>
                <th className="py-2.5 px-3">XML源字段 (XPath)</th>
                <th className="py-2.5 px-3 bg-emerald-800/70 text-emerald-100">
                  旧平台基准值 (正确)
                </th>
                <th className="py-2.5 px-3 bg-rose-800/70 text-rose-100">
                  新平台生成值 (异常)
                </th>
                <th className="py-2.5 px-3">根本原因及缺陷类型</th>
                <th className="py-2.5 px-3 w-28 text-center">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {filteredDiffs.map((diff) => {
                const isSelected = selectedDiffId === diff.id;
                return (
                  <tr
                    key={diff.id}
                    onClick={() => onSelectDiff(diff.id)}
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-amber-50/80 font-medium'
                        : 'hover:bg-slate-50'
                    }`}
                  >
                    <td className="py-3 px-3">
                      <div className="space-y-1">
                        <span className="font-mono font-bold text-slate-800 block text-[11px]">
                          {diff.id}
                        </span>
                        <span
                          className={`inline-block px-1.5 py-0.5 rounded text-[9px] font-bold font-mono uppercase ${
                            diff.severity === 'blocker'
                              ? 'bg-rose-100 text-rose-800 border border-rose-300'
                              : diff.severity === 'major'
                              ? 'bg-amber-100 text-amber-800 border border-amber-300'
                              : 'bg-blue-100 text-blue-800 border border-blue-300'
                          }`}
                        >
                          {diff.severity}
                        </span>
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <div className="font-bold text-slate-900">
                        {diff.fieldLabel}
                      </div>
                      <div className="font-mono text-slate-400 text-[10px]">
                        {diff.fieldKey}
                      </div>
                    </td>

                    <td className="py-3 px-2 text-center font-mono">
                      <span className="bg-slate-100 px-1.5 py-0.5 rounded border border-slate-200 text-slate-600 font-semibold text-[10px]">
                        P.{diff.page}
                      </span>
                    </td>

                    <td className="py-3 px-3">
                      <div className="flex items-center gap-1 group font-mono text-[11px] text-slate-600">
                        <span
                          className="truncate max-w-[180px]"
                          title={diff.xmlXPath}
                        >
                          {diff.xmlXPath}
                        </span>
                        <button
                          onClick={(e) =>
                            handleCopyXPath(diff.xmlXPath, diff.id, e)
                          }
                          className="p-1 hover:bg-slate-200 rounded text-slate-400 hover:text-slate-700 opacity-60 group-hover:opacity-100"
                          title="复制XPath"
                        >
                          {copiedId === diff.id ? (
                            <Check className="w-3 h-3 text-emerald-600" />
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                        </button>
                      </div>
                    </td>

                    <td className="py-3 px-3 bg-emerald-50/50">
                      <div className="font-mono font-bold text-emerald-950">
                        {diff.oldPlatformValue || '(无)'}
                      </div>
                    </td>

                    <td className="py-3 px-3 bg-rose-50/50">
                      <div className="font-mono font-bold text-rose-700">
                        {diff.newPlatformValue || (
                          <span className="italic text-rose-400">
                            [空白未映射]
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <p className="text-[11px] text-slate-600 line-clamp-2">
                        {diff.rootCause}
                      </p>
                      <span className="inline-block mt-0.5 text-[9px] font-mono px-1.5 py-0.2 bg-slate-100 text-slate-600 rounded">
                        {diff.category}
                      </span>
                    </td>

                    <td className="py-3 px-3 text-center">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onNavigateToFix(diff.id);
                        }}
                        className="flex items-center justify-center gap-1 w-full px-2 py-1 bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 rounded text-[11px] font-medium transition-colors"
                      >
                        <Wrench className="w-3 h-3" />
                        <span>查看修复</span>
                      </button>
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
