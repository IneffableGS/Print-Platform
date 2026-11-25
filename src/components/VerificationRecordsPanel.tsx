import React, { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  DomesticVisionProviderInfo,
  LedgerDrillFilter,
  QuickExemptDraft,
  RecordSeverityTier,
  RoundComparisonResult,
  ThreeWayStatus,
  VerificationMode,
  VerificationRecord,
  VerificationSource,
  VerificationVerdict,
  VerifyEngineSource,
} from '../types/contract';
import {
  BookmarkCheck,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  FileCheck2,
  History,
  Image as ImageIcon,
  Loader2,
  Plus,
  RotateCcw,
  Trash2,
  XCircle,
  Edit3,
  Cpu,
  AlertTriangle,
  X,
} from 'lucide-react';
import {
  apiJson,
  downloadRecordsExport,
  evidenceImageUrl,
  recordExportAuditEvent,
} from '../utils/api';
import {
  CORE_FIELD_OPTIONS,
  defaultCoreFieldKeys,
} from '../utils/coreFields';
import { QuickExemptControl } from './QuickExemptControl';
import {
  StudioDistributionBars,
  StudioDualTrendChart,
  StudioSparkline,
} from './StudioAnalytics';

interface VerificationRecordsPanelProps {
  defaultFocusKeys?: string[];
  defaultReviewerName?: string;
  records: VerificationRecord[];
  trashedCount?: number;
  recordsScope?: 'exclude' | 'only';
  onChangeRecordsScope?: (scope: 'exclude' | 'only') => void;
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
    hasLocalOcrPreview?: boolean;
    suggestedVerdict: VerificationVerdict;
    stats: VerificationRecord['stats'];
    visionModelsUsed: string[];
  };
  visionProviders: DomesticVisionProviderInfo[];
  selectedExportIds: string[];
  onChangeSelectedExportIds: (ids: string[]) => void;
  onExportSelected?: (format?: 'zip' | 'html' | 'markdown') => void;
  onQuickExempt?: (draft: QuickExemptDraft) => Promise<void>;
  onCreateRecord: (input: {
    verdict: VerificationVerdict;
    reviewer: string;
    notes: string;
    focusFields: string[];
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
  onRestoreRecord?: (id: string) => Promise<void>;
  onOpenAuditLogs?: () => void;
  onRefresh: () => void;
  initialRecordId?: string | null;
  drillFilter?: LedgerDrillFilter | null;
}

const CORE_BLOCKER_KEYS = new Set([
  'ContNo',
  'AppntName',
  'AppntIDNo',
  'InsuredName',
  'InsuredIDNo',
  'Amnt',
]);

export function classifyRecordSeverityTier(rec: VerificationRecord): RecordSeverityTier {
  if (rec.verdict === 'PASS') return 'PASS';
  const nonBlock = new Set([
    'MATCH',
    'OLD_MATCH_XML_ONLY',
    'NEW_MATCH_XML_ONLY',
    'XML_ONLY',
  ]);
  let fbBlocker = 0;
  let fbMajor = 0;
  let fbMinor = 0;
  for (const chk of rec.checksSnapshot || []) {
    if (chk.exempted || nonBlock.has(chk.status)) continue;
    if (CORE_BLOCKER_KEYS.has(chk.fieldKey)) fbBlocker += 1;
    else fbMajor += 1;
  }
  for (const diff of rec.compareDiffsSnapshot || []) {
    if (diff.exempted) continue;
    const risk = String(diff.risk || 'low').toLowerCase();
    if (risk === 'high' || (diff.fieldKey && CORE_BLOCKER_KEYS.has(diff.fieldKey))) {
      fbBlocker += 1;
    } else if (risk === 'medium') {
      fbMajor += 1;
    } else {
      fbMinor += 1;
    }
  }
  const blocker = Math.max(rec.stats?.blockerCount ?? 0, fbBlocker);
  const major = Math.max(rec.stats?.majorCount ?? 0, fbMajor);
  const minor = Math.max(rec.stats?.minorCount ?? 0, fbMinor);
  if (blocker > 0 || (major === 0 && minor === 0 && rec.verdict === 'FAIL')) {
    return 'BLOCKER';
  }
  if (major > 0) return 'MAJOR';
  return 'MINOR';
}

function resolveRecordEngine(rec: VerificationRecord): VerifyEngineSource {
  if (rec.verifyEngine) return rec.verifyEngine;
  if ((rec.visionModelsUsed || []).includes('AI 基座终验')) return 'ai_final';
  return 'rule_fallback';
}

function getModeLabel(mode: VerificationMode): {
  label: string;
  className: string;
} {
  switch (mode) {
    case 'THREE_WAY_REAL':
      return {
        label: '新旧双版本对比',
        className: 'bg-brand-100 text-brand-800 border-brand-200',
      };
    case 'OLD_PDF_ONLY':
      return {
        label: '仅打印服务提供商 PDF',
        className: 'bg-brand-50 text-brand-800 border-brand-100',
      };
    case 'NEW_PDF_ONLY':
      return {
        label: '仅打印平台 PDF',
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

function getVerifyEngineBadge(engine?: VerifyEngineSource) {
  if (engine === 'ai_final') {
    return <span className="wb-badge wb-badge-brand">AI 终验</span>;
  }
  if (engine === 'local_ocr_preview') {
    return <span className="wb-badge wb-badge-warning">本地 OCR 预览</span>;
  }
  return <span className="wb-badge">规则降级终验</span>;
}

function renderStatusLabel(
  status: ThreeWayStatus,
  oldVal?: string,
  newVal?: string
): {
  text: string;
  cls: string;
} {
  switch (status) {
    case 'MATCH':
      return { text: '新旧一致', cls: 'bg-success-soft text-success' };
    case 'OLD_MATCH_XML_ONLY':
      return {
        text: '旧PDF已提取 (待传新PDF)',
        cls: 'bg-brand-50 text-brand-800 border border-brand-100',
      };
    case 'NEW_MATCH_XML_ONLY':
      return {
        text: '新PDF已提取 (待传旧PDF)',
        cls: 'bg-brand-50 text-brand-800 border border-brand-100',
      };
    case 'NEW_PLATFORM_ERR':
      return { text: '打印平台差异/错误', cls: 'bg-danger-soft text-danger' };
    case 'OLD_PLATFORM_DIFF':
      return { text: '格式/字典差异', cls: 'bg-warning-soft text-warning' };
    case 'BOTH_DIFF':
      if (!oldVal && !newVal) {
        return { text: '均未检出', cls: 'bg-warning-soft text-warning' };
      }
      return { text: '存在差异', cls: 'bg-danger-soft text-danger' };
    default:
      return { text: '存在差异', cls: 'bg-danger-soft text-danger' };
  }
}

export const VerificationRecordsPanel: React.FC<VerificationRecordsPanelProps> = ({
  records,
  trashedCount = 0,
  recordsScope = 'exclude',
  onChangeRecordsScope,
  loading,
  error,
  saving,
  saveFormOpen,
  onToggleSaveForm,
  currentSnapshotPreview,
  visionProviders,
  defaultFocusKeys,
  defaultReviewerName,
  selectedExportIds,
  onChangeSelectedExportIds,
  onExportSelected,
  onQuickExempt,
  onCreateRecord,
  onUpdateRecord,
  onDeleteRecord,
  onRestoreRecord,
  onOpenAuditLogs,
  onRefresh,
  initialRecordId,
  drillFilter,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [verdictFilter, setVerdictFilter] = useState<string>('ALL');
  const [sourceFilter, setSourceFilter] = useState<'ALL' | VerificationSource>('ALL');
  const [severityTierFilter, setSeverityTierFilter] = useState<'ALL' | RecordSeverityTier>('ALL');
  const [engineFilter, setEngineFilter] = useState<'ALL' | VerifyEngineSource>('ALL');
  const [showAllRounds, setShowAllRounds] = useState<boolean>(false);
  const [topFieldFilter, setTopFieldFilter] = useState<string | null>(null);
  const [expandedPolicies, setExpandedPolicies] = useState<Record<string, boolean>>({});
  const [selectedId, setSelectedId] = useState<string | null>(initialRecordId ?? null);
  const [roundDiff, setRoundDiff] = useState<RoundComparisonResult | null>(null);
  const [roundDiffLoading, setRoundDiffLoading] = useState(false);
  const [lightboxImage, setLightboxImage] = useState<{ src: string; title: string } | null>(null);
  const [showExemptedDetail, setShowExemptedDetail] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<string | null>(null);

  useEffect(() => {
    if (initialRecordId) setSelectedId(initialRecordId);
  }, [initialRecordId]);

  useEffect(() => {
    if (!drillFilter) return;
    setSourceFilter(drillFilter.source ?? 'ALL');
    setSeverityTierFilter(drillFilter.severityTier ?? 'ALL');
    setVerdictFilter(drillFilter.verdict ?? 'ALL');
    setEngineFilter(drillFilter.verifyEngine ?? 'ALL');
    setTopFieldFilter(drillFilter.fieldLabel ?? null);
    setSearchQuery(drillFilter.searchQuery ?? '');
    if (typeof drillFilter.showAllRounds === 'boolean') {
      setShowAllRounds(drillFilter.showAllRounds);
    }
    if (drillFilter.recordId) {
      setSelectedId(drillFilter.recordId);
    }
  }, [drillFilter]);

  // Create form local state
  const [newVerdict, setNewVerdict] = useState<VerificationVerdict>(
    currentSnapshotPreview.suggestedVerdict
  );
  const [newReviewer, setNewReviewer] = useState<string>(
    defaultReviewerName || '质检复核员'
  );
  const [newNotes, setNewNotes] = useState<string>('');
  const fallbackFocus = defaultFocusKeys?.length ? defaultFocusKeys : defaultCoreFieldKeys();
  const [focusFields, setFocusFields] = useState<string[]>(fallbackFocus);

  useEffect(() => {
    if (defaultReviewerName && !saveFormOpen) {
      setNewReviewer(defaultReviewerName);
    }
  }, [defaultReviewerName, saveFormOpen]);

  // Edit detail local state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editVerdict, setEditVerdict] =
    useState<VerificationVerdict>('PENDING_RETEST');
  const [editReviewer, setEditReviewer] = useState<string>('');
  const [editNotes, setEditNotes] = useState<string>('');
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [restoringId, setRestoringId] = useState<string | null>(null);

  const roundsByPolicy = useMemo(() => {
    const map = new Map<string, VerificationRecord[]>();
    for (const rec of records) {
      const key = (rec.policyNo || rec.id).trim();
      const arr = map.get(key) || [];
      arr.push(rec);
      map.set(key, arr);
    }
    for (const arr of map.values()) {
      arr.sort((a, b) => {
        const roundDiffNum = (b.roundNo || 1) - (a.roundNo || 1);
        if (roundDiffNum !== 0) return roundDiffNum;
        return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
      });
    }
    return map;
  }, [records]);

  const baseScopeRecords = useMemo(() => {
    if (recordsScope === 'only' || showAllRounds) {
      return records;
    }
    const latest: VerificationRecord[] = [];
    for (const arr of roundsByPolicy.values()) {
      if (arr[0]) latest.push(arr[0]);
    }
    return latest.sort(
      (a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()
    );
  }, [records, recordsScope, showAllRounds, roundsByPolicy]);

  const matchesRecordQuery = (rec: VerificationRecord, needleRaw: string) => {
    const needle = needleRaw.trim().toLowerCase();
    if (!needle) return true;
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
    return hay.includes(needle);
  };

  const recordHasDefectKey = (rec: VerificationRecord, key: string) => {
    const nonBlock = new Set([
      'MATCH',
      'OLD_MATCH_XML_ONLY',
      'NEW_MATCH_XML_ONLY',
      'XML_ONLY',
    ]);
    for (const chk of rec.checksSnapshot || []) {
      if (
        !chk.exempted &&
        !nonBlock.has(chk.status) &&
        ((chk.fieldLabel || chk.fieldKey) === key || chk.fieldKey === key)
      ) {
        return true;
      }
    }
    for (const diff of rec.compareDiffsSnapshot || []) {
      if (
        !diff.exempted &&
        ((diff.fieldLabel || diff.diffType) === key ||
          diff.fieldKey === key ||
          diff.diffType === key)
      ) {
        return true;
      }
    }
    return false;
  };

  const matchesActiveFilters = (rec: VerificationRecord) => {
    const recSource: VerificationSource = rec.source === 'BATCH_S3' ? 'BATCH_S3' : 'MANUAL';
    if (sourceFilter !== 'ALL' && recSource !== sourceFilter) return false;
    if (severityTierFilter !== 'ALL' && classifyRecordSeverityTier(rec) !== severityTierFilter) {
      return false;
    }
    if (engineFilter !== 'ALL' && resolveRecordEngine(rec) !== engineFilter) return false;
    if (verdictFilter !== 'ALL' && rec.verdict !== verdictFilter) return false;
    if (searchQuery.trim() !== '' && !matchesRecordQuery(rec, searchQuery)) return false;
    if (topFieldFilter && !recordHasDefectKey(rec, topFieldFilter)) return false;
    return true;
  };

  const filteredRecords = useMemo(() => {
    return baseScopeRecords.filter(matchesActiveFilters);
  }, [
    baseScopeRecords,
    sourceFilter,
    severityTierFilter,
    engineFilter,
    verdictFilter,
    searchQuery,
    topFieldFilter,
  ]);

  // Template/filter-scoped readiness evaluation strip (latest-per-policy under active filters)
  const evaluationMetrics = useMemo(() => {
    const latestMatching: VerificationRecord[] = [];
    for (const arr of roundsByPolicy.values()) {
      const top = arr[0];
      if (!top) continue;
      if (!matchesActiveFilters(top)) continue;
      latestMatching.push(top);
    }
    const totalContracts = latestMatching.length;
    const passContracts = latestMatching.filter((r) => r.verdict === 'PASS').length;
    const passRate = totalContracts > 0 ? Math.round((passContracts / totalContracts) * 100) : 0;
    const blockerContracts = latestMatching.filter(
      (r) => (r.stats?.blockerCount ?? 0) > 0 || r.verdict === 'FAIL'
    ).length;

    const defectCounts = new Map<string, number>();
    const nonBlock = new Set([
      'MATCH',
      'OLD_MATCH_XML_ONLY',
      'NEW_MATCH_XML_ONLY',
      'XML_ONLY',
    ]);
    for (const rec of latestMatching) {
      const seenInContract = new Set<string>();
      for (const chk of rec.checksSnapshot || []) {
        if (chk.exempted || nonBlock.has(chk.status)) continue;
        const label = (chk.fieldLabel || chk.fieldKey || '').trim();
        if (label && !seenInContract.has(label)) {
          seenInContract.add(label);
          defectCounts.set(label, (defectCounts.get(label) || 0) + 1);
        }
      }
      for (const diff of rec.compareDiffsSnapshot || []) {
        if (diff.exempted) continue;
        const label = (diff.fieldLabel || diff.diffType || '').trim();
        if (label && !seenInContract.has(label)) {
          seenInContract.add(label);
          defectCounts.set(label, (defectCounts.get(label) || 0) + 1);
        }
      }
    }
    const topDefects = Array.from(defectCounts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([label, count]) => ({ label, count }));

    return {
      totalContracts,
      passContracts,
      passRate,
      blockerContracts,
      topDefects,
    };
  }, [
    roundsByPolicy,
    sourceFilter,
    severityTierFilter,
    engineFilter,
    verdictFilter,
    searchQuery,
    topFieldFilter,
  ]);

  const selectedRecord = useMemo(
    () =>
      selectedId
        ? records.find((r) => r.id === selectedId) || null
        : null,
    [records, selectedId]
  );

  useEffect(() => {
    if (!selectedRecord || selectedRecord.deletedAt) {
      setRoundDiff(null);
      return;
    }
    let cancelled = false;
    setRoundDiffLoading(true);
    apiJson<{ data?: { comparison?: RoundComparisonResult } }>(
      `/api/v1/verification-records/${selectedRecord.id}/round-diff`
    )
      .then(({ response, data }) => {
        if (!cancelled && response.ok && data?.data?.comparison) {
          setRoundDiff(data.data.comparison);
        }
      })
      .catch(() => {
        if (!cancelled) setRoundDiff(null);
      })
      .finally(() => {
        if (!cancelled) setRoundDiffLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRecord]);

  const closeDetail = () => {
    setSelectedId(null);
    setEditingId(null);
    setRoundDiff(null);
    setLightboxImage(null);
    setShowExemptedDetail(false);
  };

  const counts = useMemo(() => {
    return {
      total: records.length,
      pass: records.filter((r) => r.verdict === 'PASS').length,
      fail: records.filter((r) => r.verdict === 'FAIL').length,
      pending: records.filter((r) => r.verdict === 'PENDING_RETEST').length,
    };
  }, [records]);

  useEffect(() => {
    if (!saveFormOpen && defaultFocusKeys && defaultFocusKeys.length > 0) {
      setFocusFields(defaultFocusKeys);
    }
  }, [defaultFocusKeys, saveFormOpen]);

  const handleOpenCreateForm = () => {
    setNewVerdict(currentSnapshotPreview.suggestedVerdict);
    setNewReviewer(defaultReviewerName || '质检复核员');
    setFocusFields(defaultFocusKeys?.length ? defaultFocusKeys : defaultCoreFieldKeys());
    onToggleSaveForm(true);
  };

  const toggleFocusField = (fieldKey: string) => {
    setFocusFields((prev) =>
      prev.includes(fieldKey)
        ? prev.filter((k) => k !== fieldKey)
        : [...prev, fieldKey]
    );
  };

  const handleSubmitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (focusFields.length === 0) {
      return;
    }
    await onCreateRecord({
      verdict: newVerdict,
      reviewer: newReviewer.trim() || '保单质检工程师',
      notes: newNotes.trim(),
      focusFields,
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

  const handleRestore = async (id: string) => {
    if (!onRestoreRecord) return;
    setRestoringId(id);
    try {
      await onRestoreRecord(id);
      if (selectedId === id) setSelectedId(null);
    } finally {
      setRestoringId(null);
    }
  };

  const exportRecordMarkdown = (rec: VerificationRecord) => {
    const modeInfo = getModeLabel(rec.mode);
    const engineText =
      rec.verifyEngine === 'ai_final'
        ? 'AI 终验'
        : rec.verifyEngine === 'local_ocr_preview'
          ? '本地 OCR 预览（仅本地 OCR 预览，不作为双版本一致结论）'
          : '规则降级终验';
    const lines = [
      `# 电子保单对比验证归档记录 (${rec.id})`,
      '',
      `- **验证时间**: ${new Date(rec.createdAt).toLocaleString('zh-CN')}`,
      `- **保单合同号**: ${rec.policyNo} | **印刷号**: ${rec.prtNo || '-'}`,
      `- **险种名称**: ${rec.productName || '-'} | **投保人**: ${rec.applicantName || '-'}`,
      `- **比对模式**: ${modeInfo.label}`,
      `- **最终结论**: ${rec.verdict} | **终验引擎**: ${engineText} | **审核人**: ${rec.reviewer}`,
      `- **打印服务提供商 PDF**: ${rec.oldPdfFileName || '(未上传)'} (${rec.oldPdfPageCount} 页)`,
      `- **打印平台 PDF**: ${rec.newPdfFileName || '(未上传)'} (${rec.newPdfPageCount} 页)`,
      `- **视觉大模型**: ${rec.visionModelsUsed.join(' / ') || '纯矢量解析 (未调用视觉OCR)'}`,
      `- **审核备注**: ${rec.notes || '无'}`,
      '',
      '## 核心字段快照',
      '| 字段名 | 旧PDF值 | 新PDF值 | 比对结论 | 说明 |',
      '| --- | --- | --- | --- | --- |',
      ...rec.checksSnapshot.map(
        (c) =>
          `| ${c.fieldLabel} | ${c.oldPdfValue || '-'} | ${c.newPdfValue || '-'} | ${renderStatusLabel(c.status, c.oldPdfValue, c.newPdfValue).text} | ${c.note} |`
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
    URL.revokeObjectURL(url);
    recordExportAuditEvent({
      count: 1,
      policyNos: [rec.policyNo],
      format: 'markdown',
    });
  };

  const armedVisionCount = visionProviders.filter((p) => p.configured).length;

  const totalNonZero = Math.max(1, counts.total);
  const passPct = counts.total > 0 ? Math.round((counts.pass / counts.total) * 100) : 0;
  const failPct = counts.total > 0 ? Math.round((counts.fail / counts.total) * 100) : 0;
  const pendingPct = counts.total > 0 ? Math.round((counts.pending / counts.total) * 100) : 0;

  const analytics = useMemo(() => {
    const ordered = [...records]
      .sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime())
      .slice(-16);
    const manualCount = records.filter((r) => r.source !== 'BATCH_S3').length;
    const batchS3Count = records.filter((r) => r.source === 'BATCH_S3').length;
    return {
      totalSeries: ordered.map((r) => r.stats?.totalChecks ?? 0),
      matchedSeries: ordered.map((r) => r.stats?.matchedCount ?? 0),
      diffSeries: ordered.map((r) => r.stats?.diffCount ?? 0),
      pendingSeries: ordered.map((r) => (r.verdict === 'PENDING_RETEST' ? 1 : 0)),
      labels: ordered.map((r) => r.policyNo || r.id.slice(0, 8)),
      manualCount,
      batchS3Count,
    };
  }, [records]);

  return (
    <div className="space-y-5">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1.5">
            <h2 className="wb-title flex items-center gap-2">
              <BookmarkCheck className="w-4 h-4 text-brand-600" strokeWidth={1.6} />
              <span>偏差清单 · 已验证保单合同</span>
            </h2>
            <p className="wb-body text-ink-600">
              每份记录一行；勾选保单合同号后可批量导出；点击行打开详情。
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={onRefresh}
              className="wb-btn-secondary"
            >
              刷新台账
            </button>
            <button
              type="button"
              onClick={handleOpenCreateForm}
              className="wb-btn-primary"
            >
              <Plus className="w-4 h-4" />
              <span>保存当前对比为验证记录</span>
            </button>
          </div>
        </div>

        {/* Studio KPI Tiles with Cubic Sparklines */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-3.5">
          <div className="wb-glass-kpi wb-glass-kpi-brand flex flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="wb-meta">累计归档</span>
              <span className="wb-badge wb-badge-brand wb-num">{counts.total} 份</span>
            </div>
            <div className="wb-kpi-value">{counts.total}</div>
            <StudioSparkline values={analytics.totalSeries} tone="brand" />
          </div>
          <div className="wb-glass-kpi wb-glass-kpi-success flex flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="wb-meta">校验通过</span>
              <span className="wb-badge wb-badge-success wb-num">{passPct}%</span>
            </div>
            <div className="wb-kpi-value text-success">{counts.pass}</div>
            <StudioSparkline values={analytics.matchedSeries} tone="success" />
          </div>
          <div className="wb-glass-kpi wb-glass-kpi-danger flex flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="wb-meta">存在差异</span>
              <span className="wb-badge wb-badge-danger wb-num">{failPct}%</span>
            </div>
            <div className="wb-kpi-value text-danger">{counts.fail}</div>
            <StudioSparkline values={analytics.diffSeries} tone="danger" />
          </div>
          <div className="wb-glass-kpi wb-glass-kpi-warning flex flex-col justify-between gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="wb-meta">待复测</span>
              <span className="wb-badge wb-badge-warning wb-num">{pendingPct}%</span>
            </div>
            <div className="wb-kpi-value text-warning">{counts.pending}</div>
            <StudioSparkline values={analytics.pendingSeries} tone="warning" />
          </div>
        </div>

        {/* 1.75fr / 1fr Studio Chart Row */}
        <div className="grid grid-cols-1 lg:grid-cols-[1.75fr_1fr] gap-3.5 items-stretch">
          <StudioDualTrendChart
            title="核验字段与通过趋势"
            subtitle="按近期归档时间序展示核心核对字段数与一致项数"
            primaryLabel="核对字段数"
            primaryValues={analytics.totalSeries}
            primaryTone="brand"
            secondaryLabel="一致项数"
            secondaryValues={analytics.matchedSeries}
            secondaryTone="success"
            labels={analytics.labels}
          />
          <StudioDistributionBars
            title="验收结论与来源分布"
            headerBadge={
              <span className="wb-badge wb-badge-success wb-num">通过率 {passPct}%</span>
            }
            items={[
              { label: '校验通过', count: counts.pass, pct: passPct, tone: 'success' },
              { label: '存在差异', count: counts.fail, pct: failPct, tone: 'danger' },
              { label: '待复测', count: counts.pending, pct: pendingPct, tone: 'warning' },
              {
                label: '手工归档',
                count: analytics.manualCount,
                pct: counts.total > 0 ? Math.round((analytics.manualCount / totalNonZero) * 100) : 0,
                tone: 'brand',
              },
              {
                label: '批量 S3',
                count: analytics.batchS3Count,
                pct: counts.total > 0 ? Math.round((analytics.batchS3Count / totalNonZero) * 100) : 0,
                tone: 'neutral',
              },
            ]}
          />
        </div>
      </div>

      {/* Save Current Comparison Form Drawer */}
      {saveFormOpen && (
        <form
          onSubmit={handleSubmitCreate}
          className="wb-glass-panel p-5 space-y-4 text-[13px]"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="wb-subtitle flex items-center gap-2 text-ink-900">
              <FileCheck2 className="w-4 h-4 text-brand-600" />
              <span>归档当前合同对比快照</span>
            </div>
            <span
              className={`wb-badge ${
                getModeLabel(currentSnapshotPreview.mode).className
              }`}
            >
              {getModeLabel(currentSnapshotPreview.mode).label}
            </span>
          </div>

          {currentSnapshotPreview.hasLocalOcrPreview && (
            <div
              role="status"
              className="flex items-start gap-2 rounded-lg border border-warning-line bg-warning-soft px-3.5 py-2.5 text-[12px] font-medium text-warning"
            >
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                检测到当前页面使用了浏览器本地 Tesseract OCR：<strong>仅本地 OCR 预览，不作为双版本一致结论</strong>，归档将标记为「本地 OCR 预览」并建议复核。
              </span>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 wb-glass-well p-3.5">
            <div>
              <span className="wb-meta block">保单合同号 / 投保人</span>
              <span className="wb-data font-semibold text-ink-900">
                {currentSnapshotPreview.policyNo}
              </span>{' '}
              <span className="text-ink-500">
                ({currentSnapshotPreview.applicantName || '-'})
              </span>
            </div>
            <div>
              <span className="wb-meta block">输入样本覆盖情况</span>
              <span className="wb-num text-ink-800">
                旧PDF:{' '}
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
              <span className="wb-meta block">核心字段核对统计</span>
              <span className="wb-num">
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
              <div className="wb-glass-well wb-data px-3 py-2 text-ink-700 truncate">
                {currentSnapshotPreview.visionModelsUsed.length > 0
                  ? currentSnapshotPreview.visionModelsUsed.join(', ')
                  : `矢量解析 (${armedVisionCount} 级国产视觉模型待命)`}
              </div>
            </div>
          </div>

          <div>
            <label className="block font-bold text-ink-700 mb-1">
              重点关注核心字段（将传给 AI 终验）
            </label>
            <div className="flex flex-wrap gap-1.5">
              {CORE_FIELD_OPTIONS.map((opt) => {
                const on = focusFields.includes(opt.fieldKey);
                return (
                  <button
                    key={opt.fieldKey}
                    type="button"
                    onClick={() => toggleFocusField(opt.fieldKey)}
                    className={on ? 'wb-chip wb-chip-active' : 'wb-chip'}
                    title={opt.fieldKey}
                  >
                    {opt.fieldLabel}
                  </button>
                );
              })}
            </div>
            <p className="wb-meta mt-1.5">
              已选 {focusFields.length} 项。保存前会先做 AI 终验（未配置基座时降级为规则终验）。
            </p>
          </div>

          <div>
            <label className="block font-bold text-ink-700 mb-1">
              排障记录 / 备注说明
            </label>
            <textarea
              rows={2}
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="例如：首轮回归验证，已核实打印服务提供商 46 页合同 13 个核心字段与 XML 一致，待打印平台修复 XPath 后上传新 PDF 复测..."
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
              disabled={saving || focusFields.length === 0}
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

      {recordsScope === 'exclude' && (
        <section
          aria-label="上线质量评估概览"
          className="wb-glass-well px-4 py-3 space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-4 sm:gap-6">
              <div>
                <span className="wb-meta block">已验证合同</span>
                <span className="wb-data text-[15px] font-semibold text-ink-900">
                  {evaluationMetrics.totalContracts} 份
                  <span className="wb-meta font-normal ml-1">({records.length} 轮)</span>
                </span>
              </div>
              <div>
                <span className="wb-meta block">最新一轮通过率</span>
                <span className="wb-data text-[15px] font-semibold text-success">
                  {evaluationMetrics.passRate}%
                  <span className="wb-meta font-normal ml-1">
                    ({evaluationMetrics.passContracts}/{evaluationMetrics.totalContracts})
                  </span>
                </span>
              </div>
              <div>
                <span className="wb-meta block">致命待清零合同</span>
                <span className="inline-flex items-center gap-1.5">
                  <strong
                    className={`wb-data text-[15px] font-semibold ${
                      evaluationMetrics.blockerContracts > 0 ? 'text-danger' : 'text-success'
                    }`}
                  >
                    {evaluationMetrics.blockerContracts} 份
                  </strong>
                  {evaluationMetrics.blockerContracts === 0 && evaluationMetrics.totalContracts > 0 ? (
                    <span className="wb-badge wb-badge-success">阻断已清零</span>
                  ) : evaluationMetrics.blockerContracts > 0 ? (
                    <span className="wb-badge wb-badge-danger">严禁上线阻断</span>
                  ) : null}
                </span>
              </div>
            </div>

            {topFieldFilter && (
              <button
                type="button"
                onClick={() => setTopFieldFilter(null)}
                className="wb-btn-ghost h-7 px-2 text-[12px] text-brand-700"
              >
                清除缺陷筛选：{topFieldFilter} ×
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-border-subtle/70">
            <span className="wb-meta mr-1">高频缺陷 Top 5：</span>
            {evaluationMetrics.topDefects.length === 0 ? (
              <span className="wb-meta">当前筛选范围未检出高频未豁免缺陷</span>
            ) : (
              evaluationMetrics.topDefects.map((item) => {
                const active = topFieldFilter === item.label;
                return (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() =>
                      setTopFieldFilter((prev) => (prev === item.label ? null : item.label))
                    }
                    className={active ? 'wb-chip wb-chip-active wb-num' : 'wb-chip wb-num'}
                    title="点击筛选命中的合同"
                  >
                    <span>{item.label}</span>
                    <span className="font-semibold">({item.count})</span>
                  </button>
                );
              })
            )}
          </div>
        </section>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex-1 min-w-[200px]">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="按保单合同号、文件名、审核人或备注检索..."
            className="wb-input w-full"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {recordsScope === 'exclude' && (
            <div className="wb-seg" role="group" aria-label="轮次汇总视图">
              <button
                type="button"
                onClick={() => setShowAllRounds(false)}
                className={!showAllRounds ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                最新轮次
              </button>
              <button
                type="button"
                onClick={() => setShowAllRounds(true)}
                className={showAllRounds ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                全部归档
              </button>
            </div>
          )}

          {onChangeRecordsScope && (
            <div className="wb-seg" role="group" aria-label="台账与回收站切换">
              <button
                type="button"
                onClick={() => onChangeRecordsScope('exclude')}
                className={recordsScope === 'exclude' ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                正常台账
              </button>
              <button
                type="button"
                onClick={() => onChangeRecordsScope('only')}
                className={recordsScope === 'only' ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                <span>回收站</span>
                <span className="wb-num text-[11px] text-ink-500">({trashedCount})</span>
              </button>
            </div>
          )}

          <div className="wb-seg" role="group" aria-label="来源轨道筛选">
            {[
              { id: 'ALL' as const, label: '全部来源' },
              { id: 'MANUAL' as const, label: '手工' },
              { id: 'BATCH_S3' as const, label: '批量S3' },
            ].map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setSourceFilter(opt.id)}
                className={sourceFilter === opt.id ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="wb-seg" role="group" aria-label="风险等级筛选">
            {[
              { id: 'ALL' as const, label: '全部等级' },
              { id: 'PASS' as const, label: '通过' },
              { id: 'BLOCKER' as const, label: '严禁上线' },
              { id: 'MAJOR' as const, label: '严重' },
              { id: 'MINOR' as const, label: '轻微' },
            ].map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => {
                  setSeverityTierFilter(opt.id);
                  setVerdictFilter('ALL');
                }}
                className={severityTierFilter === opt.id ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="wb-seg" role="group" aria-label="结论筛选">
            {[
              { id: 'ALL', label: '全部结论' },
              { id: 'PASS', label: '通过' },
              { id: 'FAIL', label: '差异' },
              { id: 'PENDING_RETEST', label: '待复测' },
            ].map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => {
                  setVerdictFilter(opt.id);
                  setSeverityTierFilter('ALL');
                }}
                className={verdictFilter === opt.id ? 'wb-chip wb-chip-active' : 'wb-chip'}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {onOpenAuditLogs && (
            <button
              type="button"
              onClick={onOpenAuditLogs}
              className="wb-btn-secondary h-9"
            >
              <History className="w-3.5 h-3.5" />
              <span>操作审计</span>
            </button>
          )}
        </div>
      </div>

      {(sourceFilter !== 'ALL' ||
        severityTierFilter !== 'ALL' ||
        verdictFilter !== 'ALL' ||
        engineFilter !== 'ALL' ||
        topFieldFilter !== null ||
        searchQuery.trim() !== '') && (
        <div
          aria-label="当前生效的筛选条件"
          className="wb-glass-well px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[12px]"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="wb-meta font-medium text-ink-700">当前筛选：</span>
            {sourceFilter !== 'ALL' && (
              <span className="wb-badge wb-badge-brand">
                来源：{sourceFilter === 'BATCH_S3' ? '批量S3' : '手工'}
              </span>
            )}
            {severityTierFilter !== 'ALL' && (
              <span className="wb-badge wb-badge-brand">
                等级：
                {severityTierFilter === 'PASS'
                  ? '通过'
                  : severityTierFilter === 'BLOCKER'
                    ? '严禁上线 (致命)'
                    : severityTierFilter === 'MAJOR'
                      ? '严重'
                      : '轻微'}
              </span>
            )}
            {verdictFilter !== 'ALL' && (
              <span className="wb-badge wb-badge-brand">结论：{verdictFilter}</span>
            )}
            {engineFilter !== 'ALL' && (
              <span className="wb-badge wb-badge-brand">
                引擎：
                {engineFilter === 'ai_final'
                  ? 'AI 终验'
                  : engineFilter === 'local_ocr_preview'
                    ? '本地 OCR 预览'
                    : '规则降级终验'}
              </span>
            )}
            {topFieldFilter && (
              <span className="wb-badge wb-badge-brand">缺陷字段：{topFieldFilter}</span>
            )}
            {searchQuery.trim() !== '' && (
              <span className="wb-badge">关键字：{searchQuery.trim()}</span>
            )}
          </div>
          <button
            type="button"
            onClick={() => {
              setSourceFilter('ALL');
              setSeverityTierFilter('ALL');
              setVerdictFilter('ALL');
              setEngineFilter('ALL');
              setTopFieldFilter(null);
              setSearchQuery('');
            }}
            className="wb-btn-ghost h-7 px-2 text-[12px] text-brand-700"
          >
            重置全部筛选 ×
          </button>
        </div>
      )}

      {recordsScope === 'only' && (
        <div className="wb-glass-well px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[12px] text-ink-700">
          <span>
            当前处于<strong>回收站</strong>视图，展示已软删除的验证记录；点击「恢复记录」可放回正常台账。
          </span>
          <button
            type="button"
            onClick={() => onChangeRecordsScope?.('exclude')}
            className="wb-btn-ghost h-7 px-2 text-[12px] text-brand-700"
          >
            返回正常台账
          </button>
        </div>
      )}

      {/* Main Master-Detail Area */}
      {loading ? (
        <div className="wb-glass-card p-10 text-center wb-meta flex items-center justify-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin text-brand-600" />
          <span>正在从后端持久化台账加载验证记录...</span>
        </div>
      ) : filteredRecords.length === 0 ? (
        <div className="wb-glass-well p-8 text-center space-y-2.5">
          <BookmarkCheck className="w-8 h-8 text-brand-400 mx-auto" />
          <div className="wb-card-title text-ink-900">
            暂无符合条件的对比验证记录
          </div>
          <p className="wb-meta">
            点击「保存当前对比为验证记录」，将核对快照写入台账。
          </p>
        </div>
      ) : (
        <div className="wb-glass-well p-1.5 overflow-hidden">
          <div className="px-3 py-2 wb-meta flex items-center justify-between gap-2 text-ink-900">
            <span className="wb-num font-medium">保单合同号 ({filteredRecords.length})</span>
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
              {onExportSelected && (
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={selectedExportIds.length === 0 || exportingFormat !== null}
                    onClick={() => {
                      setExportingFormat('zip');
                      Promise.resolve(onExportSelected('zip')).finally(() =>
                        setExportingFormat(null)
                      );
                    }}
                    className="wb-btn-secondary h-7 px-2.5 text-[12px]"
                    title={
                      selectedExportIds.length === 0
                        ? '请先勾选保单合同号'
                        : `导出含截图 ZIP 证据包 (${selectedExportIds.length} 份)`
                    }
                  >
                    <Download className="w-3 h-3" />
                    <span>
                      {exportingFormat === 'zip'
                        ? '打包中…'
                        : `导出图文 ZIP (${selectedExportIds.length})`}
                    </span>
                  </button>
                  <button
                    type="button"
                    disabled={selectedExportIds.length === 0 || exportingFormat !== null}
                    onClick={() => {
                      setExportingFormat('html');
                      Promise.resolve(onExportSelected('html')).finally(() =>
                        setExportingFormat(null)
                      );
                    }}
                    className="wb-btn-ghost h-7 px-2 text-[12px]"
                    title="导出可离线浏览的带图 HTML 报告"
                  >
                    {exportingFormat === 'html' ? '生成中…' : 'HTML 报告'}
                  </button>
                </div>
              )}
              <span className="wb-num">点行开详情</span>
            </div>
          </div>
          <div className="dir-list max-h-[520px] overflow-y-auto">
            {filteredRecords.map((rec) => {
              const checked = selectedExportIds.includes(rec.id);
              const policyRounds = roundsByPolicy.get((rec.policyNo || rec.id).trim()) || [rec];
              const hasMultiRound = policyRounds.length > 1 || (rec.roundNo ?? 1) > 1;
              const isExpanded = Boolean(expandedPolicies[rec.policyNo]);
              const olderRounds = policyRounds.filter((item) => item.id !== rec.id);
              return (
                <React.Fragment key={rec.id}>
                  <div className="dir-list-row w-full items-center gap-3">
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
                      className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    >
                      <span className="dir-list-title wb-data truncate min-w-0 flex-1">
                        {rec.policyNo}
                      </span>
                      <span
                        className={`wb-badge wb-num ${
                          (rec.roundNo ?? 1) > 1 ? 'wb-badge-brand' : ''
                        }`}
                      >
                        第 {rec.roundNo ?? 1} 轮
                      </span>
                      {getSourceBadge(rec.source)}
                      {getVerifyEngineBadge(rec.verifyEngine)}
                      {getVerdictBadge(rec.verdict)}
                      <span className="wb-data shrink-0 text-ink-600 hidden md:inline">
                        一致{' '}
                        <strong className="text-success">
                          {rec.stats.matchedCount}
                        </strong>
                        {' · '}
                        差异{' '}
                        <strong className="text-danger">
                          {rec.stats.diffCount}
                        </strong>
                        {(rec.stats.exemptedCount ?? 0) > 0 && (
                          <span className="text-ink-500 ml-1">
                            (豁免 {rec.stats.exemptedCount})
                          </span>
                        )}
                      </span>
                      {recordsScope === 'only' && rec.deletedBy && (
                        <span className="wb-meta shrink-0 hidden sm:inline">
                          删除人：{rec.deletedBy}
                        </span>
                      )}
                      <span className="wb-meta shrink-0 hidden sm:inline">
                        {new Date(rec.deletedAt || rec.createdAt).toLocaleString('zh-CN', {
                          month: '2-digit',
                          day: '2-digit',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </span>
                    </button>
                    {!showAllRounds && recordsScope === 'exclude' && hasMultiRound && olderRounds.length > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedPolicies((prev) => ({
                            ...prev,
                            [rec.policyNo]: !prev[rec.policyNo],
                          }))
                        }
                        className="wb-btn-ghost h-7 px-2 text-[12px] text-brand-700 shrink-0"
                        title="展开该合同全部历史复测轮次"
                      >
                        {isExpanded ? (
                          <ChevronDown className="w-3.5 h-3.5" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5" />
                        )}
                        <span className="wb-num">历史({policyRounds.length})</span>
                      </button>
                    )}
                    {recordsScope === 'only' && onRestoreRecord && (
                      <button
                        type="button"
                        disabled={restoringId === rec.id}
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleRestore(rec.id);
                        }}
                        className="wb-btn-secondary h-7 px-2.5 text-[12px] shrink-0"
                      >
                        <RotateCcw className="w-3 h-3" />
                        <span>{restoringId === rec.id ? '恢复中…' : '恢复记录'}</span>
                      </button>
                    )}
                  </div>
                  {!showAllRounds && isExpanded && olderRounds.length > 0 && (
                    <div className="ml-8 mr-2 mb-1.5 rounded-lg border border-border-subtle bg-surface-0/70 divide-y divide-border-subtle">
                      {olderRounds.map((hist) => (
                        <button
                          key={hist.id}
                          type="button"
                          onClick={() => setSelectedId(hist.id)}
                          className="w-full px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-left hover:bg-brand-50/60 text-[12px]"
                        >
                          <div className="flex items-center gap-2">
                            <span className="wb-badge wb-num">第 {hist.roundNo ?? 1} 轮</span>
                            {getVerdictBadge(hist.verdict)}
                            <span className="wb-data text-ink-600">{hist.id}</span>
                          </div>
                          <div className="flex items-center gap-3 wb-meta wb-num">
                            <span>一致 {hist.stats.matchedCount} / 差异 {hist.stats.diffCount}</span>
                            <span>{new Date(hist.createdAt).toLocaleString('zh-CN')}</span>
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </React.Fragment>
              );
            })}
          </div>
        </div>
      )}

      {selectedRecord &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            className="fixed inset-0 z-50 wb-glass-backdrop flex items-center justify-center p-4"
            role="dialog"
            aria-modal="true"
            aria-label="验证记录详情"
            onClick={closeDetail}
          >
          <div
            className="wb-glass-modal text-ink-800 w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 sm:px-6 py-4 border-b border-border-strong/75 flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="wb-data text-[16px] font-semibold text-ink-900">
                    {selectedRecord.policyNo}
                  </span>
                  <span className="wb-badge wb-badge-brand wb-num">
                    第 {selectedRecord.roundNo ?? 1} 轮复测
                  </span>
                  <span className="wb-meta wb-num truncate">{selectedRecord.id}</span>
                  {getSourceBadge(selectedRecord.source)}
                  {getVerifyEngineBadge(selectedRecord.verifyEngine)}
                  {getVerdictBadge(selectedRecord.verdict)}
                  <span className="wb-badge wb-badge-brand">
                    {getModeLabel(selectedRecord.mode).label}
                  </span>
                </div>
                <p className="wb-meta wb-num mt-1">
                  创建: {new Date(selectedRecord.createdAt).toLocaleString('zh-CN')} ·
                  更新: {new Date(selectedRecord.updatedAt).toLocaleString('zh-CN')}
                  {selectedRecord.deletedAt
                    ? ` · 已软删除 (${selectedRecord.deletedBy || '未署名'})`
                    : ''}
                </p>
              </div>

              <div className="flex items-center gap-1.5 flex-wrap">
                <button
                  type="button"
                  onClick={() => void downloadRecordsExport([selectedRecord.id], 'zip')}
                  className="wb-btn-secondary"
                  title="下载带局部截图与明细表的 ZIP 归档包"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>图文 ZIP</span>
                </button>
                <button
                  type="button"
                  onClick={() => void downloadRecordsExport([selectedRecord.id], 'html')}
                  className="wb-btn-ghost"
                  title="下载可离线浏览的带图 HTML 报告"
                >
                  <span>HTML 报告</span>
                </button>
                <button
                  type="button"
                  onClick={() => exportRecordMarkdown(selectedRecord)}
                  className="wb-btn-ghost"
                >
                  <span>MD</span>
                </button>
                {selectedRecord.deletedAt && onRestoreRecord ? (
                  <button
                    type="button"
                    disabled={restoringId === selectedRecord.id}
                    onClick={() => void handleRestore(selectedRecord.id)}
                    className="wb-btn-primary"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>{restoringId === selectedRecord.id ? '恢复中…' : '恢复记录'}</span>
                  </button>
                ) : (
                  <>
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
                  </>
                )}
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

            {selectedRecord.verifyEngine === 'local_ocr_preview' && (
              <div
                role="alert"
                className="mx-5 sm:mx-6 mt-4 flex items-start gap-2 rounded-lg border border-warning-line bg-warning-soft px-3.5 py-2.5 text-[13px] font-medium text-warning"
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  <strong>仅本地 OCR 预览，不作为双版本一致结论</strong>
                  ：该记录包含纯图片页在浏览器内执行的 Tesseract 本地 OCR 结果，请结合人工核验或配置 AI 基座平台复核后再作上线裁定。
                </span>
              </div>
            )}

            <div className="p-5 sm:p-6 space-y-5 overflow-y-auto">
              {editingId === selectedRecord.id && (
                <div className="wb-glass-well p-4 space-y-3">
                  <div className="wb-subtitle">编辑审核结论与备注</div>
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

              <div className="wb-glass-well grid grid-cols-1 sm:grid-cols-2 gap-3 p-4 wb-meta">
                <div>
                  <span className="text-ink-600">审核人员: </span>
                  <span className="text-ink-900">{selectedRecord.reviewer}</span>
                </div>
                <div>
                  <span className="text-ink-600">数据来源: </span>
                  <span className="text-ink-900">{selectedRecord.source === 'BATCH_S3' ? '批量青云S3' : '手工上传'}</span>
                </div>
                <div>
                  <span className="text-ink-600">打印服务提供商 PDF: </span>
                  <span className="wb-data text-ink-900 break-all">
                    {selectedRecord.oldPdfFileName
                      ? `${selectedRecord.oldPdfFileName} (${selectedRecord.oldPdfPageCount}P)`
                      : '未上传'}
                  </span>
                </div>
                <div>
                  <span className="text-ink-600">打印平台 PDF: </span>
                  <span className="wb-data text-ink-900 break-all">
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

              {/* 多轮复测追踪与上一轮差异闭合对比 */}
              {roundDiffLoading ? (
                <div className="wb-glass-well px-3.5 py-2 text-[12px] text-ink-600 flex items-center gap-2">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-600" />
                  <span>正在比对历史复测轮次变化…</span>
                </div>
              ) : (
                roundDiff &&
                roundDiff.historyRounds.length > 1 && (
                  <div className="wb-glass-well p-4 space-y-3" aria-label="多轮复测对比">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="wb-subtitle text-[14px]">
                        同合同多轮复测串联（共 {roundDiff.historyRounds.length} 轮）
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {roundDiff.historyRounds.map((hr) => (
                          <button
                            key={hr.id}
                            type="button"
                            onClick={() => setSelectedId(hr.id)}
                            className={
                              hr.id === selectedRecord.id
                                ? 'wb-chip wb-chip-active wb-num'
                                : 'wb-chip wb-num'
                            }
                          >
                            第 {hr.roundNo} 轮 ({hr.verdict})
                          </button>
                        ))}
                      </div>
                    </div>

                    {roundDiff.previousRoundNo != null && (
                      <div className="space-y-2 border-t border-border-subtle pt-2.5 text-[12px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="wb-meta">
                            相对第 <strong className="wb-num">{roundDiff.previousRoundNo}</strong> 轮演化：
                          </span>
                          <span className="wb-badge wb-badge-success wb-num">
                            已复测关闭 {roundDiff.fixed.length}
                          </span>
                          <span className="wb-badge wb-badge-danger wb-num">
                            仍未修复 {roundDiff.persisting.length}
                          </span>
                          <span className="wb-badge wb-badge-warning wb-num">
                            本轮新增 {roundDiff.new.length}
                          </span>
                          {roundDiff.exempted.length > 0 && (
                            <span className="wb-badge wb-num">
                              已豁免 {roundDiff.exempted.length}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {roundDiff.fixed.map((d) => (
                            <span key={`fix-${d.signature}`} className="wb-badge wb-badge-success">
                              ✓ 已复测关闭：{d.label}
                            </span>
                          ))}
                          {roundDiff.persisting.map((d) => (
                            <span key={`per-${d.signature}`} className="wb-badge wb-badge-danger">
                              • 仍未修复：{d.label}
                            </span>
                          ))}
                          {roundDiff.new.map((d) => (
                            <span key={`new-${d.signature}`} className="wb-badge wb-badge-warning">
                              + 本轮新增：{d.label}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )
              )}

              <div className="wb-glass-card overflow-hidden">
                <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between gap-2">
                  <span className="wb-subtitle">
                    核对快照字段明细 (<span className="wb-num">{selectedRecord.checksSnapshot.length}</span> 项)
                  </span>
                  <span className="wb-data text-ink-600">
                    页覆盖: {selectedRecord.stats.recognizedPages} /{' '}
                    {selectedRecord.stats.totalPages} 页
                  </span>
                </div>
                <div className="overflow-x-auto max-h-96">
                  <table className="wb-table w-full text-left">
                    <thead>
                      <tr>
                        <th>字段</th>
                        <th>旧 PDF</th>
                        <th>新 PDF</th>
                        <th>状态与操作</th>
                        <th>缺陷现场截图</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedRecord.checksSnapshot.map((chk) => {
                        const badge = renderStatusLabel(
                          chk.status,
                          chk.oldPdfValue,
                          chk.newPdfValue
                        );
                        const isExempt = Boolean(chk.exempted);
                        const isDiff = !isExempt && chk.status !== 'MATCH';
                        const oldUrl = evidenceImageUrl(chk.evidenceOldPath);
                        const newUrl = evidenceImageUrl(chk.evidenceNewPath);
                        return (
                          <tr key={chk.fieldKey}>
                            <td className="font-medium text-ink-900">
                              {chk.fieldLabel}
                            </td>
                            <td className="wb-data text-ink-900 break-all max-w-[160px]">
                              {chk.oldPdfValue || '-'}
                            </td>
                            <td className={`wb-data break-all max-w-[160px] ${isDiff ? 'text-danger font-semibold' : 'text-ink-900'}`}>
                              {chk.newPdfValue || '-'}
                            </td>
                            <td>
                              <div className="flex flex-wrap items-center gap-1.5">
                                {isExempt ? (
                                  <span className="wb-badge" title={chk.exemptReason || ''}>
                                    已豁免 · {chk.exemptRuleName || '白名单'}
                                  </span>
                                ) : (
                                  <span
                                    className={`inline-block rounded px-1.5 py-0.5 text-[13px] font-medium ${badge.cls}`}
                                  >
                                    {badge.text}
                                  </span>
                                )}
                                {isDiff && onQuickExempt && (
                                  <QuickExemptControl
                                    draft={{
                                      name: `字段豁免 · ${chk.fieldLabel}`,
                                      ruleType: 'field',
                                      templatePrefix: selectedRecord.productName || '',
                                      fieldKey: chk.fieldKey,
                                      reason: `忽略字段 ${chk.fieldLabel} (${chk.fieldKey}) 差异`,
                                    }}
                                    onSubmit={onQuickExempt}
                                    compact
                                  />
                                )}
                              </div>
                            </td>
                            <td>
                              {oldUrl || newUrl ? (
                                <div className="flex items-center gap-1.5">
                                  {oldUrl && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setLightboxImage({
                                          src: oldUrl,
                                          title: `${selectedRecord.policyNo} · ${chk.fieldLabel}（旧版现场）`,
                                        })
                                      }
                                      className="rounded border border-border-strong overflow-hidden hover:ring-2 hover:ring-brand-600"
                                      title="点击放大查看旧版截图"
                                    >
                                      <img
                                        src={oldUrl}
                                        alt={`${chk.fieldLabel}旧版局部`}
                                        className="h-10 w-16 object-cover"
                                      />
                                    </button>
                                  )}
                                  {newUrl && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        setLightboxImage({
                                          src: newUrl,
                                          title: `${selectedRecord.policyNo} · ${chk.fieldLabel}（新版现场）`,
                                        })
                                      }
                                      className="rounded border border-danger-line overflow-hidden hover:ring-2 hover:ring-brand-600"
                                      title="点击放大查看新版截图"
                                    >
                                      <img
                                        src={newUrl}
                                        alt={`${chk.fieldLabel}新版局部`}
                                        className="h-10 w-16 object-cover"
                                      />
                                    </button>
                                  )}
                                </div>
                              ) : (
                                <span className="wb-meta">—</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              {(selectedRecord.compareDiffsSnapshot?.length ?? 0) > 0 && (() => {
                const allEngineDiffs = selectedRecord.compareDiffsSnapshot || [];
                const activeDiffs = allEngineDiffs.filter((d) => !d.exempted);
                const exemptDiffs = allEngineDiffs.filter((d) => Boolean(d.exempted));
                return (
                  <div className="space-y-2.5">
                    <div className="wb-glass-card overflow-hidden">
                      <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between gap-2">
                        <span className="wb-subtitle flex items-center gap-1.5">
                          <ImageIcon className="w-4 h-4 text-brand-600" />
                          <span>
                            引擎缺陷与固化局部截图（有效 <span className="wb-num">{activeDiffs.length}</span> 项）
                          </span>
                        </span>
                        <span className="wb-meta">缺陷截图长期留存</span>
                      </div>
                      {activeDiffs.length === 0 ? (
                        <div className="p-4 wb-meta">有效引擎差异已全部通过白名单豁免或清零。</div>
                      ) : (
                        <div className="divide-y divide-border-subtle">
                          {activeDiffs.map((ed) => {
                            const oldUrl = evidenceImageUrl(ed.evidenceOldPath);
                            const newUrl = evidenceImageUrl(ed.evidenceNewPath);
                            const box = ed.newBBox || ed.oldBBox;
                            const page = ed.newPage ?? ed.oldPage ?? 1;
                            return (
                              <div key={ed.id} className="p-4 space-y-2.5 text-[13px]">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-2 flex-wrap">
                                    <span className="wb-badge wb-badge-danger">{ed.diffType}</span>
                                    <span className="wb-data text-ink-900">
                                      {ed.fieldLabel || `旧P.${ed.oldPage ?? '-'} / 新P.${ed.newPage ?? '-'}`}
                                    </span>
                                  </div>
                                  {onQuickExempt && (
                                    <QuickExemptControl
                                      draft={
                                        box
                                          ? {
                                              name: `P.${page} 区域豁免`,
                                              ruleType: 'region',
                                              templatePrefix: selectedRecord.productName || '',
                                              page,
                                              x1: Number(Math.max(0, box.x / 100).toFixed(4)),
                                              y1: Number(Math.max(0, box.y / 100).toFixed(4)),
                                              x2: Number(Math.min(1, (box.x + Math.max(box.w, 1)) / 100).toFixed(4)),
                                              y2: Number(Math.min(1, (box.y + Math.max(box.h, 1)) / 100).toFixed(4)),
                                              tolerance: 1,
                                              reason: `台账详情快捷豁免 (${ed.diffType})`,
                                            }
                                          : {
                                              name: `字段/文本豁免`,
                                              ruleType: 'field',
                                              templatePrefix: selectedRecord.productName || '',
                                              fieldKey: (ed.oldText || ed.newText || ed.diffType).slice(0, 60),
                                              reason: `台账详情快捷豁免`,
                                            }
                                      }
                                      onSubmit={onQuickExempt}
                                      compact
                                    />
                                  )}
                                </div>
                                {(ed.oldText || ed.newText) && (
                                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[12px]">
                                    <div className="wb-glass-well px-3 py-2 break-all">
                                      <span className="wb-meta block">旧版内容</span>
                                      <span className="wb-data">{ed.oldText || '—'}</span>
                                    </div>
                                    <div className="rounded-lg border border-danger-line bg-danger-soft/75 px-3 py-2 break-all text-danger">
                                      <span className="text-[11px] block">新版内容</span>
                                      <span className="wb-data">{ed.newText || '—'}</span>
                                    </div>
                                  </div>
                                )}
                                {(oldUrl || newUrl) && (
                                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                                    <div className="space-y-1">
                                      <span className="wb-meta block">旧版局部对比截图 (P.{ed.oldPage ?? '-'})</span>
                                      {oldUrl ? (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setLightboxImage({
                                              src: oldUrl,
                                              title: `${selectedRecord.policyNo} · 旧版局部截图 (P.${ed.oldPage ?? '-'})`,
                                            })
                                          }
                                          className="block w-full rounded-lg border border-border-strong overflow-hidden hover:ring-2 hover:ring-brand-600 bg-surface-0"
                                        >
                                          <img src={oldUrl} alt="旧版局部缺陷截图" className="w-full max-h-44 object-contain" />
                                        </button>
                                      ) : (
                                        <div className="wb-glass-well px-3 py-4 text-center wb-meta">无旧版局部截图</div>
                                      )}
                                    </div>
                                    <div className="space-y-1">
                                      <span className="wb-meta block">新版局部对比截图 (P.{ed.newPage ?? '-'})</span>
                                      {newUrl ? (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setLightboxImage({
                                              src: newUrl,
                                              title: `${selectedRecord.policyNo} · 新版局部截图 (P.${ed.newPage ?? '-'})`,
                                            })
                                          }
                                          className="block w-full rounded-lg border border-danger-line overflow-hidden hover:ring-2 hover:ring-brand-600 bg-surface-0"
                                        >
                                          <img src={newUrl} alt="新版局部缺陷截图" className="w-full max-h-44 object-contain" />
                                        </button>
                                      ) : (
                                        <div className="wb-glass-well px-3 py-4 text-center wb-meta">无新版局部截图</div>
                                      )}
                                    </div>
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    {exemptDiffs.length > 0 && (
                      <div className="wb-glass-well overflow-hidden">
                        <button
                          type="button"
                          onClick={() => setShowExemptedDetail((s) => !s)}
                          className="w-full px-4 py-2.5 flex items-center justify-between text-[13px] text-ink-700"
                        >
                          <span>已豁免差异（{exemptDiffs.length} 项，不计入阻断裁定）</span>
                          <span className="wb-meta text-brand-700">
                            {showExemptedDetail ? '收起' : '展开审计'}
                          </span>
                        </button>
                        {showExemptedDetail && (
                          <div className="border-t border-border-subtle divide-y divide-border-subtle p-3 space-y-2 text-[12px]">
                            {exemptDiffs.map((ed) => (
                              <div key={ed.id} className="pt-2 first:pt-0">
                                <span className="wb-badge mr-2">已豁免 · {ed.exemptRuleName || '白名单'}</span>
                                <span className="wb-meta">{ed.exemptReason}</span>
                                <div className="wb-data text-ink-600 mt-0.5">
                                  旧：{ed.oldText || '—'} ｜ 新：{ed.newText || '—'}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })()}
            </div>
          </div>
        </div>,
          document.body
        )}

      {lightboxImage &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            className="fixed inset-0 z-[60] wb-glass-backdrop flex items-center justify-center p-4"
            role="dialog"
            aria-modal="true"
            aria-label="局部截图放大预览"
            onClick={() => setLightboxImage(null)}
          >
            <div
              className="wb-glass-modal max-w-3xl w-full p-4 space-y-3"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="wb-subtitle text-[15px]">{lightboxImage.title}</span>
                <button
                  type="button"
                  onClick={() => setLightboxImage(null)}
                  className="wb-btn-ghost"
                  aria-label="关闭预览"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="rounded-lg border border-border-subtle bg-surface-0 p-2 max-h-[75vh] overflow-auto">
                <img
                  src={lightboxImage.src}
                  alt={lightboxImage.title}
                  className="w-full h-auto object-contain mx-auto"
                />
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
};
