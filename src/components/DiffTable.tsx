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
      '打印服务商基准值',
      '打印平台错误值',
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
    link.setAttribute('download', `打印服务商与打印平台差异核对清单_${Date.now()}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="space-y-4">
      {/* Control bar */}
      <div className="wb-card p-4 rounded-none flex flex-wrap items-center justify-between gap-3">
        {/* Search */}
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-ink-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="搜索字段名、XPath、保单号、工号..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="wb-input w-full pl-9 pr-3 py-1.5"
          />
        </div>

        {/* Severity filter */}
        <div className="flex items-center gap-1 text-xs">
          <span className="text-ink-500 flex items-center gap-1">
            <Filter className="w-3.5 h-3.5 text-brand-600" /> 级别:
          </span>
          <button
            onClick={() => setSeverityFilter('all')}
            className={`wb-chip px-2 py-1 text-xs ${
              severityFilter === 'all' ? 'wb-chip-active' : ''
            }`}
          >
            全部 ({diffs.length})
          </button>
          <button
            onClick={() => setSeverityFilter('blocker')}
            className={`px-2 py-1 rounded-[3px] text-xs transition-colors border ${
              severityFilter === 'blocker'
                ? 'bg-danger text-white font-bold border-danger'
                : 'bg-danger-soft text-danger border-danger/20 hover:bg-danger-soft'
            }`}
          >
            致命 ({diffs.filter((d) => d.severity === 'blocker').length})
          </button>
          <button
            onClick={() => setSeverityFilter('major')}
            className={`px-2 py-1 rounded-[3px] text-xs transition-colors border ${
              severityFilter === 'major'
                ? 'bg-warning text-white font-bold border-warning'
                : 'bg-warning-soft text-warning border-warning/20 hover:bg-warning-soft'
            }`}
          >
            严重 ({diffs.filter((d) => d.severity === 'major').length})
          </button>
          <button
            onClick={() => setSeverityFilter('minor')}
            className={`wb-chip px-2 py-1 text-xs ${
              severityFilter === 'minor' ? 'wb-chip-active' : ''
            }`}
          >
            轻微 ({diffs.filter((d) => d.severity === 'minor').length})
          </button>
        </div>

        {/* Export CSV button */}
        <button
          onClick={exportAsCsv}
          className="wb-btn-primary gap-1.5"
        >
          <Download className="w-3.5 h-3.5" />
          <span>导出差异核对表 (CSV)</span>
        </button>
      </div>

      {/* Reconciliation Table */}
      <div className="wb-card rounded-none overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="text-ink-600 border-b border-border-strong text-[12px] font-medium">
                <th className="py-2.5 px-3 w-20">编号 / 级别</th>
                <th className="py-2.5 px-3">字段名称及标识</th>
                <th className="py-2.5 px-2 w-14 text-center">页码</th>
                <th className="py-2.5 px-3">XML源字段 (XPath)</th>
                <th className="py-2.5 px-3 text-success">
                  打印服务商基准值 (正确)
                </th>
                <th className="py-2.5 px-3 text-danger">
                  打印平台生成值 (异常)
                </th>
                <th className="py-2.5 px-3">根本原因及缺陷类型</th>
                <th className="py-2.5 px-3 w-28 text-center">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {filteredDiffs.map((diff) => {
                const isSelected = selectedDiffId === diff.id;
                return (
                  <tr
                    key={diff.id}
                    onClick={() => onSelectDiff(diff.id)}
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-brand-50 font-medium'
                        : 'hover:bg-surface-2/60'
                    }`}
                  >
                    <td className="py-3 px-3">
                      <div className="space-y-1">
                        <span className="font-mono font-bold text-ink-900 block text-[11px]">
                          {diff.id}
                        </span>
                        <span
                          className={`inline-block px-1.5 py-0.5 rounded text-[9px] font-bold font-mono uppercase ${
                            diff.severity === 'blocker'
                              ? 'bg-danger-soft text-danger border border-danger-line'
                              : diff.severity === 'major'
                              ? 'bg-warning-soft text-warning border border-warning-line'
                              : 'wb-badge wb-badge-brand'
                          }`}
                        >
                          {diff.severity}
                        </span>
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <div className="font-bold text-ink-900">
                        {diff.fieldLabel}
                      </div>
                      <div className="font-mono text-ink-400 text-[10px]">
                        {diff.fieldKey}
                      </div>
                    </td>

                    <td className="py-3 px-2 text-center font-mono">
                      <span className="wb-badge font-semibold text-[10px] font-mono">
                        P.{diff.page}
                      </span>
                    </td>

                    <td className="py-3 px-3">
                      <div className="flex items-center gap-1 group font-mono text-[11px] text-ink-700">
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
                          className="p-1 hover:bg-surface-3 rounded text-ink-400 hover:text-ink-700 opacity-60 group-hover:opacity-100"
                          title="复制XPath"
                        >
                          {copiedId === diff.id ? (
                            <Check className="w-3 h-3 text-success" />
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                        </button>
                      </div>
                    </td>

                    <td className="py-3 px-3 bg-success-soft">
                      <div className="font-mono font-bold text-success">
                        {diff.oldPlatformValue || '(无)'}
                      </div>
                    </td>

                    <td className="py-3 px-3 bg-danger-soft">
                      <div className="font-mono font-bold text-danger">
                        {diff.newPlatformValue || (
                          <span className="italic text-danger">
                            [空白未映射]
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <p className="text-[11px] text-ink-700 line-clamp-2">
                        {diff.rootCause}
                      </p>
                      <span className="wb-badge inline-block mt-0.5 text-[9px] font-mono">
                        {diff.category}
                      </span>
                    </td>

                    <td className="py-3 px-3 text-center">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onNavigateToFix(diff.id);
                        }}
                        className="wb-btn-secondary w-full gap-1 text-[11px] font-medium"
                      >
                        <Wrench className="w-3 h-3" />
                        <span>查看偏差</span>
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
