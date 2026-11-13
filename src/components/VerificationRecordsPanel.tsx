import React, { useMemo, useState } from 'react';
import {
  DomesticVisionProviderInfo,
  ThreeWayStatus,
  VerificationMode,
  VerificationRecord,
  VerificationVerdict,
} from '../types/contract';
import {
  BookmarkCheck,
  CheckCircle2,
  Clock,
  Download,
  FileCheck2,
  Loader2,
  Plus,
  Search,
  Trash2,
  XCircle,
  Edit3,
  Cpu,
  AlertTriangle,
} from 'lucide-react';

interface VerificationRecordsPanelProps {
  records: VerificationRecord[];
  loading: boolean;
  error: string | null;
  saving: boolean;
  saveFormOpen: boolean;
  onToggleSaveForm: (open: boolean) => void;
  currentSnapshotPreview: {
    policyNo: string;
    prtNo: string;
    productName: string;
    applicantName: string;
    mode: VerificationMode;
    xmlFileName: string;
    oldPdfFileName: string;
    oldPdfPageCount: number;
    newPdfFileName: string;
    newPdfPageCount: number;
    suggestedVerdict: VerificationVerdict;
    stats: VerificationRecord['stats'];
    visionModelsUsed: string[];
  };
  visionProviders: DomesticVisionProviderInfo[];
  onCreateRecord: (input: {
    verdict: VerificationVerdict;
    reviewer: string;
    notes: string;
  }) => Promise<void>;
  onUpdateRecord: (
    id: string,
    patch: {
      verdict?: VerificationVerdict;
      reviewer?: string;
      notes?: string;
    }
  ) => Promise<void>;
  onDeleteRecord: (id: string) => Promise<void>;
  onRefresh: () => void;
}

function getModeLabel(mode: VerificationMode): {
  label: string;
  className: string;
} {
  switch (mode) {
    case 'THREE_WAY_REAL':
      return {
        label: '三方全量对比',
        className: 'bg-blue-100 text-blue-800 border-blue-200',
      };
    case 'OLD_PDF_ONLY':
      return {
        label: '仅旧PDF × XML',
        className: 'bg-sky-100 text-sky-800 border-sky-200',
      };
    case 'NEW_PDF_ONLY':
      return {
        label: '仅新PDF × XML',
        className: 'bg-sky-100 text-sky-800 border-sky-200',
      };
    default:
      return {
        label: '演示基线核对',
        className: 'bg-slate-100 text-slate-700 border-slate-200',
      };
  }
}

function getVerdictBadge(verdict: VerificationVerdict) {
  if (verdict === 'PASS') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 border border-emerald-200 text-[11px] font-bold">
        <CheckCircle2 className="w-3 h-3" />
        校验通过 (PASS)
      </span>
    );
  }
  if (verdict === 'FAIL') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-100 text-rose-800 border border-rose-200 text-[11px] font-bold">
        <XCircle className="w-3 h-3" />
        存在差异 (FAIL)
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-200 text-[11px] font-bold">
      <Clock className="w-3 h-3" />
      待复测 (PENDING)
    </span>
  );
}

function renderStatusLabel(status: ThreeWayStatus): {
  text: string;
  cls: string;
} {
  switch (status) {
    case 'MATCH':
      return { text: '三方一致', cls: 'bg-emerald-100 text-emerald-800' };
    case 'OLD_MATCH_XML_ONLY':
      return {
        text: '旧PDF与XML一致 (待传新PDF)',
        cls: 'bg-sky-100 text-sky-800',
      };
    case 'NEW_MATCH_XML_ONLY':
      return {
        text: '新PDF与XML一致 (待传旧PDF)',
        cls: 'bg-sky-100 text-sky-800',
      };
    case 'NEW_PLATFORM_ERR':
      return { text: '新平台差异/错误', cls: 'bg-rose-100 text-rose-800' };
    case 'OLD_PLATFORM_DIFF':
      return { text: '旧PDF与XML差异', cls: 'bg-amber-100 text-amber-800' };
    case 'XML_ONLY':
      return { text: '仅XML', cls: 'bg-slate-100 text-slate-700' };
    default:
      return { text: '双向均不符', cls: 'bg-rose-100 text-rose-800' };
  }
}

export const VerificationRecordsPanel: React.FC<VerificationRecordsPanelProps> = ({
  records,
  loading,
  error,
  saving,
  saveFormOpen,
  onToggleSaveForm,
  currentSnapshotPreview,
  visionProviders,
  onCreateRecord,
  onUpdateRecord,
  onDeleteRecord,
  onRefresh,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [verdictFilter, setVerdictFilter] = useState<string>('ALL');
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Create form local state
  const [newVerdict, setNewVerdict] = useState<VerificationVerdict>(
    currentSnapshotPreview.suggestedVerdict
  );
  const [newReviewer, setNewReviewer] = useState<string>('保单质检工程师');
  const [newNotes, setNewNotes] = useState<string>('');

  // Edit detail local state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editVerdict, setEditVerdict] =
    useState<VerificationVerdict>('PENDING_RETEST');
  const [editReviewer, setEditReviewer] = useState<string>('');
  const [editNotes, setEditNotes] = useState<string>('');
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const filteredRecords = useMemo(() => {
    return records.filter((rec) => {
      if (verdictFilter !== 'ALL' && rec.verdict !== verdictFilter) return false;
      if (searchQuery.trim() !== '') {
        const needle = searchQuery.trim().toLowerCase();
        const hay = [
          rec.id,
          rec.policyNo,
          rec.prtNo,
          rec.productName,
          rec.applicantName,
          rec.xmlFileName,
          rec.oldPdfFileName,
          rec.newPdfFileName,
          rec.reviewer,
          rec.notes,
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
  }, [records, verdictFilter, searchQuery]);

  const selectedRecord = useMemo(
    () =>
      filteredRecords.find((r) => r.id === selectedId) ||
      filteredRecords[0] ||
      null,
    [filteredRecords, selectedId]
  );

  const counts = useMemo(() => {
    return {
      total: records.length,
      pass: records.filter((r) => r.verdict === 'PASS').length,
      fail: records.filter((r) => r.verdict === 'FAIL').length,
      pending: records.filter((r) => r.verdict === 'PENDING_RETEST').length,
    };
  }, [records]);

  const handleOpenCreateForm = () => {
    setNewVerdict(currentSnapshotPreview.suggestedVerdict);
    onToggleSaveForm(true);
  };

  const handleSubmitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    await onCreateRecord({
      verdict: newVerdict,
      reviewer: newReviewer.trim() || '保单质检工程师',
      notes: newNotes.trim(),
    });
    setNewNotes('');
    onToggleSaveForm(false);
  };

  const startEditing = (rec: VerificationRecord) => {
    setEditingId(rec.id);
    setEditVerdict(rec.verdict);
    setEditReviewer(rec.reviewer);
    setEditNotes(rec.notes);
  };

  const handleSaveEdit = async (id: string) => {
    await onUpdateRecord(id, {
      verdict: editVerdict,
      reviewer: editReviewer,
      notes: editNotes,
    });
    setEditingId(null);
  };

  const handleDelete = async (id: string) => {
    setDeletingId(id);
    try {
      await onDeleteRecord(id);
      if (selectedId === id) setSelectedId(null);
    } finally {
      setDeletingId(null);
    }
  };

  const exportRecordMarkdown = (rec: VerificationRecord) => {
    const modeInfo = getModeLabel(rec.mode);
    const lines = [
      `# 电子保单对比验证归档记录 (${rec.id})`,
      '',
      `- **验证时间**: ${new Date(rec.createdAt).toLocaleString('zh-CN')}`,
      `- **保单号**: ${rec.policyNo} | **印刷号**: ${rec.prtNo || '-'}`,
      `- **险种名称**: ${rec.productName || '-'} | **投保人**: ${rec.applicantName || '-'}`,
      `- **比对模式**: ${modeInfo.label}`,
      `- **最终结论**: ${rec.verdict} | **审核人**: ${rec.reviewer}`,
      `- **XML 文件**: ${rec.xmlFileName}`,
      `- **旧平台 PDF**: ${rec.oldPdfFileName || '(未上传)'} (${rec.oldPdfPageCount} 页)`,
      `- **新平台 PDF**: ${rec.newPdfFileName || '(未上传)'} (${rec.newPdfPageCount} 页)`,
      `- **视觉大模型**: ${rec.visionModelsUsed.join(' / ') || '纯矢量解析 (未调用视觉OCR)'}`,
      `- **审核备注**: ${rec.notes || '无'}`,
      '',
      '## 核心字段快照',
      '| 字段名 | XML 值 | 旧PDF值 | 新PDF值 | 比对结论 | 说明 |',
      '| --- | --- | --- | --- | --- | --- |',
      ...rec.checksSnapshot.map(
        (c) =>
          `| ${c.fieldLabel} | ${c.xmlValue || '-'} | ${c.oldPdfValue || '-'} | ${c.newPdfValue || '-'} | ${renderStatusLabel(c.status).text} | ${c.note} |`
      ),
    ];

    const blob = new Blob([lines.join('\n')], {
      type: 'text/markdown;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `验证记录_${rec.policyNo}_${rec.id}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  const armedVisionCount = visionProviders.filter((p) => p.configured).length;

  return (
    <div className="space-y-4">
      {/* Header & KPI Cards */}
      <div className="bg-white rounded-lg border border-blue-200 p-4 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-blue-950 flex items-center gap-2">
              <BookmarkCheck className="w-5 h-5 text-blue-600" />
              <span>三方对比验证记录台账（前后端持久化归档）</span>
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              每次上传 XML、旧平台 PDF、新平台 PDF 完成核对与国产多模态视觉识别后，可将完整字段快照、差异明细与验收结论持久保存至后端台账，支持复测状态流转与报告导出。
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              className="px-3 py-1.5 rounded-md border border-blue-200 bg-blue-50 hover:bg-blue-100 text-blue-700 text-xs font-medium"
            >
              刷新台账
            </button>
            <button
              type="button"
              onClick={handleOpenCreateForm}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold shadow-xs transition-colors"
            >
              <Plus className="w-4 h-4" />
              <span>保存当前对比为验证记录</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="p-3 rounded-lg bg-blue-50/70 border border-blue-200">
            <div className="text-slate-500">累计验证记录</div>
            <div className="text-xl font-bold font-mono text-blue-900 mt-0.5">
              {counts.total} 条
            </div>
          </div>
          <div className="p-3 rounded-lg bg-emerald-50/70 border border-emerald-200">
            <div className="text-emerald-700">校验通过 (PASS)</div>
            <div className="text-xl font-bold font-mono text-emerald-800 mt-0.5">
              {counts.pass} 条
            </div>
          </div>
          <div className="p-3 rounded-lg bg-rose-50/70 border border-rose-200">
            <div className="text-rose-700">检出缺陷 (FAIL)</div>
            <div className="text-xl font-bold font-mono text-rose-800 mt-0.5">
              {counts.fail} 条
            </div>
          </div>
          <div className="p-3 rounded-lg bg-amber-50/70 border border-amber-200">
            <div className="text-amber-700">待复测 / 单边预核对</div>
            <div className="text-xl font-bold font-mono text-amber-800 mt-0.5">
              {counts.pending} 条
            </div>
          </div>
        </div>
      </div>

      {/* Save Current Comparison Form Drawer */}
      {saveFormOpen && (
        <form
          onSubmit={handleSubmitCreate}
          className="bg-blue-50/60 border-2 border-blue-400 rounded-lg p-4 shadow-sm space-y-3 text-xs"
        >
          <div className="flex items-center justify-between">
            <div className="font-bold text-blue-950 flex items-center gap-2 text-sm">
              <FileCheck2 className="w-4 h-4 text-blue-600" />
              <span>归档当前合同对比快照</span>
            </div>
            <span
              className={`px-2 py-0.5 rounded border text-[11px] font-bold ${
                getModeLabel(currentSnapshotPreview.mode).className
              }`}
            >
              {getModeLabel(currentSnapshotPreview.mode).label}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 bg-white p-3 rounded border border-blue-200">
            <div>
              <span className="text-slate-400 block text-[11px]">保单号 / 投保人</span>
              <span className="font-mono font-bold text-slate-900">
                {currentSnapshotPreview.policyNo}
              </span>{' '}
              <span className="text-slate-600">
                ({currentSnapshotPreview.applicantName || '-'})
              </span>
            </div>
            <div>
              <span className="text-slate-400 block text-[11px]">输入样本覆盖情况</span>
              <span className="text-slate-800">
                XML: {currentSnapshotPreview.xmlFileName} | 旧PDF:{' '}
                {currentSnapshotPreview.oldPdfFileName
                  ? `${currentSnapshotPreview.oldPdfPageCount}P`
                  : '未上传'}{' '}
                | 新PDF:{' '}
                {currentSnapshotPreview.newPdfFileName
                  ? `${currentSnapshotPreview.newPdfPageCount}P`
                  : '未上传'}
              </span>
            </div>
            <div>
              <span className="text-slate-400 block text-[11px]">核心字段核对统计</span>
              <span className="font-mono">
                共 {currentSnapshotPreview.stats.totalChecks} 项 · 一致{' '}
                <strong className="text-emerald-700">
                  {currentSnapshotPreview.stats.matchedCount}
                </strong>{' '}
                · 差异{' '}
                <strong className="text-rose-700">
                  {currentSnapshotPreview.stats.diffCount}
                </strong>
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block font-bold text-slate-700 mb-1">
                验收结论判定
              </label>
              <select
                value={newVerdict}
                onChange={(e) =>
                  setNewVerdict(e.target.value as VerificationVerdict)
                }
                className="w-full px-2.5 py-1.5 rounded border border-blue-300 bg-white text-slate-900 font-medium"
              >
                <option value="PASS">校验通过 (PASS)</option>
                <option value="FAIL">存在差异 / 退回模板组修复 (FAIL)</option>
                <option value="PENDING_RETEST">
                  单边预核对 / 待上传对侧PDF复测 (PENDING_RETEST)
                </option>
              </select>
            </div>

            <div>
              <label className="block font-bold text-slate-700 mb-1">
                审核 / 验证工程师
              </label>
              <input
                type="text"
                value={newReviewer}
                onChange={(e) => setNewReviewer(e.target.value)}
                placeholder="输入姓名或工号"
                className="w-full px-2.5 py-1.5 rounded border border-blue-300 bg-white text-slate-900"
              />
            </div>

            <div>
              <label className="block font-bold text-slate-700 mb-1">
                国产视觉模型参与情况
              </label>
              <div className="px-2.5 py-1.5 rounded border border-slate-200 bg-white text-slate-700 truncate font-mono text-[11px]">
                {currentSnapshotPreview.visionModelsUsed.length > 0
                  ? currentSnapshotPreview.visionModelsUsed.join(', ')
                  : `矢量解析 (${armedVisionCount} 级国产视觉模型待命)`}
              </div>
            </div>
          </div>

          <div>
            <label className="block font-bold text-slate-700 mb-1">
              排障记录 / 备注说明
            </label>
            <textarea
              rows={2}
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="例如：首轮回归验证，已核实旧平台 46 页合同 13 个核心字段与 XML 一致，待新平台修复 XPath 后上传新 PDF 复测..."
              className="w-full px-2.5 py-1.5 rounded border border-blue-300 bg-white text-slate-900"
            />
          </div>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => onToggleSaveForm(false)}
              className="px-3 py-1.5 rounded border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 font-medium"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white font-bold shadow-xs"
            >
              {saving ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <BookmarkCheck className="w-3.5 h-3.5" />
              )}
              <span>确认保存到后端台账</span>
            </button>
          </div>
        </form>
      )}

      {error && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-md bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Filter Bar */}
      <div className="bg-white rounded-lg border border-blue-200 p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="按记录编号、保单号、文件名、审核人或备注检索..."
            className="w-full pl-8 pr-3 py-1.5 rounded border border-slate-300 focus:outline-hidden focus:border-blue-500"
          />
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          {[
            { id: 'ALL', label: '全部记录' },
            { id: 'PASS', label: '校验通过' },
            { id: 'FAIL', label: '存在差异' },
            { id: 'PENDING_RETEST', label: '待复测' },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setVerdictFilter(opt.id)}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                verdictFilter === opt.id
                  ? 'bg-blue-600 text-white font-bold'
                  : 'bg-blue-50 text-blue-800 hover:bg-blue-100'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Main Master-Detail Area */}
      {loading ? (
        <div className="bg-white rounded-lg border border-blue-200 p-10 text-center text-xs text-slate-500 flex items-center justify-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
          <span>正在从后端持久化台账加载验证记录...</span>
        </div>
      ) : filteredRecords.length === 0 ? (
        <div className="bg-white rounded-lg border border-dashed border-blue-300 p-10 text-center space-y-2">
          <BookmarkCheck className="w-9 h-9 text-blue-300 mx-auto" />
          <div className="text-sm font-bold text-blue-950">
            暂无符合条件的对比验证记录
          </div>
          <p className="text-xs text-slate-500">
            点击右上角「保存当前对比为验证记录」，即可将当前 XML × 旧平台PDF × 新平台PDF 的核对快照、字段差异和审核结论保存到后端台账。
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Left: Records Table List */}
          <div className="lg:col-span-5 bg-white rounded-lg border border-blue-200 shadow-xs overflow-hidden">
            <div className="px-3.5 py-2.5 bg-blue-700 text-white text-xs font-bold flex items-center justify-between">
              <span>验证台账列表 ({filteredRecords.length})</span>
              <span className="text-[11px] font-normal text-blue-100">
                点击任意记录查看完整字段快照
              </span>
            </div>
            <div className="divide-y divide-slate-200 max-h-[600px] overflow-y-auto">
              {filteredRecords.map((rec) => {
                const isSelected = selectedRecord?.id === rec.id;
                const modeBadge = getModeLabel(rec.mode);
                return (
                  <div
                    key={rec.id}
                    onClick={() => setSelectedId(rec.id)}
                    className={`p-3 cursor-pointer transition-colors space-y-1.5 ${
                      isSelected
                        ? 'bg-blue-50 border-l-4 border-l-blue-600'
                        : 'hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-bold text-blue-900">
                        {rec.id}
                      </span>
                      {getVerdictBadge(rec.verdict)}
                    </div>

                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-bold text-slate-900 truncate">
                        保单 {rec.policyNo}
                      </span>
                      <span
                        className={`px-1.5 py-0.5 rounded border text-[10px] font-bold shrink-0 ${modeBadge.className}`}
                      >
                        {modeBadge.label}
                      </span>
                    </div>

                    <div className="text-[11px] text-slate-600 truncate">
                      {rec.productName || '保单合同'} · 投保人:{' '}
                      {rec.applicantName || '-'}
                    </div>

                    <div className="flex items-center justify-between text-[11px] text-slate-500 pt-1">
                      <span className="font-mono">
                        一致{' '}
                        <strong className="text-emerald-700">
                          {rec.stats.matchedCount}
                        </strong>{' '}
                        / 差异{' '}
                        <strong className="text-rose-700">
                          {rec.stats.diffCount}
                        </strong>
                      </span>
                      <span>
                        {rec.reviewer} ·{' '}
                        {new Date(rec.createdAt).toLocaleString('zh-CN', {
                          month: '2-digit',
                          day: '2-digit',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: Selected Record Detail */}
          {selectedRecord && (
            <div className="lg:col-span-7 bg-white rounded-lg border border-blue-200 shadow-xs overflow-hidden flex flex-col">
              <div className="px-4 py-3 bg-blue-50 border-b border-blue-200 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-sm font-bold text-blue-950">
                      {selectedRecord.id}
                    </span>
                    {getVerdictBadge(selectedRecord.verdict)}
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                        getModeLabel(selectedRecord.mode).className
                      }`}
                    >
                      {getModeLabel(selectedRecord.mode).label}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5 font-mono">
                    创建: {new Date(selectedRecord.createdAt).toLocaleString('zh-CN')} · 更新:{' '}
                    {new Date(selectedRecord.updatedAt).toLocaleString('zh-CN')}
                  </div>
                </div>

                <div className="flex items-center gap-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => exportRecordMarkdown(selectedRecord)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-blue-200 bg-white hover:bg-blue-50 text-blue-700 font-medium"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>导出记录</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => startEditing(selectedRecord)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-blue-200 bg-white hover:bg-blue-50 text-blue-700 font-medium"
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                    <span>更新结论</span>
                  </button>
                  <button
                    type="button"
                    disabled={deletingId === selectedRecord.id}
                    onClick={() => handleDelete(selectedRecord.id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-rose-200 bg-white hover:bg-rose-50 text-rose-700 font-medium"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>删除</span>
                  </button>
                </div>
              </div>

              <div className="p-4 space-y-4 text-xs">
                {/* Inline edit form */}
                {editingId === selectedRecord.id && (
                  <div className="p-3 rounded-lg bg-blue-50/80 border border-blue-300 space-y-2.5">
                    <div className="font-bold text-blue-950">
                      编辑审核结论与备注
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <select
                        value={editVerdict}
                        onChange={(e) =>
                          setEditVerdict(e.target.value as VerificationVerdict)
                        }
                        className="px-2 py-1.5 rounded border border-blue-300 bg-white"
                      >
                        <option value="PASS">PASS (校验通过)</option>
                        <option value="FAIL">FAIL (存在差异)</option>
                        <option value="PENDING_RETEST">
                          PENDING_RETEST (待复测)
                        </option>
                      </select>
                      <input
                        type="text"
                        value={editReviewer}
                        onChange={(e) => setEditReviewer(e.target.value)}
                        placeholder="审核人"
                        className="px-2 py-1.5 rounded border border-blue-300 bg-white"
                      />
                    </div>
                    <textarea
                      rows={2}
                      value={editNotes}
                      onChange={(e) => setEditNotes(e.target.value)}
                      className="w-full px-2 py-1.5 rounded border border-blue-300 bg-white"
                      placeholder="审核备注..."
                    />
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="px-3 py-1 rounded border border-slate-300 bg-white text-slate-700"
                      >
                        取消
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSaveEdit(selectedRecord.id)}
                        className="px-3 py-1 rounded bg-blue-600 text-white font-bold"
                      >
                        保存更新
                      </button>
                    </div>
                  </div>
                )}

                {/* Record metadata */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 bg-slate-50 p-3 rounded border border-slate-200">
                  <div>
                    <span className="text-slate-400">XML 数据源: </span>
                    <span className="font-mono text-slate-800 break-all">
                      {selectedRecord.xmlFileName}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">审核人员: </span>
                    <span className="font-medium text-slate-900">
                      {selectedRecord.reviewer}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">旧平台 PDF: </span>
                    <span className="font-mono text-emerald-800 break-all">
                      {selectedRecord.oldPdfFileName
                        ? `${selectedRecord.oldPdfFileName} (${selectedRecord.oldPdfPageCount}P)`
                        : '未上传'}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">新平台 PDF: </span>
                    <span className="font-mono text-rose-800 break-all">
                      {selectedRecord.newPdfFileName
                        ? `${selectedRecord.newPdfFileName} (${selectedRecord.newPdfPageCount}P)`
                        : '未上传'}
                    </span>
                  </div>
                  <div className="sm:col-span-2 flex items-center gap-1.5 flex-wrap">
                    <Cpu className="w-3.5 h-3.5 text-blue-600" />
                    <span className="text-slate-400">国产视觉大模型记录:</span>
                    {selectedRecord.visionModelsUsed.length > 0 ? (
                      selectedRecord.visionModelsUsed.map((m) => (
                        <span
                          key={m}
                          className="px-1.5 py-0.5 rounded bg-blue-100 text-blue-800 font-mono text-[10px] font-bold"
                        >
                          {m}
                        </span>
                      ))
                    ) : (
                      <span className="text-slate-600">
                        仅PDF矢量层全量解析（未触发图片OCR）
                      </span>
                    )}
                  </div>
                  {selectedRecord.notes && (
                    <div className="sm:col-span-2 bg-white p-2 rounded border border-slate-200 text-slate-700">
                      <strong className="text-slate-900">备注说明：</strong>
                      {selectedRecord.notes}
                    </div>
                  )}
                </div>

                {/* Snapshot table */}
                <div className="border border-blue-200 rounded-lg overflow-hidden">
                  <div className="px-3 py-2 bg-blue-700 text-white font-bold flex items-center justify-between">
                    <span>核对快照字段明细 ({selectedRecord.checksSnapshot.length}项)</span>
                    <span className="font-mono text-[11px] text-blue-100">
                      页覆盖: {selectedRecord.stats.recognizedPages} /{' '}
                      {selectedRecord.stats.totalPages} 页
                    </span>
                  </div>
                  <div className="overflow-x-auto max-h-80">
                    <table className="w-full text-left text-[11px] border-collapse">
                      <thead className="bg-blue-50 text-blue-950 sticky top-0">
                        <tr>
                          <th className="py-1.5 px-2.5 border-b border-blue-200">
                            字段
                          </th>
                          <th className="py-1.5 px-2.5 border-b border-blue-200">
                            XML 真实值
                          </th>
                          <th className="py-1.5 px-2.5 border-b border-blue-200">
                            旧 PDF
                          </th>
                          <th className="py-1.5 px-2.5 border-b border-blue-200">
                            新 PDF
                          </th>
                          <th className="py-1.5 px-2.5 border-b border-blue-200">
                            状态
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200 font-mono">
                        {selectedRecord.checksSnapshot.map((chk) => {
                          const badge = renderStatusLabel(chk.status);
                          return (
                            <tr key={chk.fieldKey} className="hover:bg-slate-50">
                              <td className="py-1.5 px-2.5 font-sans font-bold text-slate-900">
                                {chk.fieldLabel}
                              </td>
                              <td className="py-1.5 px-2.5 text-slate-700 break-all max-w-[140px]">
                                {chk.xmlValue || '-'}
                              </td>
                              <td className="py-1.5 px-2.5 text-emerald-800 break-all max-w-[140px]">
                                {chk.oldPdfValue || '-'}
                              </td>
                              <td className="py-1.5 px-2.5 text-rose-800 break-all max-w-[140px]">
                                {chk.newPdfValue || '-'}
                              </td>
                              <td className="py-1.5 px-2.5 font-sans">
                                <span
                                  className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-bold ${badge.cls}`}
                                >
                                  {badge.text}
                                </span>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
