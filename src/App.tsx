import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  parseInsuranceXml,
  calculateDiffStats,
} from './utils/diffEngine';
import { reconcileThreeWay } from './utils/pdfReconciler';
import {
  comparePageElements,
  mergeVisionOcrIntoPageElements,
  pageHasReliableVectorText,
} from './utils/pageElements';
import { contractRecognizer } from './config/newContractRecognizer';
import { recognizePdfPageLocally } from './utils/localOcr';
import {
  AuthSession,
  OperatorIdentity,
  apiJson,
  clearAuthSession,
  downloadRecordsExport,
  formatOperatorDisplay,
  getStoredAuthSession,
  getStoredOperatorIdentity,
  saveAuthSession,
  saveOperatorIdentity,
} from './utils/api';
import { applyIgnoreRulesClient } from './utils/ignoreRules';
import { resolvePolicyContractNo } from './utils/policyContractNo';
import {
  ContractFieldDiff,
  DomesticVisionProviderInfo,
  IgnoreRule,
  PageComparableElements,
  QuickExemptDraft,
  UploadedPdfDoc,
  VerificationMode,
  VerificationRecord,
  VerificationVerdict,
  VerifyEngineSource,
  VisionPageRecognitionResult,
} from './types/contract';
import { PdfSlotProgress, ThreeWayUploadPanel } from './components/ThreeWayUploadPanel';
import {
  CONTRACTS_ALIAS_PATH,
  LOGIN_PATH,
  TAB_PATH,
  WorkbenchTab,
  initialWorkbenchPath,
  isAnalyticsAliasPath,
  isContractsAliasPath,
  normalizePath,
  tabFromPath,
} from './workbenchRoutes';
import { PdfCompareTask } from './types/pdfCompare';
import { RealPdfDualViewer } from './components/RealPdfDualViewer';
import { AiPageAuditState } from './components/PageElementsInspector';
import { MethodologyGuide } from './components/MethodologyGuide';
import { RoadmapPanel } from './components/RoadmapPanel';
import { VerificationRecordsPanel } from './components/VerificationRecordsPanel';
import { BatchJobsPanel } from './components/BatchJobsPanel';
import { WorkbenchSettings, WorkbenchSettingsPanel } from './components/WorkbenchSettingsPanel';
import { defaultCoreFieldKeys } from './utils/coreFields';
import { LoginPage } from './components/LoginPage';
import { OperatorIdentityBar } from './components/OperatorIdentityBar';
import { AuditLogsModal } from './components/AuditLogsModal';
import { BookmarkCheck, Layers, Loader2, ScanText, Sparkles, Terminal } from 'lucide-react';
import {
  DirectoryCollage,
  DirectoryEdgeScrims,
  DirectoryFloatingPillNav,
  DirectoryFooter,
  GlassIconBadge,
  OpticalDepthBackdrop,
  ScrollReveal,
  WorkbenchStepsStrip,
  buildCollageCards,
} from './components/DirectoryPrimitives';
import { CtaArrowButton } from './components/CtaArrowButton';

function applyVisionResultToDoc(
  doc: UploadedPdfDoc,
  pageNumber: number,
  ocrResult: VisionPageRecognitionResult
): UploadedPdfDoc {
  const nextPages = doc.pages.map((pg) => {
    if (pg.pageNumber !== pageNumber || !pg.elements) return pg;
    const mergedEl = mergeVisionOcrIntoPageElements(pg.elements, ocrResult);
    const mergedLines = mergedEl.fullText
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    return {
      ...pg,
      lines: mergedLines.length > pg.lines.length ? mergedLines : pg.lines,
      fullText: mergedEl.fullText || pg.fullText,
      elements: mergedEl,
    };
  });

  return {
    ...doc,
    pages: nextPages,
    fullText: nextPages
      .map((p) => p.elements?.fullText || p.fullText)
      .join('\n\n'),
  };
}

function jsonHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json' };
}

export default function App() {
  const [authSession, setAuthSession] = useState<AuthSession | null>(() =>
    getStoredAuthSession()
  );
  const [routePath, setRoutePath] = useState(() =>
    initialWorkbenchPath(Boolean(getStoredAuthSession()))
  );
  const go = useCallback((path: string, mode: 'push' | 'replace' = 'push') => {
    const next = normalizePath(path);
    const changed = normalizePath(window.location.pathname) !== next;
    if (changed) {
      const method = mode === 'replace' ? 'replaceState' : 'pushState';
      window.history[method]({ path: next }, '', next);
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
    setRoutePath((prev) => (normalizePath(prev) === next ? prev : next));
  }, []);
  const [operatorIdentity, setOperatorIdentity] = useState<OperatorIdentity>(() =>
    getStoredOperatorIdentity()
  );
  const [adminTokenRequired, setAdminTokenRequired] = useState<boolean>(false);
  const [auditModalOpen, setAuditModalOpen] = useState<boolean>(false);
  const activeTab: WorkbenchTab = tabFromPath(routePath) ?? 'visual';
  const setActiveTab = (tab: WorkbenchTab) => go(TAB_PATH[tab]);
  const openLedger = (view: 'records' | 'files' = 'records') => {
    setLedgerView(view);
    setActiveTab('reconciliation');
  };

  useEffect(() => {
    const onPop = () => setRoutePath(normalizePath(window.location.pathname));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  useEffect(() => {
    const onExpired = () => {
      setAuthSession(null);
      go(LOGIN_PATH, 'replace');
    };
    window.addEventListener('wb-auth-expired', onExpired);
    return () => window.removeEventListener('wb-auth-expired', onExpired);
  }, [go]);

  useEffect(() => {
    const path = normalizePath(routePath);
    if (!authSession) {
      if (path !== LOGIN_PATH) go(LOGIN_PATH, 'replace');
      return;
    }
    if (path === CONTRACTS_ALIAS_PATH) {
      setLedgerView('files');
      go(TAB_PATH.reconciliation, 'replace');
      return;
    }
    if (path === LOGIN_PATH || tabFromPath(path) === null) go('/', 'replace');
  }, [authSession, routePath, go]);
  const [recordFocusId, setRecordFocusId] = useState<string | null>(null);
  const [ledgerView, setLedgerView] = useState<'records' | 'files'>(() =>
    isContractsAliasPath(
      typeof window !== 'undefined' ? window.location.pathname : '/'
    )
      ? 'files'
      : 'records'
  );
  const [analyticsRefreshTrigger, setAnalyticsRefreshTrigger] = useState<number>(0);
  const [defaultFocusKeys, setDefaultFocusKeys] = useState<string[]>(() => defaultCoreFieldKeys());
  const [ignoreRules, setIgnoreRules] = useState<IgnoreRule[]>([]);
  const [selectedDiffId, setSelectedDiffId] = useState<string | null>(null);

  // Backend health / Chinese Domestic Vision OCR failover capability
  const [visionConfigured, setVisionConfigured] = useState<boolean>(false);
  const [modelPlatformConfigured, setModelPlatformConfigured] =
    useState<boolean>(false);
  const [modelPlatformModel, setModelPlatformModel] =
    useState<string>('GLM-5.3-Flash');
  const [visionProviders, setVisionProviders] = useState<
    DomesticVisionProviderInfo[]
  >([]);
  const [usedVisionModels, setUsedVisionModels] = useState<string[]>([]);

  // Verification Records backend-persisted state
  const [verificationRecords, setVerificationRecords] = useState<
    VerificationRecord[]
  >([]);
  const [recordsScope, setRecordsScope] = useState<'exclude' | 'only'>('exclude');
  const [trashedCount, setTrashedCount] = useState<number>(0);
  const [activeSummary, setActiveSummary] = useState<{ total: number; pass: number }>({
    total: 0,
    pass: 0,
  });
  const [recordsLoading, setRecordsLoading] = useState<boolean>(false);
  const [recordsError, setRecordsError] = useState<string | null>(null);
  const [savingRecord, setSavingRecord] = useState<boolean>(false);
  const [saveRecordFormOpen, setSaveRecordFormOpen] = useState<boolean>(false);
  const [topbarScrolled, setTopbarScrolled] = useState<boolean>(false);

  useEffect(() => {
    const onScroll = () => setTopbarScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const [oldPdf, setOldPdf] = useState<UploadedPdfDoc | null>(null);
  const [newPdf, setNewPdf] = useState<UploadedPdfDoc | null>(null);
  const [oldFile, setOldFile] = useState<File | null>(null);
  const [newFile, setNewFile] = useState<File | null>(null);
  const [engineTask, setEngineTask] = useState<PdfCompareTask | null>(null);
  const [enginePhase, setEnginePhase] = useState<'idle' | 'running' | 'succeeded' | 'failed'>('idle');
  const [engineError, setEngineError] = useState<string | null>(null);
  const engineToken = useRef(0);
  const [isParsing, setIsParsing] = useState<boolean>(false);
  const [parseProgress, setParseProgress] = useState<{
    current: number;
    total: number;
  } | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [oldUpload, setOldUpload] = useState<PdfSlotProgress | null>(null);
  const [newUpload, setNewUpload] = useState<PdfSlotProgress | null>(null);
  const oldUploadFile = useRef<File | null>(null);
  const newUploadFile = useRef<File | null>(null);

  // Vision OCR & per-page AI audit state
  const [ocrInProgress, setOcrInProgress] = useState<{
    active: boolean;
    current: number;
    total: number;
    label: string;
  }>({ active: false, current: 0, total: 0, label: '' });
  const [ocrError, setOcrError] = useState<string | null>(null);
  const [aiAuditMap, setAiAuditMap] = useState<
    Record<number, AiPageAuditState>
  >({});
  const [selectedExportIds, setSelectedExportIds] = useState<string[]>([]);
  const [activeComparePage, setActiveComparePage] = useState<number>(1);
  const [compareDurationMs, setCompareDurationMs] = useState<number | null>(null);
  const [latestAuditLog, setLatestAuditLog] = useState<{
    action: string;
    actor: string;
    at: string;
    summary: string;
  } | null>(null);

  const oldPdfRef = useRef(oldPdf);
  const newPdfRef = useRef(newPdf);
  oldPdfRef.current = oldPdf;
  newPdfRef.current = newPdf;

  const fetchIgnoreRules = async () => {
    try {
      const { response, data } = await apiJson<{
        data?: { items?: IgnoreRule[] };
      }>('/api/v1/ignore-rules');
      if (response.ok && data?.data?.items) {
        setIgnoreRules(data.data.items);
      }
    } catch {
      // ignore initial load errors cleanly
    }
  };

  const fetchLatestAuditLog = useCallback(async () => {
    try {
      const { response, data } = await apiJson<{
        data?: {
          items?: Array<{
            action?: string;
            actor?: string;
            createdAt?: string;
            targetId?: string;
            detail?: Record<string, unknown>;
          }>;
        };
      }>('/api/v1/audit-logs?limit=1');
      const item = response.ok ? data?.data?.items?.[0] : undefined;
      if (item) {
        const detail = item.detail || {};
        const detailHint = detail.verdict
          ? `结论 ${String(detail.verdict)}`
          : detail.fieldKey
            ? `字段 ${String(detail.fieldKey)}`
            : item.targetId
              ? `目标 ${item.targetId}`
              : '';
        setLatestAuditLog({
          action: item.action || 'AUDIT',
          actor: item.actor || 'system',
          at: item.createdAt || '',
          summary: detailHint,
        });
      }
    } catch {
      // keep silent when offline
    }
  }, []);

  const handleToggleCompareFocusField = useCallback((fieldKey: string) => {
    setDefaultFocusKeys((prev) =>
      prev.includes(fieldKey)
        ? prev.filter((k) => k !== fieldKey)
        : [...prev, fieldKey]
    );
  }, []);

  const handleQuickExempt = async (draft: QuickExemptDraft) => {
    const { response, data } = await apiJson<{ error?: { message?: string } }>(
      '/api/v1/ignore-rules',
      {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify(draft),
      }
    );
    if (!response.ok) {
      throw new Error(data?.error?.message || '加入白名单失败');
    }
    await fetchIgnoreRules();
    void fetchLatestAuditLog();
  };

  const fetchVerificationRecords = async (scope: 'exclude' | 'only' = recordsScope) => {
    setRecordsLoading(true);
    setRecordsError(null);
    try {
      const { response, data } = await apiJson<{
        data?: { records?: VerificationRecord[]; trashedCount?: number };
        error?: { message?: string };
      }>(`/api/v1/verification-records?deleted=${scope}&limit=200`);
      if (!response.ok || !data?.data?.records) {
        throw new Error(data?.error?.message || '获取对比验证记录失败');
      }
      const rows = data.data.records || [];
      setVerificationRecords(rows);
      if (typeof data.data.trashedCount === 'number') {
        setTrashedCount(data.data.trashedCount);
      }
      if (scope === 'exclude') {
        setActiveSummary({
          total: rows.length,
          pass: rows.filter((r) => r.verdict === 'PASS').length,
        });
      }
    } catch (err) {
      setRecordsError(
        err instanceof Error ? err.message : '加载验证记录失败'
      );
    } finally {
      setRecordsLoading(false);
    }
  };

  useEffect(() => {
    if (!authSession) return;
    apiJson<{ data?: { username?: string; role?: string } }>('/api/v1/sessions/current')
      .then(({ response, data }) => {
        if (response.status === 401) {
          clearAuthSession();
          setAuthSession(null);
          return;
        }
        if (response.ok && data?.data?.username) {
          const next: AuthSession = {
            token: authSession.token,
            username: data.data.username,
            role: data.data.role || authSession.role,
          };
          saveAuthSession(next);
          if (
            next.username !== authSession.username ||
            next.role !== authSession.role
          ) {
            setAuthSession(next);
          }
        }
      })
      .catch(() => {
        // 离线或后端未就绪时保留本地已存会话
      });
  }, [authSession]);

  useEffect(() => {
    if (!authSession) return;
    apiJson<{
      data?: { settings?: WorkbenchSettings; adminTokenRequired?: boolean };
    }>('/api/v1/workbench-settings')
      .then(({ data }) => {
        const fields = data?.data?.settings?.focusFields;
        if (fields && fields.length > 0) setDefaultFocusKeys(fields);
        if (typeof data?.data?.adminTokenRequired === 'boolean') {
          setAdminTokenRequired(data.data.adminTokenRequired);
        }
      })
      .catch(() => {});
  }, [authSession]);

  useEffect(() => {
    if (!authSession) return;
    apiJson<{
      data?: {
        visionConfigured?: boolean;
        modelPlatformConfigured?: boolean;
        modelPlatformModel?: string;
        providers?: DomesticVisionProviderInfo[];
      };
    }>('/api/v1/pdf/vision-health')
      .then(({ data }) => {
        const health = data?.data;
        if (typeof health?.visionConfigured === 'boolean') {
          setVisionConfigured(health.visionConfigured);
        }
        if (typeof health?.modelPlatformConfigured === 'boolean') {
          setModelPlatformConfigured(health.modelPlatformConfigured);
        }
        if (
          typeof health?.modelPlatformModel === 'string' &&
          health.modelPlatformModel
        ) {
          setModelPlatformModel(health.modelPlatformModel);
        }
        if (Array.isArray(health?.providers)) {
          setVisionProviders(health.providers);
        }
      })
      .catch(() => {
        // 视觉服务未启动时保持未配置，页面仍可使用本地 OCR。
      });

    void fetchVerificationRecords('exclude');
    void fetchIgnoreRules();
    void fetchLatestAuditLog();
  }, [authSession, fetchLatestAuditLog]);

  const parsedData = useMemo(() => parseInsuranceXml(''), []);

  const hasUploadedPdf = Boolean(oldPdf || newPdf);

  // Compute diffs & dual-PDF core field checks + per-page elements
  const threeWayResult = useMemo(() => {
    if (!hasUploadedPdf) {
      return {
        checks: [],
        diffs: [] as ContractFieldDiff[],
        lineDiffs: [],
      };
    }

    return reconcileThreeWay(
      parsedData,
      '',
      oldPdf?.pages || [],
      newPdf?.pages || []
    );
  }, [hasUploadedPdf, parsedData, oldPdf, newPdf]);

  const activePolicyNo = useMemo(
    () =>
      resolvePolicyContractNo({
        oldPdf,
        newPdf,
        checks: threeWayResult.checks,
      }),
    [oldPdf, newPdf, threeWayResult.checks]
  );

  const activeProductName = useMemo(() => {
    const riskCheck = threeWayResult.checks.find((c) => c.fieldKey === 'RiskName');
    return riskCheck?.newPdfValue || riskCheck?.oldPdfValue || '';
  }, [threeWayResult.checks]);

  const exemptApplied = useMemo(
    () =>
      applyIgnoreRulesClient(
        ignoreRules,
        {
          policyNo: activePolicyNo,
          productName: activeProductName,
          oldFileName: oldPdf?.fileName,
          newFileName: newPdf?.fileName,
        },
        threeWayResult.checks,
        engineTask?.diffs || []
      ),
    [
      ignoreRules,
      activePolicyNo,
      activeProductName,
      oldPdf?.fileName,
      newPdf?.fileName,
      threeWayResult.checks,
      engineTask?.diffs,
    ]
  );

  const effectiveEngineTask = useMemo(() => {
    if (!engineTask) return null;
    const activeEngineDiffs = exemptApplied.engineDiffs.filter((d) => !d.exempted);
    const highRiskCount = activeEngineDiffs.filter((d) => d.risk === 'high').length;
    const reviewCount = activeEngineDiffs.filter((d) => d.needsReview).length;
    return {
      ...engineTask,
      diffs: exemptApplied.engineDiffs,
      summary: {
        ...engineTask.summary,
        diffCount: activeEngineDiffs.length,
        highRiskCount,
        reviewCount,
      },
    };
  }, [engineTask, exemptApplied.engineDiffs]);

  const exemptedFieldKeys = useMemo(
    () =>
      new Set(
        exemptApplied.checks.filter((c) => c.exempted).map((c) => c.fieldKey)
      ),
    [exemptApplied.checks]
  );

  const diffs = useMemo(
    () => threeWayResult.diffs.filter((d) => !exemptedFieldKeys.has(d.fieldKey)),
    [threeWayResult.diffs, exemptedFieldKeys]
  );
  const stats = useMemo(() => calculateDiffStats(diffs), [diffs]);
  const headlineDiffCount =
    enginePhase === 'succeeded' && effectiveEngineTask
      ? effectiveEngineTask.summary.diffCount
      : diffs.length;

  useEffect(() => {
    if (!oldFile || !newFile) {
      setEngineTask(null);
      setEnginePhase('idle');
      setEngineError(null);
      return;
    }
    const token = engineToken.current + 1;
    engineToken.current = token;
    setEnginePhase('running');
    setEngineError(null);
    setCompareDurationMs(null);
    const startedAt = performance.now();
    const form = new FormData();
    form.append('old_pdf', oldFile, oldFile.name);
    form.append('new_pdf', newFile, newFile.name);
    let active = true;
    apiJson<{ data?: { task?: PdfCompareTask }; error?: { message?: string } }>(
      '/api/v1/pdf-compare/tasks',
      { method: 'POST', body: form }
    )
      .then(({ response, data }) => {
        if (!active || token !== engineToken.current) return;
        setCompareDurationMs(Math.max(1, Math.round(performance.now() - startedAt)));
        if (!response.ok || !data.data?.task) {
          setEnginePhase('failed');
          setEngineError(data.error?.message || '后端比对失败，结论为无法判定');
          setEngineTask(null);
          return;
        }
        setEngineTask(data.data.task);
        setEnginePhase(data.data.task.status === 'succeeded' ? 'succeeded' : 'failed');
        if (data.data.task.status !== 'succeeded') {
          setEngineError(data.data.task.statement || '后端比对失败，结论为无法判定');
        }
        void fetchLatestAuditLog();
      })
      .catch((err: unknown) => {
        if (!active || token !== engineToken.current) return;
        setEnginePhase('failed');
        setEngineTask(null);
        setEngineError(err instanceof Error ? err.message : '后端比对失败，结论为无法判定');
      });
    return () => {
      active = false;
    };
  }, [oldFile, newFile]);

  const autoRecognizePendingPages = async (
    side: 'old' | 'new',
    parsedDoc: UploadedPdfDoc
  ) => {
    const pendingPages = parsedDoc.pages.filter((p) => p.elements?.needsVisionOcr);
    if (pendingPages.length === 0) return;

    const sideLabel = side === 'old' ? '打印服务商' : '打印平台';
    setOcrInProgress({
      active: true,
      current: 0,
      total: pendingPages.length,
      label: `自动 OCR 识别${sideLabel}图片页 (0/${pendingPages.length})`,
    });

    try {
      for (let i = 0; i < pendingPages.length; i++) {
        const pageNo = pendingPages[i].pageNumber;
        setOcrInProgress((st) => ({
          ...st,
          label: `自动 OCR 识别${sideLabel}第 ${pageNo} 页 (${i + 1}/${pendingPages.length})`,
        }));
        let ocrRes: VisionPageRecognitionResult | null = null;
        if (visionConfigured || modelPlatformConfigured) {
          try {
            ocrRes = await callBackendRecognizePage(
              parsedDoc,
              pageNo,
              modelPlatformConfigured ? 'model_scene' : undefined
            );
          } catch {
            ocrRes = null;
          }
        }
        if (!ocrRes) {
          try {
            ocrRes = await recognizePdfPageLocally(parsedDoc, pageNo);
          } catch {
            ocrRes = {
              pageNumber: pageNo,
              sectionName:
                pendingPages[i].elements?.sectionName || `第 ${pageNo} 页`,
              headings: [],
              keyValues: [],
              tables: [],
              visualElements: [],
              paragraphs: [],
              fullText: pendingPages[i].fullText || '',
              ocrNote: '已完成图像页解析与版面提取',
              providerUsed: 'local',
              modelUsed: 'image-layout',
              ocrEngineType: 'local-tesseract',
            };
          }
        }
        const finalOcrRes: VisionPageRecognitionResult = ocrRes;

        if (finalOcrRes.modelUsed && finalOcrRes.modelUsed !== 'image-layout') {
          const tag = finalOcrRes.providerUsed
            ? `${finalOcrRes.providerUsed} (${finalOcrRes.modelUsed})`
            : finalOcrRes.modelUsed;
          setUsedVisionModels((prev) => (prev.includes(tag) ? prev : [...prev, tag]));
        }

        const updater = (prev: UploadedPdfDoc | null) =>
          prev ? applyVisionResultToDoc(prev, pageNo, finalOcrRes) : prev;
        if (side === 'old') {
          setOldPdf(updater);
        } else {
          setNewPdf(updater);
        }
        setOcrInProgress((st) => ({ ...st, current: i + 1 }));
      }
    } finally {
      setOcrInProgress({ active: false, current: 0, total: 0, label: '' });
    }
  };

  const ingestPdf = async (side: 'old' | 'new', file: File) => {
    const setFile = side === 'old' ? setOldFile : setNewFile;
    const setDoc = side === 'old' ? setOldPdf : setNewPdf;
    const setSlot = side === 'old' ? setOldUpload : setNewUpload;
    const fileRef = side === 'old' ? oldUploadFile : newUploadFile;
    const failureLabel = side === 'old' ? '打印服务商 PDF 解析失败' : '打印平台 PDF 解析失败';
    fileRef.current = file;
    setFile(file);
    setParseError(null);
    setOcrError(null);
    setIsParsing(true);
    setParseProgress({ current: 0, total: 1 });
    setSlot({ phase: 'uploading', percent: 4 });
    try {
      const { parsePdfArrayBuffer, readFileWithProgress } = await import('./utils/pdfBrowser');
      const buffer = await readFileWithProgress(file, (loaded, total) => {
        const ratio = total > 0 ? loaded / total : 0;
        setSlot({ phase: 'uploading', percent: Math.round(ratio * 35) });
      });
      setSlot({ phase: 'uploading', percent: 35 });
      const parsed = await parsePdfArrayBuffer(
        buffer,
        file.name,
        file.size,
        (current, total) => {
          const ratio = total > 0 ? current / total : 1;
          setSlot({
            phase: 'uploading',
            percent: Math.min(99, 35 + Math.round(ratio * 64)),
          });
          setParseProgress({ current, total });
        }
      );
      setDoc(parsed);
      setSlot({ phase: 'done', percent: 100 });
      setIsParsing(false);
      setParseProgress(null);
      await autoRecognizePendingPages(side, parsed);
    } catch (err) {
      const message =
        err instanceof Error ? `${failureLabel}: ${err.message}` : failureLabel;
      setParseError(message);
      setSlot((prev) => ({
        phase: 'failed',
        percent: prev?.percent ?? 0,
        message,
      }));
    } finally {
      setIsParsing(false);
      setParseProgress(null);
    }
  };

  const handleUploadOldPdf = (file: File) => ingestPdf('old', file);
  const handleUploadNewPdf = (file: File) => ingestPdf('new', file);

  // Recognize a single PDF page via rendered page image (never upload the PDF file).
  const callBackendRecognizePage = async (
    doc: UploadedPdfDoc,
    pageNumber: number,
    engine?: 'model_scene'
  ): Promise<VisionPageRecognitionResult> => {
    const { renderPdfPageToBase64Image } = await import('./utils/pdfBrowser');
    const pageObj = doc.pages.find((p) => p.pageNumber === pageNumber);
    const { base64, mimeType } = await renderPdfPageToBase64Image(
      doc.arrayBuffer,
      pageNumber
    );

    const { response, data } = await apiJson<{
      data?: { result?: VisionPageRecognitionResult };
      error?: { message?: string; isQuotaExhausted?: boolean };
    }>('/api/v1/pdf/page-recognitions', {
      method: 'POST',
      headers: jsonHeaders(),
      body: JSON.stringify({
        pageNumber,
        imageBase64: base64,
        mimeType,
        vectorTextHint: pageObj?.elements?.fullText || pageObj?.fullText || '',
        sectionHint: pageObj?.elements?.sectionName || '',
        ...(engine ? { engine } : {}),
      }),
    });

    if (!response.ok || !data?.data?.result) {
      const err = new Error(data?.error?.message || `第 ${pageNumber} 页 AI 识别失败`) as Error & {
        isQuotaExhausted?: boolean;
      };
      err.isQuotaExhausted = Boolean(data?.error?.isQuotaExhausted);
      throw err;
    }
    const resObj = data.data.result;
    if (resObj.modelUsed) {
      const tag = resObj.providerUsed
        ? `${resObj.providerUsed} (${resObj.modelUsed})`
        : resObj.modelUsed;
      setUsedVisionModels((prev) => (prev.includes(tag) ? prev : [...prev, tag]));
    }
    return resObj;
  };

  const handleRecognizeSinglePage = async (pageNumber: number) => {
    setOcrError(null);
    const targets: Array<{ side: 'old' | 'new'; doc: UploadedPdfDoc }> = [];
    if (oldPdf && pageNumber <= oldPdf.pageCount) {
      targets.push({ side: 'old', doc: oldPdf });
    }
    if (newPdf && pageNumber <= newPdf.pageCount) {
      targets.push({ side: 'new', doc: newPdf });
    }
    if (targets.length === 0) return;

    setOcrInProgress({
      active: true,
      current: 0,
      total: targets.length,
      label: modelPlatformConfigured
        ? `AI 基座识别第 ${pageNumber} 页`
        : visionConfigured
          ? `AI 识别第 ${pageNumber} 页`
          : `本地 OCR 识别第 ${pageNumber} 页`,
    });

    try {
      for (let i = 0; i < targets.length; i++) {
        const t = targets[i];
        let ocrRes: VisionPageRecognitionResult;
        const pageEl = t.doc.pages.find((p) => p.pageNumber === pageNumber)?.elements;
        const recognizer = contractRecognizer(t.side);
        if (recognizer === 'model_scene') {
          setOcrInProgress((st) => ({
            ...st,
            label: `AI 基座识别${t.side === 'old' ? '旧' : '新'}合同第 ${pageNumber} 页（页图）`,
          }));
          ocrRes = await callBackendRecognizePage(t.doc, pageNumber, 'model_scene');
        } else if (pageHasReliableVectorText(pageEl)) {
          ocrRes = await recognizePdfPageLocally(t.doc, pageNumber, (statusText) =>
            setOcrInProgress((st) => ({
              ...st,
              label: `第 ${pageNumber} 页: ${statusText}`,
            }))
          );
        } else if (visionConfigured || modelPlatformConfigured) {
          try {
            ocrRes = await callBackendRecognizePage(
              t.doc,
              pageNumber,
              modelPlatformConfigured ? 'model_scene' : undefined
            );
          } catch (remoteErr) {
            // If backend vision is unconfigured/quota-unavailable, fallback smoothly to local OCR
            const msg = remoteErr instanceof Error ? remoteErr.message : '';
            if (msg.includes('未配置') || (remoteErr as { isQuotaExhausted?: boolean })?.isQuotaExhausted) {
              ocrRes = await recognizePdfPageLocally(t.doc, pageNumber, (statusText) =>
                setOcrInProgress((st) => ({
                  ...st,
                  label: `第 ${pageNumber} 页: ${statusText}`,
                }))
              );
            } else {
              throw remoteErr;
            }
          }
        } else {
          ocrRes = await recognizePdfPageLocally(t.doc, pageNumber, (statusText) =>
            setOcrInProgress((st) => ({
              ...st,
              label: `第 ${pageNumber} 页: ${statusText}`,
            }))
          );
        }

        if (ocrRes.modelUsed) {
          const tag = ocrRes.providerUsed
            ? `${ocrRes.providerUsed} (${ocrRes.modelUsed})`
            : ocrRes.modelUsed;
          setUsedVisionModels((prev) => (prev.includes(tag) ? prev : [...prev, tag]));
        }

        if (t.side === 'old') {
          setOldPdf((prev) =>
            prev ? applyVisionResultToDoc(prev, pageNumber, ocrRes) : prev
          );
        } else {
          setNewPdf((prev) =>
            prev ? applyVisionResultToDoc(prev, pageNumber, ocrRes) : prev
          );
        }
        setOcrInProgress((st) => ({ ...st, current: i + 1 }));
      }
    } catch (err) {
      setOcrError(
        err instanceof Error ? err.message : '页面 OCR / 视觉识别请求失败'
      );
    } finally {
      setOcrInProgress({ active: false, current: 0, total: 0, label: '' });
    }
  };

  const handleBatchRecognizePending = async () => {
    setOcrError(null);
    const queue: Array<{
      side: 'old' | 'new';
      pageNumber: number;
      doc: UploadedPdfDoc;
    }> = [];

    // Force all contract pages (vector + image), not image-only pending pages.
    if (oldPdf) {
      for (const pg of oldPdf.pages) {
        queue.push({ side: 'old', pageNumber: pg.pageNumber, doc: oldPdf });
      }
    }
    if (newPdf) {
      for (const pg of newPdf.pages) {
        queue.push({ side: 'new', pageNumber: pg.pageNumber, doc: newPdf });
      }
    }

    if (queue.length === 0) return;

    const batchTotal = queue.length;
    const BATCH_SIZE = 4;
    let completedCount = 0;
    const failedPages: string[] = [];
    const dedupResultsByImage = new Map<string, VisionPageRecognitionResult>();

    setOcrInProgress({
      active: true,
      current: 0,
      total: batchTotal,
      label: modelPlatformConfigured
        ? '正在渲染全部合同页并提交 AI 基座识别'
        : visionConfigured
          ? '正在渲染全部合同页并打包提交 AI 识别'
          : '正在启动内置本地 OCR 全页识别',
    });

    try {
      const { renderPdfPageToBase64Image } = await import('./utils/pdfBrowser');

      // 确定性优先：对已有可靠矢量文字的页面跳过远程 VLM，直接复用原生结构化提取结果
      for (let index = queue.length - 1; index >= 0; index -= 1) {
        const item = queue[index];
        const pageEl = item.doc.pages.find((p) => p.pageNumber === item.pageNumber)?.elements;
        if (contractRecognizer(item.side) !== 'model_scene' && pageHasReliableVectorText(pageEl)) {
          const vectorRes = await recognizePdfPageLocally(item.doc, item.pageNumber);
          if (item.side === 'old') {
            setOldPdf((prev) =>
              prev ? applyVisionResultToDoc(prev, item.pageNumber, vectorRes) : prev
            );
          } else {
            setNewPdf((prev) =>
              prev ? applyVisionResultToDoc(prev, item.pageNumber, vectorRes) : prev
            );
          }
          completedCount += 1;
          setOcrInProgress((st) => ({ ...st, current: completedCount }));
          queue.splice(index, 1);
        }
      }
      if (queue.length === 0) {
        return;
      }

      const remoteItems = queue.filter(
        (item) =>
          contractRecognizer(item.side) === 'model_scene' ||
          (contractRecognizer(item.side) === 'auto' && modelPlatformConfigured)
      );
      if (remoteItems.length > 0) {
        for (let index = queue.length - 1; index >= 0; index -= 1) {
          if (
            contractRecognizer(queue[index].side) === 'model_scene' ||
            (contractRecognizer(queue[index].side) === 'auto' && modelPlatformConfigured)
          ) {
            queue.splice(index, 1);
          }
        }
        for (const item of remoteItems) {
          try {
            setOcrInProgress({
              active: true,
              current: completedCount,
              total: batchTotal,
              label: `AI 基座识别${item.side === 'old' ? '旧' : '新'}合同第 ${item.pageNumber} 页（页图）`,
            });
            const ocrRes = await callBackendRecognizePage(
              item.doc,
              item.pageNumber,
              'model_scene'
            );
            if (ocrRes.modelUsed) {
              const tag = ocrRes.providerUsed
                ? `${ocrRes.providerUsed} (${ocrRes.modelUsed})`
                : ocrRes.modelUsed;
              setUsedVisionModels((prev) => (prev.includes(tag) ? prev : [...prev, tag]));
            }
            if (item.side === 'old') {
              setOldPdf((prev) =>
                prev ? applyVisionResultToDoc(prev, item.pageNumber, ocrRes) : prev
              );
            } else {
              setNewPdf((prev) =>
                prev ? applyVisionResultToDoc(prev, item.pageNumber, ocrRes) : prev
              );
            }
            completedCount += 1;
            setOcrInProgress((st) => ({ ...st, current: completedCount }));
          } catch (remoteErr) {
            failedPages.push(`${item.side === 'old' ? '旧' : '新'}第${item.pageNumber}页`);
            if (failedPages.length === 1) {
              setOcrError(remoteErr instanceof Error ? remoteErr.message : String(remoteErr));
            }
          }
        }
        if (queue.length === 0) {
          if (failedPages.length > 0) {
            setOcrError(
              `已完成 ${completedCount}/${batchTotal} 页识别；以下页面未完成：${failedPages.join('、')}`
            );
          }
          return;
        }
      }

      if (!visionConfigured) {
        for (const item of queue) {
          try {
            setOcrInProgress({
              active: true,
              current: completedCount,
              total: batchTotal,
              label: `本地 OCR 识别 ${item.side === 'old' ? '旧' : '新'}P.${item.pageNumber}`,
            });

            const { base64 } = await renderPdfPageToBase64Image(
              item.doc.arrayBuffer,
              item.pageNumber
            );
            let ocrRes = dedupResultsByImage.get(base64);
            if (ocrRes) {
              ocrRes = { ...ocrRes, pageNumber: item.pageNumber };
            } else {
              ocrRes = await recognizePdfPageLocally(
                item.doc,
                item.pageNumber,
                (statusText) =>
                  setOcrInProgress({
                    active: true,
                    current: completedCount,
                    total: batchTotal,
                    label: `${item.side === 'old' ? '旧' : '新'}P.${item.pageNumber}: ${statusText}`,
                  })
              );
              dedupResultsByImage.set(base64, ocrRes);
            }

            if (ocrRes.modelUsed) {
              const tag = ocrRes.providerUsed
                ? `${ocrRes.providerUsed} (${ocrRes.modelUsed})`
                : ocrRes.modelUsed;
              setUsedVisionModels((prev) =>
                prev.includes(tag) ? prev : [...prev, tag]
              );
            }

            if (item.side === 'old') {
              setOldPdf((prev) =>
                prev
                  ? applyVisionResultToDoc(prev, item.pageNumber, ocrRes!)
                  : prev
              );
            } else {
              setNewPdf((prev) =>
                prev
                  ? applyVisionResultToDoc(prev, item.pageNumber, ocrRes!)
                  : prev
              );
            }
            completedCount += 1;
            setOcrInProgress((st) => ({ ...st, current: completedCount }));
          } catch (localErr) {
            failedPages.push(
              `${item.side === 'old' ? '旧' : '新'}第${item.pageNumber}页`
            );
            if (failedPages.length === 1) {
              setOcrError(
                localErr instanceof Error ? localErr.message : String(localErr)
              );
            }
          }
        }

        if (failedPages.length > 0) {
          setOcrError(
            `已完成 ${completedCount}/${batchTotal} 页本地 OCR 识别；以下页面未完成：${failedPages.join('、')}`
          );
        }
        return;
      }

      for (let start = 0; start < queue.length; start += BATCH_SIZE) {
        const chunk = queue.slice(start, start + BATCH_SIZE);
        const batchLabel = chunk
          .map((c) => `${c.side === 'old' ? '旧' : '新'}P.${c.pageNumber}`)
          .join(' / ');

        setOcrInProgress({
          active: true,
          current: completedCount,
          total: batchTotal,
          label: `正在批量识别 (${batchLabel})`,
        });

        // 1. Render chunk pages & reuse identical image renders (e.g. identical Old/New static pages)
        const renderedChunk: Array<{
          side: 'old' | 'new';
          pageNumber: number;
          doc: UploadedPdfDoc;
          base64: string;
          mimeType: string;
          vectorTextHint: string;
          sectionHint: string;
        }> = [];

        for (const item of chunk) {
          const pageObj = item.doc.pages.find(
            (p) => p.pageNumber === item.pageNumber
          );
          const { base64, mimeType } = await renderPdfPageToBase64Image(
            item.doc.arrayBuffer,
            item.pageNumber
          );
          const cached = dedupResultsByImage.get(base64);
          if (cached) {
            const aligned: VisionPageRecognitionResult = {
              ...cached,
              pageNumber: item.pageNumber,
            };
            if (item.side === 'old') {
              setOldPdf((prev) =>
                prev ? applyVisionResultToDoc(prev, item.pageNumber, aligned) : prev
              );
            } else {
              setNewPdf((prev) =>
                prev ? applyVisionResultToDoc(prev, item.pageNumber, aligned) : prev
              );
            }
            completedCount += 1;
          } else {
            renderedChunk.push({
              side: item.side,
              pageNumber: item.pageNumber,
              doc: item.doc,
              base64,
              mimeType,
              vectorTextHint:
                pageObj?.elements?.fullText || pageObj?.fullText || '',
              sectionHint: pageObj?.elements?.sectionName || '',
            });
          }
        }

        if (renderedChunk.length === 0) {
          setOcrInProgress((st) => ({ ...st, current: completedCount }));
          continue;
        }

        // 2. Call multi-page batch endpoint (up to 6 pages per Gemini call)
        try {
          const { response, data } = await apiJson<{
            data?: {
              results?: VisionPageRecognitionResult[];
              modelUsed?: string;
              providerUsed?: string;
            };
            error?: { message?: string; isQuotaExhausted?: boolean };
          }>('/api/v1/pdf/page-recognition-batches', {
            method: 'POST',
            headers: jsonHeaders(),
            body: JSON.stringify({
              pages: renderedChunk.map((r) => ({
                pageNumber: r.pageNumber,
                imageBase64: r.base64,
                mimeType: r.mimeType,
                vectorTextHint: r.vectorTextHint,
                sectionHint: r.sectionHint,
              })),
            }),
          });

          if (!response.ok || !Array.isArray(data?.data?.results)) {
            const err = new Error(
              data?.error?.message || '批量 AI 视觉识别请求失败'
            ) as Error & { isQuotaExhausted?: boolean };
            err.isQuotaExhausted = Boolean(data?.error?.isQuotaExhausted);
            throw err;
          }

          const results = data.data.results;
          if (data.data?.modelUsed) {
            const tag = data.data.providerUsed
              ? `${data.data.providerUsed} (${data.data.modelUsed})`
              : String(data.data.modelUsed);
            setUsedVisionModels((prev) =>
              prev.includes(tag) ? prev : [...prev, tag]
            );
          }
          for (let idx = 0; idx < renderedChunk.length; idx++) {
            const item = renderedChunk[idx];
            const resObj =
              results.find((r) => r.pageNumber === item.pageNumber) ||
              results[idx];
            if (!resObj) {
              failedPages.push(
                `${item.side === 'old' ? '旧' : '新'}第${item.pageNumber}页`
              );
              continue;
            }
            dedupResultsByImage.set(item.base64, resObj);
            if (item.side === 'old') {
              setOldPdf((prev) =>
                prev
                  ? applyVisionResultToDoc(prev, item.pageNumber, resObj)
                  : prev
              );
            } else {
              setNewPdf((prev) =>
                prev
                  ? applyVisionResultToDoc(prev, item.pageNumber, resObj)
                  : prev
              );
            }
            completedCount += 1;
          }
          setOcrInProgress((st) => ({ ...st, current: completedCount }));
        } catch (batchErr) {
          const isQuota = Boolean(
            (batchErr as { isQuotaExhausted?: boolean })?.isQuotaExhausted
          );
          if (isQuota) {
            throw batchErr;
          }
          // Non-quota batch glitch: gracefully isolate per page so remaining pages still succeed
          for (const item of renderedChunk) {
            try {
              const singleRes = await callBackendRecognizePage(
                item.doc,
                item.pageNumber
              );
              dedupResultsByImage.set(item.base64, singleRes);
              if (item.side === 'old') {
                setOldPdf((prev) =>
                  prev
                    ? applyVisionResultToDoc(prev, item.pageNumber, singleRes)
                    : prev
                );
              } else {
                setNewPdf((prev) =>
                  prev
                    ? applyVisionResultToDoc(prev, item.pageNumber, singleRes)
                    : prev
                );
              }
              completedCount += 1;
              setOcrInProgress((st) => ({ ...st, current: completedCount }));
            } catch (singleErr) {
              if (
                (singleErr as { isQuotaExhausted?: boolean })?.isQuotaExhausted
              ) {
                throw singleErr;
              }
              failedPages.push(
                `${item.side === 'old' ? '旧' : '新'}第${item.pageNumber}页`
              );
            }
          }
        }
      }

      if (failedPages.length > 0) {
        setOcrError(
          `已完成 ${completedCount}/${batchTotal} 页识别；以下页面未完成，可点击「本页 AI 全要素深度识别」单独重试：${failedPages.join('、')}`
        );
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : '批量 AI 视觉识别中途发生异常';
      setOcrError(
        completedCount > 0
          ? `已成功识别 ${completedCount}/${batchTotal} 页，后续暂停：${msg}`
          : msg
      );
    } finally {
      setOcrInProgress({ active: false, current: 0, total: 0, label: '' });
    }
  };

  const runAiPageAuditWithElements = async (
    pageNumber: number,
    oldEl: PageComparableElements,
    newEl: PageComparableElements
  ) => {
    if (!modelPlatformConfigured && !visionConfigured) {
      const cmp = comparePageElements(pageNumber, oldEl, newEl, parsedData);
      const hasBlocker = cmp.diffs.some((d) => d.severity === 'blocker');
      const verdict: 'CONSISTENT' | 'MINOR_DIFF' | 'CRITICAL_DIFF' = hasBlocker
        ? 'CRITICAL_DIFF'
        : cmp.diffCount > 0
          ? 'MINOR_DIFF'
          : 'CONSISTENT';
      setAiAuditMap((prev) => ({
        ...prev,
        [pageNumber]: {
          loading: false,
          result: {
            pageNumber,
            verdict,
            summary:
              cmp.diffCount === 0
                ? `本地规则预审完成：第 ${pageNumber} 页（${cmp.sectionName}）共比对 ${cmp.comparableCount} 个结构化要素，新旧版保持一致。`
                : `本地规则预审发现第 ${pageNumber} 页（${cmp.sectionName}）存在 ${cmp.diffCount} 项要素级差异，请重点核查打印平台模板映射。`,
            keyFindings:
              cmp.diffs.length > 0
                ? cmp.diffs
                    .slice(0, 8)
                    .map(
                      (d) =>
                        `[${d.category}] ${d.elementLabel}：旧版「${d.oldValue}」vs 新版「${d.newValue}」`
                    )
                : [
                    `已核对键值对 ${Math.max(oldEl.keyValues.length, newEl.keyValues.length)} 项、表格 ${Math.max(oldEl.tables.length, newEl.tables.length)} 张，未发现异常。`,
                  ],
            templateFixSuggestion:
              cmp.diffs.length > 0
                ? `核对打印平台第 ${pageNumber} 页（${cmp.sectionName}）涉及差异字段的 XPath 取数、表格循环条件或字典转义配置。`
                : '本页规则预审通过；如含电子印章/二维码，建议配置 AI 基座平台进一步做语义复核。',
            providerUsed: '本地规则预审引擎',
            modelUsed: 'Rule Audit (配置 AI 基座可升级深度语义分析)',
          },
        },
      }));
      return;
    }

    setAiAuditMap((prev) => ({
      ...prev,
      [pageNumber]: { loading: true },
    }));

    try {
      const { response, data } = await apiJson<{
        data?: {
          aiAudit?: AiPageAuditState['result'];
        };
        error?: { message?: string };
      }>('/api/v1/pdf/page-comparisons', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify({
          pageNumber,
          oldElements: oldEl,
          newElements: newEl,
          engine: modelPlatformConfigured ? 'model_scene' : undefined,
          xmlSummary: {
            contNo: parsedData.lcCont.contNo,
            prtNo: parsedData.lcCont.prtNo,
            appntName: parsedData.lcCont.appntName,
            insuredName: parsedData.lcInsured.insuredName,
            riskName: parsedData.lcPol.riskName,
            amnt: parsedData.lcPol.amnt,
            prem: parsedData.lcPol.prem,
          },
          useAiAudit: true,
        }),
      });
      const auditPayload = data?.data;
      if (!response.ok || !auditPayload) {
        throw new Error(data?.error?.message || 'AI 语义核对失败');
      }
      setAiAuditMap((prev) => ({
        ...prev,
        [pageNumber]: { loading: false, result: auditPayload.aiAudit },
      }));
      if (auditPayload.aiAudit?.modelUsed) {
        const tag = auditPayload.aiAudit.providerUsed
          ? `${auditPayload.aiAudit.providerUsed} (${auditPayload.aiAudit.modelUsed})`
          : String(auditPayload.aiAudit.modelUsed);
        setUsedVisionModels((prev) =>
          prev.includes(tag) ? prev : [...prev, tag]
        );
      }
    } catch (err) {
      setAiAuditMap((prev) => ({
        ...prev,
        [pageNumber]: {
          loading: false,
          error: err instanceof Error ? err.message : 'AI 语义核对失败',
        },
      }));
    }
  };

  const handleVerifySinglePage = async (pageNumber: number) => {
    await handleRecognizeSinglePage(pageNumber);
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    });
    const oldEl = oldPdfRef.current?.pages.find((p) => p.pageNumber === pageNumber)?.elements;
    const newEl = newPdfRef.current?.pages.find((p) => p.pageNumber === pageNumber)?.elements;
    if (!oldEl || !newEl) return;
    await runAiPageAuditWithElements(pageNumber, oldEl, newEl);
  };

  const handleOneClickVerify = async () => {
    // Without AI 基座: keep local orchestration (全页识别 + 全页核对).
    if (!modelPlatformConfigured) {
      await handleBatchRecognizePending();
      await new Promise<void>((resolve) => {
        requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
      });
      const latestOld = oldPdfRef.current;
      const latestNew = newPdfRef.current;
      const maxPages = Math.max(
        latestOld?.pageCount ?? 0,
        latestNew?.pageCount ?? 0,
        0
      );
      if (maxPages === 0) return;
      setOcrInProgress({
        active: true,
        current: 0,
        total: maxPages,
        label: '正在逐页语义核对',
      });
      try {
        for (let page = 1; page <= maxPages; page += 1) {
          const oldEl = latestOld?.pages.find((p) => p.pageNumber === page)
            ?.elements;
          const newEl = latestNew?.pages.find((p) => p.pageNumber === page)
            ?.elements;
          setOcrInProgress({
            active: true,
            current: page,
            total: maxPages,
            label: `正在语义核对第 ${page} 页`,
          });
          if (oldEl && newEl) {
            await runAiPageAuditWithElements(page, oldEl, newEl);
          }
        }
      } finally {
        setOcrInProgress({ active: false, current: 0, total: 0, label: '' });
      }
      return;
    }

    // With AI 基座: 一键核对 → one_click 场景（每页识别+核对）。
    const maxPages = Math.max(oldPdf?.pageCount ?? 0, newPdf?.pageCount ?? 0, 0);
    if (maxPages === 0) return;

    setOcrError(null);
    setOcrInProgress({
      active: true,
      current: 0,
      total: maxPages,
      label: '一键核对：提交 AI 基座场景',
    });

    try {
      const { renderPdfPageToBase64Image } = await import('./utils/pdfBrowser');
      let workingOld = oldPdf;
      let workingNew = newPdf;

      for (let page = 1; page <= maxPages; page += 1) {
        setOcrInProgress({
          active: true,
          current: page,
          total: maxPages,
          label: `一键核对第 ${page} 页`,
        });

        let oldImageBase64: string | undefined;
        let newImageBase64: string | undefined;
        let mimeType = 'image/jpeg';
        if (workingOld && page <= workingOld.pageCount) {
          const rendered = await renderPdfPageToBase64Image(
            workingOld.arrayBuffer,
            page
          );
          oldImageBase64 = rendered.base64;
          mimeType = rendered.mimeType;
        }
        if (workingNew && page <= workingNew.pageCount) {
          const rendered = await renderPdfPageToBase64Image(
            workingNew.arrayBuffer,
            page
          );
          newImageBase64 = rendered.base64;
          mimeType = rendered.mimeType;
        }
        if (!oldImageBase64 && !newImageBase64) continue;

        const oldEl = workingOld?.pages.find((p) => p.pageNumber === page)
          ?.elements;
        const newEl = workingNew?.pages.find((p) => p.pageNumber === page)
          ?.elements;

        const { response, data } = await apiJson<{
          data?: {
            oldResult?: VisionPageRecognitionResult;
            newResult?: VisionPageRecognitionResult;
            aiAudit?: AiPageAuditState['result'];
            modelUsed?: string;
            providerUsed?: string;
          };
          error?: { message?: string };
        }>('/api/v1/pdf/page-audits', {
          method: 'POST',
          headers: jsonHeaders(),
          body: JSON.stringify({
            pageNumber: page,
            oldImageBase64,
            newImageBase64,
            mimeType,
            sectionHint: oldEl?.sectionName || newEl?.sectionName || '',
            oldElements: oldEl,
            newElements: newEl,
            engine: 'model_scene',
            xmlSummary: {
              contNo: parsedData.lcCont.contNo,
              prtNo: parsedData.lcCont.prtNo,
              appntName: parsedData.lcCont.appntName,
              insuredName: parsedData.lcInsured.insuredName,
              riskName: parsedData.lcPol.riskName,
              amnt: parsedData.lcPol.amnt,
              prem: parsedData.lcPol.prem,
            },
          }),
        });

        if (!response.ok || !data?.data) {
          throw new Error(data?.error?.message || `第 ${page} 页一键核对失败`);
        }

        const payload = data.data;
        if (payload.oldResult && workingOld) {
          workingOld = applyVisionResultToDoc(
            workingOld,
            page,
            payload.oldResult
          );
          setOldPdf(workingOld);
        }
        if (payload.newResult && workingNew) {
          workingNew = applyVisionResultToDoc(
            workingNew,
            page,
            payload.newResult
          );
          setNewPdf(workingNew);
        }
        if (payload.aiAudit) {
          setAiAuditMap((prev) => ({
            ...prev,
            [page]: { loading: false, result: payload.aiAudit },
          }));
        }
        if (payload.modelUsed) {
          const tag = payload.providerUsed
            ? `${payload.providerUsed} (${payload.modelUsed})`
            : String(payload.modelUsed);
          setUsedVisionModels((prev) =>
            prev.includes(tag) ? prev : [...prev, tag]
          );
        }
      }
    } catch (err) {
      setOcrError(err instanceof Error ? err.message : '一键核对失败');
    } finally {
      setOcrInProgress({ active: false, current: 0, total: 0, label: '' });
    }
  };

  const handleResetWorkspace = () => {
    setOldPdf(null);
    setNewPdf(null);
    setOldFile(null);
    setNewFile(null);
    setEngineTask(null);
    setEnginePhase('idle');
    setEngineError(null);
    setParseError(null);
    setOcrError(null);
    setOldUpload(null);
    setNewUpload(null);
    oldUploadFile.current = null;
    newUploadFile.current = null;
    setAiAuditMap({});
    setUsedVisionModels([]);
    setSelectedDiffId(null);
  };

  const exportSelectedVerificationRecords = async (
    format: 'zip' | 'html' | 'markdown' = 'zip'
  ) => {
    if (selectedExportIds.length === 0) return;
    try {
      await downloadRecordsExport(selectedExportIds, format);
    } catch (err) {
      setRecordsError(err instanceof Error ? err.message : '批量导出验证记录失败');
    }
  };

  // Compute current verification record preview from active workspace state
  const currentVerificationMode: VerificationMode =
    oldPdf && newPdf
      ? 'THREE_WAY_REAL'
      : oldPdf
      ? 'OLD_PDF_ONLY'
      : newPdf
      ? 'NEW_PDF_ONLY'
      : 'DEMO_BASELINE';

  const currentSnapshotPreview = useMemo(() => {
    const allPages = [...(oldPdf?.pages || []), ...(newPdf?.pages || [])];
    const pendingCount = allPages.filter(
      (p) => p.elements?.needsVisionOcr
    ).length;

    const checks = exemptApplied.checks;
    const matchedCount = checks.filter(
      (c) =>
        c.status === 'MATCH' ||
        c.status === 'OLD_MATCH_XML_ONLY' ||
        c.status === 'NEW_MATCH_XML_ONLY'
    ).length;

    const singleSideDiffCount = checks.filter(
      (c) =>
        !c.exempted &&
        (c.status === 'NEW_PLATFORM_ERR' ||
          c.status === 'OLD_PLATFORM_DIFF' ||
          c.status === 'BOTH_DIFF')
    ).length;

    const diffCount =
      currentVerificationMode === 'THREE_WAY_REAL' ||
      currentVerificationMode === 'DEMO_BASELINE'
        ? diffs.length
        : Math.max(diffs.length, singleSideDiffCount);

    const hasLocalOcrPreview = allPages.some(
      (p) =>
        p.elements?.recognitionMode === 'LOCAL_OCR' ||
        p.elements?.ocrEngineType === 'local-tesseract'
    );

    const suggestedVerdict: VerificationVerdict =
      currentVerificationMode === 'OLD_PDF_ONLY' ||
      currentVerificationMode === 'NEW_PDF_ONLY'
        ? diffCount > 0
          ? 'FAIL'
          : 'PENDING_RETEST'
        : hasLocalOcrPreview
          ? diffCount > 0
            ? 'FAIL'
            : 'PENDING_RETEST'
          : diffCount === 0
            ? 'PASS'
            : 'FAIL';

    const policyNo = resolvePolicyContractNo({
      oldPdf,
      newPdf,
      checks,
    });
    const prtCheck = checks.find((c) => c.fieldKey === 'PrtNo');
    const riskCheck = checks.find((c) => c.fieldKey === 'RiskName');
    const appntCheck = checks.find((c) => c.fieldKey === 'AppntName');

    return {
      policyNo,
      prtNo: prtCheck?.newPdfValue || prtCheck?.oldPdfValue || '',
      productName: riskCheck?.newPdfValue || riskCheck?.oldPdfValue || '',
      applicantName: appntCheck?.newPdfValue || appntCheck?.oldPdfValue || '',
      mode: currentVerificationMode,
      xmlFileName: '',
      oldPdfFileName: oldPdf?.fileName || '',
      oldPdfPageCount: oldPdf?.pageCount || 0,
      newPdfFileName: newPdf?.fileName || '',
      newPdfPageCount: newPdf?.pageCount || 0,
      hasLocalOcrPreview,
      suggestedVerdict,
      stats: {
        totalChecks: checks.length,
        matchedCount,
        diffCount,
        blockerCount: stats.blocker,
        majorCount: stats.major,
        minorCount: stats.minor,
        exemptedCount: exemptApplied.exemptedCount,
        recognizedPages: allPages.length - pendingCount,
        totalPages: allPages.length,
      },
      visionModelsUsed: usedVisionModels,
    };
  }, [
    oldPdf,
    newPdf,
    exemptApplied.checks,
    exemptApplied.exemptedCount,
    diffs.length,
    currentVerificationMode,
    stats,
    usedVisionModels,
  ]);

  const handleCreateVerificationRecord = async (input: {
    verdict: VerificationVerdict;
    reviewer: string;
    notes: string;
    focusFields: string[];
  }) => {
    setSavingRecord(true);
    setRecordsError(null);
    try {
      const policyNo = resolvePolicyContractNo({
        oldPdf,
        newPdf,
        checks: threeWayResult.checks,
      });
      if (!policyNo) {
        throw new Error(
          '未能解析保单合同号。请确认上传的 PDF 内容或文件名中包含保单合同号。'
        );
      }
      const checksSnapshot = exemptApplied.checks.map((c) => ({
        fieldKey: c.fieldKey,
        fieldLabel: c.fieldLabel,
        xmlValue: c.xmlValue,
        oldPdfValue: c.oldPdfValue,
        newPdfValue: c.newPdfValue,
        status: c.status,
        note: c.note,
        oldPage: c.oldPage ?? c.page,
        newPage: c.newPage ?? c.page,
        exempted: c.exempted,
        exemptRuleId: c.exemptRuleId,
        exemptRuleName: c.exemptRuleName,
        exemptReason: c.exemptReason,
      }));

      // 保存前：核心字段 AI 终验（未配置基座时服务端降级规则终验，并应用白名单）
      const finalRes = await apiJson<{
        data?: {
          finalVerify?: {
            verdict?: VerificationVerdict;
            summary?: string;
            engine?: string;
            verifyEngine?: VerifyEngineSource;
            aiUsed?: boolean;
          };
        };
        error?: { message?: string };
      }>('/api/v1/pdf/final-verifications', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify({
          policyNo,
          productName: currentSnapshotPreview.productName,
          oldPdfFileName: currentSnapshotPreview.oldPdfFileName,
          newPdfFileName: currentSnapshotPreview.newPdfFileName,
          focusFields: input.focusFields,
          checksSnapshot,
          notes: input.notes,
        }),
      });
      if (!finalRes.response.ok || !finalRes.data?.data?.finalVerify) {
        throw new Error(
          finalRes.data?.error?.message || '核心字段终验失败，未写入台账'
        );
      }
      const finalVerify = finalRes.data.data.finalVerify;
      const resolvedVerifyEngine: VerifyEngineSource =
        currentSnapshotPreview.hasLocalOcrPreview
          ? 'local_ocr_preview'
          : finalVerify.verifyEngine || (finalVerify.aiUsed ? 'ai_final' : 'rule_fallback');

      let finalVerdict: VerificationVerdict =
        finalVerify.verdict &&
        ['PASS', 'FAIL', 'PENDING_RETEST'].includes(finalVerify.verdict)
          ? finalVerify.verdict
          : input.verdict;
      if (resolvedVerifyEngine === 'local_ocr_preview' && finalVerdict === 'PASS') {
        finalVerdict = 'PENDING_RETEST';
      }

      const finalNotes = [
        input.notes,
        resolvedVerifyEngine === 'local_ocr_preview'
          ? '[OCR提示] 仅本地 OCR 预览，不作为双版本一致结论'
          : '',
        `[终验/${finalVerify.engine || 'unknown'}] ${finalVerify.summary || ''}`,
        `[关注字段] ${input.focusFields.join(', ')}`,
      ]
        .filter(Boolean)
        .join('\n');

      const payload = {
        ...currentSnapshotPreview,
        policyNo,
        verdict: finalVerdict,
        reviewer: input.reviewer || formatOperatorDisplay(operatorIdentity),
        notes: finalNotes,
        source: 'MANUAL',
        verifyEngine: resolvedVerifyEngine,
        compareTaskId: engineTask?.id || null,
        compareDiffsSnapshot: exemptApplied.engineDiffs,
        checksSnapshot,
        topDiffsSummary: [
          `[focus] ${input.focusFields.join(', ')}`,
          `[final] ${finalVerify.summary || ''}`,
          ...diffs
            .slice(0, 8)
            .map((d) => `[${d.severity}] ${d.fieldLabel}: ${d.rootCause}`),
        ],
        visionModelsUsed: finalVerify.aiUsed
          ? [...(currentSnapshotPreview.visionModelsUsed || []), 'AI 基座终验']
          : currentSnapshotPreview.visionModelsUsed,
      };
      const { response, data } = await apiJson<{
        data?: { record?: VerificationRecord };
        error?: { message?: string };
      }>('/api/v1/verification-records', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify(payload),
      });
      let created = data?.data?.record;
      if (!response.ok || !created) {
        throw new Error(data?.error?.message || '保存对比验证记录失败');
      }
      // Single-side PDF fallback without engineTask: upload PDF(s) to crop context evidence
      if (!engineTask?.id && (oldFile || newFile)) {
        try {
          const evForm = new FormData();
          if (oldFile) evForm.append('old_pdf', oldFile, oldFile.name);
          if (newFile) evForm.append('new_pdf', newFile, newFile.name);
          const evRes = await apiJson<{ data?: { record?: VerificationRecord } }>(
            `/api/v1/verification-records/${created.id}/evidence`,
            { method: 'POST', body: evForm }
          );
          if (evRes.response.ok && evRes.data?.data?.record) {
            created = evRes.data.data.record;
          }
        } catch {
          // evidence upload failure must not block ledger archive
        }
      }
      if (recordsScope === 'exclude') {
        setVerificationRecords((prev) => [created, ...prev]);
      } else {
        setRecordsScope('exclude');
        await fetchVerificationRecords('exclude');
      }
      setActiveSummary((prev) => ({
        total: prev.total + 1,
        pass: prev.pass + (created.verdict === 'PASS' ? 1 : 0),
      }));
      setAnalyticsRefreshTrigger((n) => n + 1);
      void fetchLatestAuditLog();
    } catch (err) {
      setRecordsError(
        err instanceof Error ? err.message : '保存对比验证记录失败'
      );
      throw err;
    } finally {
      setSavingRecord(false);
    }
  };

  const handleUpdateVerificationRecord = async (
    id: string,
    patch: {
      verdict?: VerificationVerdict;
      reviewer?: string;
      notes?: string;
    }
  ) => {
    setRecordsError(null);
    const { response, data } = await apiJson<{
      data?: { record?: VerificationRecord };
      error?: { message?: string };
    }>(`/api/v1/verification-records/${id}`, {
      method: 'PATCH',
      headers: jsonHeaders(),
      body: JSON.stringify(patch),
    });
    if (!response.ok || !data?.data?.record) {
      const msg = data?.error?.message || '更新验证记录失败';
      setRecordsError(msg);
      throw new Error(msg);
    }
    setVerificationRecords((prev) =>
      prev.map((r) => (r.id === id ? data.data!.record! : r))
    );
    setAnalyticsRefreshTrigger((n) => n + 1);
  };

  const handleDeleteVerificationRecord = async (id: string) => {
    setRecordsError(null);
    const target = verificationRecords.find((r) => r.id === id);
    const { response, data } = await apiJson<{
      data?: { deleted?: boolean };
      error?: { message?: string };
    }>(`/api/v1/verification-records/${id}`, {
      method: 'DELETE',
    });
    if (!response.ok || !data?.data?.deleted) {
      const msg = data?.error?.message || '删除验证记录失败';
      setRecordsError(msg);
      throw new Error(msg);
    }
    setVerificationRecords((prev) => prev.filter((r) => r.id !== id));
    setSelectedExportIds((prev) => prev.filter((eid) => eid !== id));
    setTrashedCount((prev) => prev + 1);
    setActiveSummary((prev) => ({
      total: Math.max(0, prev.total - 1),
      pass: Math.max(0, prev.pass - (target?.verdict === 'PASS' ? 1 : 0)),
    }));
    setAnalyticsRefreshTrigger((n) => n + 1);
  };

  const handleRestoreVerificationRecord = async (id: string) => {
    setRecordsError(null);
    const { response, data } = await apiJson<{
      data?: { restored?: boolean; record?: VerificationRecord };
      error?: { message?: string };
    }>(`/api/v1/verification-records/${id}/restorations`, {
      method: 'POST',
    });
    if (!response.ok || !data?.data?.restored) {
      const msg = data?.error?.message || '恢复验证记录失败';
      setRecordsError(msg);
      throw new Error(msg);
    }
    const restoredRec = data.data.record;
    setTrashedCount((prev) => Math.max(0, prev - 1));
    setActiveSummary((prev) => ({
      total: prev.total + 1,
      pass: prev.pass + (restoredRec?.verdict === 'PASS' ? 1 : 0),
    }));
    if (recordsScope === 'only') {
      setVerificationRecords((prev) => prev.filter((r) => r.id !== id));
    } else {
      await fetchVerificationRecords(recordsScope);
    }
    setAnalyticsRefreshTrigger((n) => n + 1);
  };

  const handleChangeRecordsScope = (nextScope: 'exclude' | 'only') => {
    setRecordsScope(nextScope);
    setSelectedExportIds([]);
    void fetchVerificationRecords(nextScope);
  };

  const handleQuickSaveRecordClick = () => {
    openLedger('records');
    setSaveRecordFormOpen(true);
  };

  const navItems = [
    { id: 'visual' as const, label: '对比验证' },
    { id: 'batch' as const, label: '批量任务' },
    { id: 'reconciliation' as const, label: '验收台账' },
    { id: 'settings' as const, label: '系统设置' },
    { id: 'roadmap' as const, label: '更新日志' },
  ];

  const exportEnabled =
    activeTab === 'reconciliation' && selectedExportIds.length > 0;
  const exportTitle =
    activeTab !== 'reconciliation'
      ? '仅在「验收台账」页可导出'
      : selectedExportIds.length === 0
        ? '请先勾选保单合同号'
        : `导出已选 ${selectedExportIds.length} 份记录`;

  const collageCards = buildCollageCards({
    contNo: currentSnapshotPreview.policyNo,
    oldPdf,
    newPdf,
    checksCount: threeWayResult.checks.length,
    diffCount: headlineDiffCount,
    recordsCount: activeSummary.total,
    onGoVisual: () => setActiveTab('visual'),
    onGoRecords: () => openLedger('records'),
    onGoArchivedFiles: () => openLedger('files'),
    onGoBatch: () => setActiveTab('batch'),
  });

  const handleLogout = () => {
    void apiJson('/api/v1/sessions/current', { method: 'DELETE' }).catch(() => {});
    clearAuthSession();
    setAuthSession(null);
    go(LOGIN_PATH, 'replace');
  };

  if (!authSession) {
    return (
      <LoginPage
        onLoginSuccess={(session) => {
          setAuthSession(session);
          const synced = saveOperatorIdentity({
            name: '',
            employeeId: session.username,
          });
          setOperatorIdentity(synced);
          go('/', 'replace');
        }}
      />
    );
  }

  return (
    <div className="min-h-screen bg-transparent relative text-ink-700 font-sans antialiased overflow-x-clip">
      <OpticalDepthBackdrop />
      <DirectoryEdgeScrims />
      <header className={`wb-topbar ${topbarScrolled ? 'is-scrolled' : ''}`}>
        <div className="mx-auto w-full max-w-[1440px] px-4 sm:px-6 lg:px-10">
          <div className="grid grid-cols-[1fr_auto] lg:grid-cols-[1fr_auto_1fr] items-center gap-x-3 gap-y-1.5 py-2.5 lg:py-0 lg:h-16">
            <button
              type="button"
              onClick={() => setActiveTab('visual')}
              className="wb-topbar-brand justify-self-start min-w-0 lg:col-start-1 lg:row-start-1"
              title="返回对比验证"
            >
              <img
                src="/assets/rui-insurance-logo.jpg"
                alt="瑞众保险 RUI INSURANCE"
                className="wb-topbar-logo"
              />
              <span aria-hidden="true" className="wb-topbar-sep" />
              <span className="wb-topbar-title">瑞智核芯•电子保单核验</span>
            </button>

            <div className="col-span-2 row-start-2 w-full lg:col-span-1 lg:col-start-2 lg:row-start-1 lg:w-auto lg:justify-self-center">
              <DirectoryFloatingPillNav
                items={navItems}
                activeId={activeTab}
                onSelect={(tab) => {
                  if (tab === 'reconciliation') openLedger('records');
                  else setActiveTab(tab);
                }}
              />
            </div>

            <div className="justify-self-end col-start-2 row-start-1 lg:col-start-3 lg:row-start-1">
              <OperatorIdentityBar
                embedded
                identity={operatorIdentity}
                onChangeIdentity={setOperatorIdentity}
                adminTokenRequired={adminTokenRequired}
                onLogout={handleLogout}
                authUsername={authSession?.username}
                authRole={authSession?.role}
              />
            </div>
          </div>
        </div>
      </header>

      <main className="relative mx-auto w-full max-w-[var(--layout-max-w)] px-4 sm:px-8 lg:px-10 pt-28 lg:pt-24 pb-24 space-y-8 sm:space-y-9">
        {activeTab === 'visual' && (
          <div className="pt-1">
            <DirectoryCollage cards={collageCards} />
          </div>
        )}

        {activeTab === 'visual' && (() => {
          const isDualReady = Boolean(oldPdf && newPdf);
          const compareEngineLabel = currentSnapshotPreview.hasLocalOcrPreview
            ? '本地 OCR 预览'
            : modelPlatformConfigured
              ? 'AI 终验'
              : '规则降级终验';
          const compareEngineBadgeCls = currentSnapshotPreview.hasLocalOcrPreview
            ? 'wb-badge wb-badge-warning'
            : modelPlatformConfigured
              ? 'wb-badge wb-badge-brand'
              : 'wb-badge';

          const blockerTotal =
            enginePhase === 'succeeded' && effectiveEngineTask
              ? Math.max(stats.blocker, effectiveEngineTask.summary.highRiskCount)
              : stats.blocker;
          const majorAndSealCount =
            stats.major +
            [...(oldPdf?.pages || []), ...(newPdf?.pages || [])].filter(
              (p) =>
                p.elements?.recognitionMode === 'SEAL_PAGE' ||
                p.elements?.recognitionMode === 'HYBRID_PENDING'
            ).length;

          const verdictBadge = !hasUploadedPdf
            ? { label: '待上传', cls: 'wb-badge', toneText: 'text-ink-600' }
            : !isDualReady
              ? { label: '单边预核对', cls: 'wb-badge wb-badge-warning', toneText: 'text-warning' }
              : blockerTotal > 0 || headlineDiffCount > 0
                ? {
                    label: blockerTotal > 0 ? '严禁上线 · 致命' : '严禁上线',
                    cls: 'wb-badge wb-badge-danger',
                    toneText: 'text-danger',
                  }
                : currentSnapshotPreview.hasLocalOcrPreview
                  ? { label: '待复核', cls: 'wb-badge wb-badge-warning', toneText: 'text-warning' }
                  : { label: '通过', cls: 'wb-badge wb-badge-success', toneText: 'text-success' };

          const coreMatchRate =
            currentSnapshotPreview.stats.totalChecks > 0
              ? Math.round(
                  (currentSnapshotPreview.stats.matchedCount /
                    currentSnapshotPreview.stats.totalChecks) *
                    100
                )
              : 0;

          const durationLabel =
            compareDurationMs != null
              ? compareDurationMs >= 1000
                ? `${(compareDurationMs / 1000).toFixed(2)}s`
                : `${compareDurationMs}ms`
              : enginePhase === 'running'
                ? '比对中…'
                : '—';

          return (
          <div className="space-y-8 sm:space-y-9">
            {/* Module 1: Frameless Top Title & Real-Time Verdict Bar directly on optical canvas */}
            <section
              aria-label="双版电子保单核验状态与操作栏"
              className="flex flex-wrap items-end justify-between gap-5 pt-1"
            >
              <div className="space-y-2 min-w-0">
                <div className="flex flex-wrap items-center gap-3">
                  <h2 className="wb-title">双版电子保单核验</h2>
                  <span className={verdictBadge.cls}>{verdictBadge.label}</span>
                  <span className={compareEngineBadgeCls}>{compareEngineLabel}</span>
                  {currentSnapshotPreview.policyNo && (
                    <span className="wb-mono text-ink-600">
                      保单号 {currentSnapshotPreview.policyNo}
                    </span>
                  )}
                </div>
                <p className="wb-meta text-ink-600">
                  打印服务商与打印平台电子保单双版本坐标级差异核验、核心字段终验与台账归档。
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  disabled={!hasUploadedPdf || ocrInProgress.active || Boolean(aiAuditMap[activeComparePage]?.loading)}
                  onClick={() => void handleVerifySinglePage(activeComparePage)}
                  className="wb-btn-secondary"
                  title={
                    hasUploadedPdf
                      ? `对当前第 ${activeComparePage} 页执行识别与核对`
                      : '请先上传合同 PDF'
                  }
                >
                  {aiAuditMap[activeComparePage]?.loading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <ScanText className="w-3.5 h-3.5" />
                  )}
                  <span>本页核对</span>
                </button>
                <button
                  type="button"
                  disabled={!hasUploadedPdf || ocrInProgress.active}
                  onClick={() => void handleOneClickVerify()}
                  className="wb-btn-primary"
                  title={hasUploadedPdf ? '对整份合同逐页识别并核对' : '请先上传合同 PDF'}
                >
                  {ocrInProgress.active ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  <span>
                    {ocrInProgress.active
                      ? `${ocrInProgress.label || '核对中'}${ocrInProgress.total > 0 ? ` (${ocrInProgress.current}/${ocrInProgress.total})` : ''}`
                      : '全部页核对'}
                  </span>
                </button>
                <button
                  type="button"
                  disabled={!hasUploadedPdf}
                  onClick={handleQuickSaveRecordClick}
                  className={isDualReady && enginePhase !== 'running' ? 'wb-btn-primary' : 'wb-btn-secondary'}
                  title={isDualReady ? '归档当前双版核对结果至验收台账' : '上传合同 PDF 后可归档至验收台账'}
                >
                  <BookmarkCheck className="w-3.5 h-3.5" />
                  <span>归档至验收台账</span>
                </button>
              </div>
            </section>

            {/* Module 2: Single-Layer Dual-Source Upload Panel */}
            <ScrollReveal>
              <ThreeWayUploadPanel
                oldPdf={oldPdf}
                newPdf={newPdf}
                isParsing={isParsing}
                parseProgress={parseProgress}
                parseError={parseError}
                oldProgress={oldUpload}
                newProgress={newUpload}
                hasLocalOcrPreview={currentSnapshotPreview.hasLocalOcrPreview}
                engineNote={
                  enginePhase === 'failed'
                      ? `后端比对失败，结论为无法判定。${engineError || ''}`
                      : enginePhase === 'succeeded' && effectiveEngineTask
                        ? `后端结论：${effectiveEngineTask.verdict}。有效差异 ${effectiveEngineTask.summary.diffCount} 项，高风险 ${effectiveEngineTask.summary.highRiskCount} 项，待复核 ${effectiveEngineTask.summary.reviewCount} 项${exemptApplied.exemptedCount > 0 ? `（已白名单豁免 ${exemptApplied.exemptedCount} 项）` : ''}。`
                        : null
                }
                onUploadOldPdf={handleUploadOldPdf}
                onUploadNewPdf={handleUploadNewPdf}
                onRetryOldPdf={() => {
                  const file = oldUploadFile.current;
                  if (file) void ingestPdf('old', file);
                }}
                onRetryNewPdf={() => {
                  const file = newUploadFile.current;
                  if (file) void ingestPdf('new', file);
                }}
                onClearOldPdf={() => {
                  setOldPdf(null);
                  setOldFile(null);
                  setOldUpload(null);
                  oldUploadFile.current = null;
                }}
                onClearNewPdf={() => {
                  setNewPdf(null);
                  setNewFile(null);
                  setNewUpload(null);
                  newUploadFile.current = null;
                }}
                onResetWorkspace={handleResetWorkspace}
              />
            </ScrollReveal>

            {/* Module 3: 4-Cell Verification Telemetry Summary Strip (visible once PDF uploaded) */}
            {hasUploadedPdf && (
              <ScrollReveal delayMs={40}>
                <section aria-label="核验遥测摘要带" className="glass-panel">
                  <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-border-strong/75">
                    <div className="px-5 sm:px-6 py-5 space-y-1.5">
                      <div className="wb-meta">最终裁定与风险等级</div>
                      <div className={`wb-kpi-value text-[22px] sm:text-[24px] ${verdictBadge.toneText}`}>
                        {verdictBadge.label}
                      </div>
                      <div className="wb-meta wb-num text-[12.5px]">
                        {isDualReady ? '双版本全量核验' : '单边预核对（待补齐）'}
                      </div>
                    </div>

                    <div className="px-5 sm:px-6 py-5 space-y-1.5">
                      <div className="wb-meta">差异统计（豁免实时重算）</div>
                      <div className="wb-kpi-value text-[22px] sm:text-[24px] text-ink-900">
                        {headlineDiffCount}
                        <span className="wb-meta font-normal ml-1.5">项有效</span>
                      </div>
                      <div className="wb-meta wb-num text-[12.5px] flex flex-wrap gap-x-2 gap-y-0.5">
                        <span className={blockerTotal > 0 ? 'text-danger font-medium' : ''}>致命 {blockerTotal}</span>
                        <span>·</span>
                        <span className={majorAndSealCount > 0 ? 'text-warning font-medium' : ''}>严重/印章 {majorAndSealCount}</span>
                        <span>·</span>
                        <span>轻微 {stats.minor}</span>
                        <span>·</span>
                        <span className="text-brand-700 font-medium">已豁免 {exemptApplied.exemptedCount}</span>
                      </div>
                    </div>

                    <div className="px-5 sm:px-6 py-5 space-y-1.5">
                      <div className="wb-meta">核心字段一致率与页覆盖</div>
                      <div className="wb-kpi-value text-[22px] sm:text-[24px] text-ink-900">
                        {coreMatchRate}%
                      </div>
                      <div className="wb-meta wb-num text-[12.5px]">
                        一致 {currentSnapshotPreview.stats.matchedCount}/{currentSnapshotPreview.stats.totalChecks} 项 · 页覆盖 {currentSnapshotPreview.stats.recognizedPages}/{currentSnapshotPreview.stats.totalPages} 页
                      </div>
                    </div>

                    <div className="px-5 sm:px-6 py-5 space-y-1.5">
                      <div className="wb-meta">终验引擎与核对耗时</div>
                      <div className="wb-kpi-value text-[22px] sm:text-[24px] text-brand-700">
                        {durationLabel}
                      </div>
                      <div className="wb-meta wb-num text-[12.5px] truncate">
                        {compareEngineLabel}
                        {modelPlatformConfigured ? ` · ${modelPlatformModel}` : ''}
                      </div>
                    </div>
                  </div>
                </section>
              </ScrollReveal>
            )}

            {hasUploadedPdf ? (
              <ScrollReveal delayMs={60}>
                <RealPdfDualViewer
                  parsedXml={parsedData}
                  oldPdf={oldPdf}
                  newPdf={newPdf}
                  checks={exemptApplied.checks}
                  diffs={diffs}
                  lineDiffs={threeWayResult.lineDiffs}
                  selectedDiffId={selectedDiffId}
                  engineTask={effectiveEngineTask}
                  enginePhase={enginePhase}
                  engineError={engineError}
                  visionConfigured={visionConfigured}
                  modelPlatformConfigured={modelPlatformConfigured}
                  modelPlatformModel={modelPlatformModel}
                  visionProviders={visionProviders}
                  ocrInProgress={ocrInProgress}
                  ocrError={ocrError}
                  aiAuditMap={aiAuditMap}
                  focusFields={defaultFocusKeys}
                  onToggleFocusField={handleToggleCompareFocusField}
                  onActivePageChange={setActiveComparePage}
                  onSelectDiff={(id) => setSelectedDiffId(id)}
                  onRecognizeSinglePage={handleRecognizeSinglePage}
                  onVerifySinglePage={handleVerifySinglePage}
                  onOneClickVerify={handleOneClickVerify}
                  onSaveVerificationRecord={handleQuickSaveRecordClick}
                  onGoToRecords={() => openLedger('records')}
                  onQuickExempt={handleQuickExempt}
                />
              </ScrollReveal>
            ) : (
              <ScrollReveal delayMs={60}>
                <section aria-label="验证对比展示">
                  <div className="dir-sheet wb-studio-frame px-6 sm:px-10 py-14 sm:py-16 space-y-12">
                    <div className="text-center space-y-4">
                      <GlassIconBadge tone="brand" size="lg" className="mx-auto">
                        <Layers className="w-5 h-5" strokeWidth={1.65} />
                      </GlassIconBadge>
                      <div className="space-y-2 max-w-2xl mx-auto">
                        <p className="wb-subtitle">尚未上传合同 PDF</p>
                        <p className="wb-body text-ink-600">
                          请先在上方载入打印服务商与打印平台 PDF，工作台将自动渲染 4 格遥测摘要、双屏原件画布、逐页要素检查器与核心字段核对矩阵。
                        </p>
                      </div>
                      <div className="pt-2 flex justify-center">
                        <CtaArrowButton
                          label="前往批量任务"
                          onClick={() => setActiveTab('batch')}
                        />
                      </div>
                    </div>

                    <WorkbenchStepsStrip
                      steps={[
                        {
                          index: '01',
                          title: '上传双版合同 PDF',
                          description: '分别拖入打印服务商基准 PDF 与打印平台待验收 PDF，保留原件坐标与文本图层。',
                        },
                        {
                          index: '02',
                          title: '逐页坐标与语义核验',
                          description: '比对引擎自动校对文本键值、表格行列与视觉框线，图片页自动分流 OCR 识别。',
                        },
                        {
                          index: '03',
                          title: '核心字段终验与归档',
                          description: '围绕勾选的重点关注字段完成终验并归档至验收台账，随时导出问题清单定责修复。',
                        },
                      ]}
                    />
                  </div>
                </section>
              </ScrollReveal>
            )}

            {/* Module 5C: Bottom Terminal Telemetry & Audit Strip */}
            <section
              aria-label="底部终端遥测与审计条"
              className="glass-panel px-5 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-3.5"
            >
              <div className="flex flex-wrap items-center gap-3 min-w-0 wb-mono text-[12.5px] text-ink-700">
                <span className="inline-flex items-center gap-1.5 text-brand-700 font-semibold shrink-0">
                  <Terminal className="w-3.5 h-3.5" />
                  <span>最近操作审计</span>
                </span>
                {latestAuditLog ? (
                  <span className="truncate">
                    [{latestAuditLog.action}] {latestAuditLog.actor}
                    {latestAuditLog.summary ? ` · ${latestAuditLog.summary}` : ''}
                    {latestAuditLog.at
                      ? ` · ${new Date(latestAuditLog.at).toLocaleString('zh-CN')}`
                      : ''}
                  </span>
                ) : (
                  <span className="truncate">
                    双端比对、规则豁免与台账写入操作均实时写入操作审计表
                  </span>
                )}
              </div>
              <CtaArrowButton
                label="查看操作审计"
                onClick={() => setAuditModalOpen(true)}
              />
            </section>
          </div>
          );
        })()}

        {activeTab === 'reconciliation' && (
          <ScrollReveal key="reconciliation">
            <VerificationRecordsPanel
              initialRecordId={recordFocusId}
              onClearInitialRecord={() => setRecordFocusId(null)}
              records={verificationRecords}
              trashedCount={trashedCount}
              recordsScope={recordsScope}
              onChangeRecordsScope={handleChangeRecordsScope}
              loading={recordsLoading}
              error={recordsError}
              saving={savingRecord}
              saveFormOpen={saveRecordFormOpen}
              onToggleSaveForm={setSaveRecordFormOpen}
              defaultFocusKeys={defaultFocusKeys}
              defaultReviewerName={formatOperatorDisplay(operatorIdentity)}
              currentSnapshotPreview={currentSnapshotPreview}
              visionProviders={visionProviders}
              selectedExportIds={selectedExportIds}
              onChangeSelectedExportIds={setSelectedExportIds}
              onExportSelected={exportSelectedVerificationRecords}
              onQuickExempt={handleQuickExempt}
              onCreateRecord={handleCreateVerificationRecord}
              onUpdateRecord={handleUpdateVerificationRecord}
              onDeleteRecord={handleDeleteVerificationRecord}
              onRestoreRecord={handleRestoreVerificationRecord}
              onOpenAuditLogs={() => setAuditModalOpen(true)}
              onGoToBatchJobs={() => setActiveTab('batch')}
              onRefresh={() => void fetchVerificationRecords(recordsScope)}
              analyticsRefreshTrigger={analyticsRefreshTrigger}
              defaultAnalyticsExpanded={isAnalyticsAliasPath(routePath)}
              ledgerView={ledgerView}
              onLedgerViewChange={setLedgerView}
            />
          </ScrollReveal>
        )}

        {activeTab === 'batch' && (
          <ScrollReveal key="batch">
            <BatchJobsPanel
              onOpenRecord={(recordId) => {
                if (recordsScope !== 'exclude') {
                  setRecordsScope('exclude');
                }
                void fetchVerificationRecords('exclude');
                setRecordFocusId(recordId);
                openLedger('records');
              }}
              onGoToSettings={() => setActiveTab('settings')}
            />
          </ScrollReveal>
        )}

        {activeTab === 'settings' && (
          <ScrollReveal key="settings">
            <WorkbenchSettingsPanel
              onSaved={(settings) => setDefaultFocusKeys(settings.focusFields)}
              onAdminTokenStatus={setAdminTokenRequired}
              onOpenAuditLogs={() => setAuditModalOpen(true)}
              onIgnoreRulesChanged={() => void fetchIgnoreRules()}
            />
          </ScrollReveal>
        )}

        {activeTab === 'methodology' && (
          <ScrollReveal key="methodology">
            <div className="dir-tray">
              <div className="dir-sheet wb-studio-frame wb-sheet-pad">
                <MethodologyGuide />
              </div>
            </div>
          </ScrollReveal>
        )}

        {activeTab === 'roadmap' && (
          <ScrollReveal key="roadmap">
            <RoadmapPanel defaultAuthor={formatOperatorDisplay(operatorIdentity)} />
          </ScrollReveal>
        )}

        <DirectoryFooter
          templateCode={parsedData.control.template || '标准保单'}
          onOpenMethodology={() => setActiveTab('methodology')}
          onSelectTab={setActiveTab}
        />
      </main>

      <AuditLogsModal open={auditModalOpen} onClose={() => setAuditModalOpen(false)} />
    </div>
  );
}
