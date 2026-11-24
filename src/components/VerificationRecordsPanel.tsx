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
  X,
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
  selectedExportIds: string[];
  onChangeSelectedExportIds: (ids: string[]) => void;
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
        className: 'bg-brand-100 text-brand-800 border-brand-200',
      };
    case 'OLD_PDF_ONLY':
      return {
        label: '仅旧PDF × XML',
        className: 'bg-brand-50 text-brand-800 border-brand-100',
      };
    case 'NEW_PDF_ONLY':
      return {
        label: '仅新PDF × XML',
        className: 'bg-brand-50 text-brand-800 border-brand-100',
      };
    default:
      return {
        label: '演示基线核对',
        className: 'bg-surface-2 text-ink-700 border-border-subtle',
      };
  }
}

function getVerdictBadge(verdict: VerificationVerdict) {
  if (verdict === 'PASS') {
    return (
      <span className="wb-badge wb-badge-success">
        <CheckCircle2 className="w-3.5 h-3.5" />
        校验通过
      </span>
    );
  }
  if (verdict === 'FAIL') {
    return (
      <span className="wb-badge wb-badge-danger">
        <XCircle className="w-3.5 h-3.5" />
        存在差异
      </span>
    );
  }
  return (
    <span className="wb-badge wb-badge-warning">
      <Clock className="w-3.5 h-3.5" />
      待复测
    </span>
  );
}

function getSourceBadge(source?: string) {
  if (source === 'BATCH_S3') {
    return <span className="wb-badge">批量S3</span>;
  }
  return <span className="wb-badge">手工</span>;
}

function renderStatusLabel(status: ThreeWayStatus): {
  text: string;
  cls: string;
} {
  switch (status) {
    case 'MATCH':
      return { text: '三方一致', cls: 'bg-success-soft text-success' };
    case 'OLD_MATCH_XML_ONLY':
      return {
        text: '旧PDF与XML一致 (待传新PDF)',
        cls: 'bg-brand-50 text-brand-800 border border-brand-100',
      };
    case 'NEW_MATCH_XML_ONLY':
      return {
        text: '新PDF与XML一致 (待传旧PDF)',
        cls: 'bg-brand-50 text-brand-800 border border-brand-100',
      };
    case 'NEW_PLATFORM_ERR':
      return { text: '新平台差异/错误', cls: 'bg-danger-soft text-danger' };
    case 'OLD_PLATFORM_DIFF':
      return { text: '旧PDF与XML差异', cls: 'bg-warning-soft text-warning' };
    case 'XML_ONLY':
      return { text: '仅XML', cls: 'bg-surface-2 text-ink-700 border border-border-subtle' };
    default:
      return { text: '双向均不符', cls: 'bg-danger-soft text-danger' };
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
  selectedExportIds,
  onChangeSelectedExportIds,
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
      selectedId
        ? filteredRecords.find((r) => r.id === selectedId) || null
        : null,
    [filteredRecords, selectedId]
  );

  const closeDetail = () => {
    setSelectedId(null);
    setEditingId(null);
  };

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
      `- **保单合同号**: ${rec.policyNo} | **印刷号**: ${rec.prtNo || '-'}`,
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
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="wb-title flex items-center gap-2">
              <BookmarkCheck className="w-4 h-4 text-brand-600" />
              <span>偏差清单 · 已验证保单合同</span>
            </h2>
            <p className="wb-meta mt-3">
              每份记录一行；勾选保单合同号后可批量导出；点击行打开详情。
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              className="wb-btn-secondary px-3 py-1.5 text-xs font-medium"
            >
              刷新台账
            </button>
            <button
              type="button"
              onClick={handleOpenCreateForm}
              className="wb-btn-primary inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-bold"
            >
              <Plus className="w-4 h-4" />
              <span>保存当前对比为验证记录</span>
            </button>
          </div>
        </div>

        <p className="flex flex-wrap items-baseline gap-x-5 gap-y-1 text-[15px] font-medium">
          <span className="text-ink-900">
            累计 <span className="font-mono text-[12px] tabular-nums">{counts.total}</span>
          </span>
          <span className="text-success">
            通过 <span className="font-mono text-[12px] tabular-nums">{counts.pass}</span>
          </span>
          <span className="text-danger">
            缺陷 <span className="font-mono text-[12px] tabular-nums">{counts.fail}</span>
          </span>
          <span className="text-warning">
            待复测 <span className="font-mono text-[12px] tabular-nums">{counts.pending}</span>
          </span>
        </p>
      </div>

      {/* Save Current Comparison Form Drawer */}
      {saveFormOpen && (
        <form
          onSubmit={handleSubmitCreate}
          className="bg-brand-50/60 border border-brand-200 rounded-xl p-4 shadow-sm space-y-3 text-xs"
        >
          <div className="flex items-center justify-between">
            <div className="font-bold text-ink-900 flex items-center gap-2 text-sm">
              <FileCheck2 className="w-4 h-4 text-brand-600" />
              <span>归档当前合同对比快照</span>
            </div>
            <span
              className={`px-2 py-0.5 rounded border text-[12px] font-bold ${
                getModeLabel(currentSnapshotPreview.mode).className
              }`}
            >
              {getModeLabel(currentSnapshotPreview.mode).label}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 bg-surface-0 p-3 rounded-xl border border-border-subtle">
            <div>
              <span className="text-ink-400 block text-[12px]">保单合同号 / 投保人</span>
              <span className="font-mono font-bold text-ink-900">
                {currentSnapshotPreview.policyNo}
              </span>{' '}
              <span className="text-ink-500">
                ({currentSnapshotPreview.applicantName || '-'})
              </span>
            </div>
            <div>
              <span className="text-ink-400 block text-[12px]">输入样本覆盖情况</span>
              <span className="text-ink-800">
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
              <span className="text-ink-400 block text-[12px]">核心字段核对统计</span>
              <span className="font-mono">
                共 {currentSnapshotPreview.stats.totalChecks} 项 · 一致{' '}
                <strong className="text-success">
                  {currentSnapshotPreview.stats.matchedCount}
                </strong>{' '}
                · 差异{' '}
                <strong className="text-danger">
                  {currentSnapshotPreview.stats.diffCount}
                </strong>
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block font-bold text-ink-700 mb-1">
                验收结论判定
              </label>
              <select
                value={newVerdict}
                onChange={(e) =>
                  setNewVerdict(e.target.value as VerificationVerdict)
                }
                className="wb-input w-full px-2.5 py-1.5 font-medium"
              >
                <option value="PASS">校验通过 (PASS)</option>
                <option value="FAIL">存在差异 / 退回模板组修复 (FAIL)</option>
                <option value="PENDING_RETEST">
                  单边预核对 / 待上传对侧PDF复测 (PENDING_RETEST)
                </option>
              </select>
            </div>

            <div>
              <label className="block font-bold text-ink-700 mb-1">
                审核 / 验证工程师
              </label>
              <input
                type="text"
                value={newReviewer}
                onChange={(e) => setNewReviewer(e.target.value)}
                placeholder="输入姓名或工号"
                className="wb-input w-full px-2.5 py-1.5"
              />
            </div>

            <div>
              <label className="block font-bold text-ink-700 mb-1">
                国产视觉模型参与情况
              </label>
              <div className="px-2.5 py-1.5 rounded-lg border border-border-subtle bg-surface-0 text-ink-700 truncate font-mono text-[12px]">
                {currentSnapshotPreview.visionModelsUsed.length > 0
                  ? currentSnapshotPreview.visionModelsUsed.join(', ')
                  : `矢量解析 (${armedVisionCount} 级国产视觉模型待命)`}
              </div>
            </div>
          </div>

          <div>
            <label className="block font-bold text-ink-700 mb-1">
              排障记录 / 备注说明
            </label>
            <textarea
              rows={2}
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="例如：首轮回归验证，已核实旧平台 46 页合同 13 个核心字段与 XML 一致，待新平台修复 XPath 后上传新 PDF 复测..."
              className="wb-input w-full px-2.5 py-1.5"
            />
          </div>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => onToggleSaveForm(false)}
              className="wb-btn-secondary px-3 py-1.5 font-medium"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="wb-btn-primary inline-flex items-center gap-1.5 px-4 py-1.5 disabled:opacity-50 font-bold"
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
          className="px-3.5 py-2.5 rounded-md bg-danger-soft border border-danger-line text-xs text-danger flex items-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 text-danger shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-ink-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="按保单合同号、文件名、审核人或备注检索..."
            className="wb-input w-full pl-9 pr-3"
          />
        </div>

        <div className="wb-seg">
          {[
            { id: 'ALL', label: '全部' },
            { id: 'PASS', label: '通过' },
            { id: 'FAIL', label: '差异' },
            { id: 'PENDING_RETEST', label: '待复测' },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setVerdictFilter(opt.id)}
              className={verdictFilter === opt.id ? 'wb-chip wb-chip-active' : 'wb-chip'}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Main Master-Detail Area */}
      {loading ? (
        <div className="bg-surface-0 rounded-xl border border-border-subtle p-10 text-center text-xs text-ink-500 flex items-center justify-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin text-brand-600" />
          <span>正在从后端持久化台账加载验证记录...</span>
        </div>
      ) : filteredRecords.length === 0 ? (
        <div className="rounded-md bg-surface-2 p-8 text-center space-y-2">
          <BookmarkCheck className="w-8 h-8 text-brand-400 mx-auto" />
          <div className="text-[15px] font-medium text-ink-900">
            暂无符合条件的对比验证记录
          </div>
          <p className="text-[13px] font-medium text-ink-600">
            点击「保存当前对比为验证记录」，将核对快照写入台账。
          </p>
        </div>
      ) : (
        <div className="rounded-md bg-surface-2 p-1 overflow-hidden">
          <div className="px-3 py-2 wb-meta flex items-center justify-between gap-2 text-ink-900">
            <span>保单合同号 ({filteredRecords.length})</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="wb-btn-ghost h-8 px-2 text-[13px]"
                onClick={() =>
                  onChangeSelectedExportIds(filteredRecords.map((r) => r.id))
                }
              >
                全选
              </button>
              <button
                type="button"
                className="wb-btn-ghost h-8 px-2 text-[13px]"
                onClick={() => onChangeSelectedExportIds([])}
              >
                清空
              </button>
              <span>已选 {selectedExportIds.length} · 点行开详情</span>
            </div>
          </div>
          <div className="dir-list max-h-[480px] overflow-y-auto">
            {filteredRecords.map((rec) => {
              const checked = selectedExportIds.includes(rec.id);
              return (
                <div
                  key={rec.id}
                  className="dir-list-row w-full items-center gap-3"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    aria-label={`选择保单合同号 ${rec.policyNo}`}
                    className="h-4 w-4 shrink-0 accent-[var(--color-brand-600)]"
                    onChange={(e) => {
                      if (e.target.checked) {
                        onChangeSelectedExportIds([
                          ...selectedExportIds,
                          rec.id,
                        ]);
                      } else {
                        onChangeSelectedExportIds(
                          selectedExportIds.filter((id) => id !== rec.id)
                        );
                      }
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => setSelectedId(rec.id)}
                    className="flex min-w-0 flex-1 items-center gap-3 text-left"
                  >
                    <span className="dir-list-title wb-data truncate min-w-0 flex-1">
                      {rec.policyNo}
                    </span>
                    {getSourceBadge(rec.source)}
                    {getVerdictBadge(rec.verdict)}
                    <span className="wb-data shrink-0 text-ink-600">
                      一致{' '}
                      <strong className="text-success">
                        {rec.stats.matchedCount}
                      </strong>
                      {' · '}
                      差异{' '}
                      <strong className="text-danger">
                        {rec.stats.diffCount}
                      </strong>
                    </span>
                    <span className="wb-meta shrink-0 hidden sm:inline">
                      {new Date(rec.createdAt).toLocaleString('zh-CN', {
                        month: '2-digit',
                        day: '2-digit',
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </span>
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {selectedRecord && (
        <div
          className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="验证记录详情"
          onClick={closeDetail}
        >
          <div
            className="bg-surface-0 text-ink-800 rounded-xl shadow-lg w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-border-strong flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="wb-data text-[15px] text-ink-900">
                    {selectedRecord.policyNo}
                  </span>
                  <span className="wb-meta truncate">{selectedRecord.id}</span>
                  {getSourceBadge(selectedRecord.source)}
                  {getVerdictBadge(selectedRecord.verdict)}
                  <span className="wb-badge wb-badge-brand">
                    {getModeLabel(selectedRecord.mode).label}
                  </span>
                </div>
                <p className="wb-meta mt-1">
                  创建: {new Date(selectedRecord.createdAt).toLocaleString('zh-CN')} ·
                  更新: {new Date(selectedRecord.updatedAt).toLocaleString('zh-CN')}
                </p>
              </div>

              <div className="flex items-center gap-1.5 flex-wrap">
                <button
                  type="button"
                  onClick={() => exportRecordMarkdown(selectedRecord)}
                  className="wb-btn-secondary"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>导出记录</span>
                </button>
                <button
                  type="button"
                  onClick={() => startEditing(selectedRecord)}
                  className="wb-btn-secondary"
                >
                  <Edit3 className="w-3.5 h-3.5" />
                  <span>更新结论</span>
                </button>
                <button
                  type="button"
                  disabled={deletingId === selectedRecord.id}
                  onClick={() => handleDelete(selectedRecord.id)}
                  className="wb-btn-danger"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>删除</span>
                </button>
                <button
                  type="button"
                  onClick={closeDetail}
                  className="wb-btn-ghost"
                  aria-label="关闭详情"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="p-4 space-y-4 overflow-y-auto">
              {editingId === selectedRecord.id && (
                <div className="p-3 rounded-md bg-brand-50 space-y-2.5">
                  <div className="wb-title text-[16px]">编辑审核结论与备注</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <select
                      value={editVerdict}
                      onChange={(e) =>
                        setEditVerdict(e.target.value as VerificationVerdict)
                      }
                      className="wb-input"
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
                      className="wb-input"
                    />
                  </div>
                  <textarea
                    rows={2}
                    value={editNotes}
                    onChange={(e) => setEditNotes(e.target.value)}
                    className="wb-input w-full"
                    placeholder="审核备注..."
                  />
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="wb-btn-secondary"
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSaveEdit(selectedRecord.id)}
                      className="wb-btn-primary"
                    >
                      保存更新
                    </button>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-md bg-surface-2 p-3 wb-meta">
                <div>
                  <span className="text-ink-600">XML 数据源: </span>
                  <span className="wb-data text-ink-800 break-all">
                    {selectedRecord.xmlFileName}
                  </span>
                </div>
                <div>
                  <span className="text-ink-600">审核人员: </span>
                  <span className="text-ink-900">{selectedRecord.reviewer}</span>
                </div>
                <div>
                  <span className="text-ink-600">旧平台 PDF: </span>
                  <span className="wb-data text-success break-all">
                    {selectedRecord.oldPdfFileName
                      ? `${selectedRecord.oldPdfFileName} (${selectedRecord.oldPdfPageCount}P)`
                      : '未上传'}
                  </span>
                </div>
                <div>
                  <span className="text-ink-600">新平台 PDF: </span>
                  <span className="wb-data text-danger break-all">
                    {selectedRecord.newPdfFileName
                      ? `${selectedRecord.newPdfFileName} (${selectedRecord.newPdfPageCount}P)`
                      : '未上传'}
                  </span>
                </div>
                <div className="sm:col-span-2 flex items-center gap-1.5 flex-wrap">
                  <Cpu className="w-3.5 h-3.5 text-brand-600" />
                  <span className="text-ink-600">国产视觉大模型记录:</span>
                  {selectedRecord.visionModelsUsed.length > 0 ? (
                    selectedRecord.visionModelsUsed.map((m) => (
                      <span key={m} className="wb-badge wb-badge-brand wb-data">
                        {m}
                      </span>
                    ))
                  ) : (
                    <span>仅PDF矢量层全量解析（未触发图片OCR）</span>
                  )}
                </div>
                {selectedRecord.notes && (
                  <div className="sm:col-span-2 rounded-md bg-surface-0 p-2 text-ink-700">
                    <strong className="text-ink-900">备注说明：</strong>
                    {selectedRecord.notes}
                  </div>
                )}
              </div>

              <div className="rounded-md overflow-hidden bg-surface-2">
                <div className="px-3 py-2 flex items-center justify-between gap-2">
                  <span className="wb-title text-[16px]">
                    核对快照字段明细 ({selectedRecord.checksSnapshot.length}项)
                  </span>
                  <span className="wb-data text-ink-600">
                    页覆盖: {selectedRecord.stats.recognizedPages} /{' '}
                    {selectedRecord.stats.totalPages} 页
                  </span>
                </div>
                <div className="overflow-x-auto max-h-80 bg-surface-0">
                  <table className="wb-table w-full text-left">
                    <thead>
                      <tr>
                        <th>字段</th>
                        <th>XML 真实值</th>
                        <th>旧 PDF</th>
                        <th>新 PDF</th>
                        <th>状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedRecord.checksSnapshot.map((chk) => {
                        const badge = renderStatusLabel(chk.status);
                        return (
                          <tr key={chk.fieldKey}>
                            <td className="font-medium text-ink-900">
                              {chk.fieldLabel}
                            </td>
                            <td className="wb-data break-all max-w-[140px]">
                              {chk.xmlValue || '-'}
                            </td>
                            <td className="wb-data text-success break-all max-w-[140px]">
                              {chk.oldPdfValue || '-'}
                            </td>
                            <td className="wb-data text-danger break-all max-w-[140px]">
                              {chk.newPdfValue || '-'}
                            </td>
                            <td>
                              <span
                                className={`inline-block rounded px-1.5 py-0.5 text-[13px] font-medium ${badge.cls}`}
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
        </div>
      )}
    </div>
  );
};
