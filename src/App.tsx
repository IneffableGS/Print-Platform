import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  parseInsuranceXml,
  calculateDiffStats,
  generateAuditReport,
} from './utils/diffEngine';
import { decodeXmlBuffer, reconcileThreeWay } from './utils/pdfReconciler';
import {
  comparePageElements,
  mergeVisionOcrIntoPageElements,
  pageHasReliableVectorText,
} from './utils/pageElements';
import { contractRecognizer } from './config/newContractRecognizer';
import { recognizePdfPageLocally } from './utils/localOcr';
import { apiJson } from './utils/api';
import { resolvePolicyContractNo } from './utils/policyContractNo';
import {
  ContractFieldDiff,
  DomesticVisionProviderInfo,
  PageComparableElements,
  UploadedPdfDoc,
  VerificationMode,
  VerificationRecord,
  VerificationVerdict,
  VisionPageRecognitionResult,
} from './types/contract';
import { ThreeWayUploadPanel } from './components/ThreeWayUploadPanel';
import { RealPdfDualViewer } from './components/RealPdfDualViewer';
import { AiPageAuditState } from './components/PageElementsInspector';
import { MethodologyGuide } from './components/MethodologyGuide';
import { VerificationRecordsPanel } from './components/VerificationRecordsPanel';
import { BatchJobsPanel } from './components/BatchJobsPanel';
import { WorkbenchSettings, WorkbenchSettingsPanel } from './components/WorkbenchSettingsPanel';
import { defaultCoreFieldKeys } from './utils/coreFields';
import { UploadedContractsPanel } from './components/UploadedContractsPanel';
import { XmlInspectorModal } from './components/XmlInspectorModal';
import {
  DirectoryCollage,
  DirectoryEdgeScrims,
  DirectoryFloatingPillNav,
  DirectoryFooter,
  DirectoryStickyCta,
  buildCollageCards,
} from './components/DirectoryPrimitives';

type WorkbenchTab =
  | 'visual'
  | 'uploads'
  | 'reconciliation'
  | 'batch'
  | 'settings'
  | 'methodology';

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
  const [activeTab, setActiveTab] = useState<WorkbenchTab>('visual');
  const [defaultFocusKeys, setDefaultFocusKeys] = useState<string[]>(() => defaultCoreFieldKeys());
  const [selectedDiffId, setSelectedDiffId] = useState<string | null>(null);
  const [isXmlModalOpen, setIsXmlModalOpen] = useState(false);
  const [xmlSearchKeyword, setXmlSearchKeyword] = useState('');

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
  const [recordsLoading, setRecordsLoading] = useState<boolean>(false);
  const [recordsError, setRecordsError] = useState<string | null>(null);
  const [savingRecord, setSavingRecord] = useState<boolean>(false);
  const [saveRecordFormOpen, setSaveRecordFormOpen] = useState<boolean>(false);

  // Three-way uploaded files state
  const [xmlContent, setXmlContent] = useState<string>('');
  const [xmlFileName, setXmlFileName] = useState<string>('');
  const [xmlSize, setXmlSize] = useState<number>(0);
  const [isCustomXml, setIsCustomXml] = useState<boolean>(false);

  const [oldPdf, setOldPdf] = useState<UploadedPdfDoc | null>(null);
  const [newPdf, setNewPdf] = useState<UploadedPdfDoc | null>(null);
  const [isParsing, setIsParsing] = useState<boolean>(false);
  const [parseProgress, setParseProgress] = useState<{
    current: number;
    total: number;
  } | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);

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

  const oldPdfRef = useRef(oldPdf);
  const newPdfRef = useRef(newPdf);
  oldPdfRef.current = oldPdf;
  newPdfRef.current = newPdf;

  const fetchVerificationRecords = async () => {
    setRecordsLoading(true);
    setRecordsError(null);
    try {
      const { response, data } = await apiJson<{
        data?: { records?: VerificationRecord[] };
        error?: { message?: string };
      }>('/api/v1/verification-records');
      if (!response.ok || !data?.data?.records) {
        throw new Error(data?.error?.message || '获取对比验证记录失败');
      }
      setVerificationRecords(data.data.records || []);
    } catch (err) {
      setRecordsError(
        err instanceof Error ? err.message : '加载验证记录失败'
      );
    } finally {
      setRecordsLoading(false);
    }
  };

  useEffect(() => {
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

    fetchVerificationRecords();
  }, []);

  const parsedData = useMemo(() => parseInsuranceXml(xmlContent), [xmlContent]);

  const hasUploadedPdf = Boolean(oldPdf || newPdf);

  // Compute diffs & 3-way reconciliation across core XML checks + per-page elements
  const threeWayResult = useMemo(() => {
    if (!hasUploadedPdf) {
      return {
        checks: [],
        diffs: [] as ContractFieldDiff[],
        lineDiffs: [],
      };
    }

    const base = reconcileThreeWay(
      parsedData,
      xmlContent,
      oldPdf?.pages || [],
      newPdf?.pages || []
    );

    // Augment diffs with per-page element comparison diffs when both PDFs exist
    if (oldPdf && newPdf) {
      const maxPages = Math.max(oldPdf.pageCount, newPdf.pageCount);
      const extraDiffs: ContractFieldDiff[] = [];
      const existingKeys = new Set(
        base.diffs.map((d) => `${d.page}:${d.fieldLabel}`)
      );

      for (let p = 1; p <= maxPages; p++) {
        const oEl = oldPdf.pages.find((pg) => pg.pageNumber === p)?.elements;
        const nEl = newPdf.pages.find((pg) => pg.pageNumber === p)?.elements;
        const cmp = comparePageElements(p, oEl, nEl, parsedData);
        for (const item of cmp.diffs) {
          const dedupKey = `${p}:${item.elementLabel}`;
          if (existingKeys.has(dedupKey)) continue;
          existingKeys.add(dedupKey);
          const idNum = base.diffs.length + extraDiffs.length + 1;
          extraDiffs.push({
            id: `DIFF-${String(idNum).padStart(3, '0')}`,
            fieldKey: `Page${p}_${item.category}`,
            fieldLabel: `[第${p}页 ${item.sectionName}] ${item.elementLabel}`,
            page: p,
            xmlXPath: item.xmlValue
              ? `(承保XML参考值: ${item.xmlValue})`
              : `(第${p}页页面要素比对)`,
            xmlValue: item.xmlValue || item.oldValue,
            oldPlatformValue: item.oldValue,
            newPlatformValue: item.newValue,
            severity: item.severity,
            category:
              item.category === 'TABLE_CELL_DIFF'
                ? 'LOOP_PAGINATION_BUG'
                : item.category === 'CHECKBOX_STATE_DIFF'
                ? 'ENUM_CONVERSION_ERROR'
                : 'XPATH_MAPPING_ERROR',
            bbox: { x: 20, y: 20, w: 30, h: 4 },
            rootCause: item.note,
            fixRecommendation: `核对新平台模板第 ${p} 页「${item.sectionName}」的字段「${item.elementLabel}」数据源与渲染逻辑，确保与旧版一致。`,
            impactAnalysis:
              item.severity === 'blocker'
                ? '致命阻断(Blocker)：关键合同要素不一致。'
                : '严重缺陷(Major)：页面表单或表格要素存在偏差。',
            vtsPatch: `[Page_${p}: ${item.elementLabel}]\nExpected = "${item.oldValue}"`,
            xslfoPatch: `<!-- 第${p}页 ${item.elementLabel} 修复 -->`,
            javaPatch: `// 第${p}页 ${item.elementLabel} 核对`,
          });
        }
      }

      return {
        ...base,
        diffs: [...base.diffs, ...extraDiffs],
      };
    }

    return base;
  }, [hasUploadedPdf, parsedData, xmlContent, oldPdf, newPdf]);

  const diffs = threeWayResult.diffs;
  const stats = useMemo(() => calculateDiffStats(diffs), [diffs]);

  const handleUploadXml = async (file: File) => {
    setParseError(null);
    try {
      const buf = await file.arrayBuffer();
      const decoded = decodeXmlBuffer(buf);
      if (!decoded.includes('<')) {
        throw new Error('上传的文件不是有效的 XML 格式');
      }
      setXmlContent(decoded);
      setXmlFileName(file.name);
      setXmlSize(file.size);
      setIsCustomXml(true);
    } catch (err) {
      setParseError(
        err instanceof Error ? `XML 解析失败: ${err.message}` : 'XML 解析失败'
      );
    }
  };

  const handleUploadOldPdf = async (file: File) => {
    setParseError(null);
    setOcrError(null);
    setIsParsing(true);
    setParseProgress({ current: 0, total: 1 });
    try {
      const { parsePdfFile } = await import('./utils/pdfBrowser');
      const parsed = await parsePdfFile(file, (current, total) =>
        setParseProgress({ current, total })
      );
      setOldPdf(parsed);
    } catch (err) {
      setParseError(
        err instanceof Error
          ? `旧平台 PDF 解析失败: ${err.message}`
          : '旧平台 PDF 解析失败'
      );
    } finally {
      setIsParsing(false);
      setParseProgress(null);
    }
  };

  const handleUploadNewPdf = async (file: File) => {
    setParseError(null);
    setOcrError(null);
    setIsParsing(true);
    setParseProgress({ current: 0, total: 1 });
    try {
      const { parsePdfFile } = await import('./utils/pdfBrowser');
      const parsed = await parsePdfFile(file, (current, total) =>
        setParseProgress({ current, total })
      );
      setNewPdf(parsed);
    } catch (err) {
      setParseError(
        err instanceof Error
          ? `新平台 PDF 解析失败: ${err.message}`
          : '新平台 PDF 解析失败'
      );
    } finally {
      setIsParsing(false);
      setParseProgress(null);
    }
  };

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
    }>('/api/v1/pdf/recognize-page', {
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

      const remoteItems = queue.filter(
        (item) => contractRecognizer(item.side) === 'model_scene'
      );
      if (remoteItems.length > 0) {
        for (let index = queue.length - 1; index >= 0; index -= 1) {
          if (contractRecognizer(queue[index].side) === 'model_scene') {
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
          }>('/api/v1/pdf/recognize-batch', {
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
                : `本地规则预审发现第 ${pageNumber} 页（${cmp.sectionName}）存在 ${cmp.diffCount} 项要素级差异，请重点核查新平台模板映射。`,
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
                ? `核对新平台第 ${pageNumber} 页（${cmp.sectionName}）涉及差异字段的 XPath 取数、表格循环条件或字典转义配置。`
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
      }>('/api/v1/pdf/compare-page', {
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

  const handleRunAiPageAudit = async (pageNumber: number) => {
    const oldEl = oldPdf?.pages.find((p) => p.pageNumber === pageNumber)?.elements;
    const newEl = newPdf?.pages.find((p) => p.pageNumber === pageNumber)?.elements;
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
        }>('/api/v1/pdf/one-click-page', {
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
    setXmlContent('');
    setXmlFileName('');
    setXmlSize(0);
    setIsCustomXml(false);
    setOldPdf(null);
    setNewPdf(null);
    setParseError(null);
    setOcrError(null);
    setAiAuditMap({});
    setUsedVisionModels([]);
    setSelectedDiffId(null);
  };

  const exportSelectedVerificationRecords = () => {
    const selected = verificationRecords.filter((r) =>
      selectedExportIds.includes(r.id)
    );
    if (selected.length === 0) return;

    const blocks = selected.map((rec) => {
      const lines = [
        `# 电子保单对比验证归档记录 (${rec.id})`,
        '',
        `- **保单合同号**: ${rec.policyNo}`,
        `- **验证时间**: ${new Date(rec.createdAt).toLocaleString('zh-CN')}`,
        `- **印刷号**: ${rec.prtNo || '-'}`,
        `- **险种名称**: ${rec.productName || '-'} | **投保人**: ${rec.applicantName || '-'}`,
        `- **最终结论**: ${rec.verdict} | **审核人**: ${rec.reviewer}`,
        `- **审核备注**: ${rec.notes || '无'}`,
        '',
        '## 核心字段快照',
        '| 字段名 | XML 值 | 旧PDF值 | 新PDF值 | 比对结论 |',
        '| --- | --- | --- | --- | --- |',
        ...rec.checksSnapshot.map(
          (c) =>
            `| ${c.fieldLabel} | ${c.xmlValue || '-'} | ${c.oldPdfValue || '-'} | ${c.newPdfValue || '-'} | ${c.status} |`
        ),
        '',
      ];
      return lines.join('\n');
    });

    const blob = new Blob([blocks.join('\n---\n\n')], {
      type: 'text/markdown;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    const stamp = new Date().toISOString().slice(0, 10);
    link.download =
      selected.length === 1
        ? `验证记录_${selected[0].policyNo}_${selected[0].id}.md`
        : `偏差清单批量导出_${selected.length}份_${stamp}.md`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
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

    const checks = threeWayResult.checks;
    const matchedCount = checks.filter(
      (c) =>
        c.status === 'MATCH' ||
        c.status === 'OLD_MATCH_XML_ONLY' ||
        c.status === 'NEW_MATCH_XML_ONLY'
    ).length;

    const singleSideDiffCount = checks.filter(
      (c) =>
        c.status === 'NEW_PLATFORM_ERR' ||
        c.status === 'OLD_PLATFORM_DIFF' ||
        c.status === 'BOTH_DIFF'
    ).length;

    const diffCount =
      currentVerificationMode === 'THREE_WAY_REAL' ||
      currentVerificationMode === 'DEMO_BASELINE'
        ? diffs.length
        : Math.max(diffs.length, singleSideDiffCount);

    const suggestedVerdict: VerificationVerdict =
      currentVerificationMode === 'OLD_PDF_ONLY' ||
      currentVerificationMode === 'NEW_PDF_ONLY'
        ? diffCount > 0
          ? 'FAIL'
          : 'PENDING_RETEST'
        : diffCount === 0
        ? 'PASS'
        : 'FAIL';

    const policyNo = resolvePolicyContractNo({
      xmlContNo: parsedData.lcCont.contNo,
      xmlFileName,
      oldPdf,
      newPdf,
      checks,
    });

    return {
      policyNo,
      prtNo: parsedData.lcCont.prtNo || '',
      productName: parsedData.lcPol.riskName || '',
      applicantName: parsedData.lcCont.appntName || '',
      mode: currentVerificationMode,
      xmlFileName,
      oldPdfFileName: oldPdf?.fileName || '',
      oldPdfPageCount: oldPdf?.pageCount || 0,
      newPdfFileName: newPdf?.fileName || '',
      newPdfPageCount: newPdf?.pageCount || 0,
      suggestedVerdict,
      stats: {
        totalChecks: checks.length,
        matchedCount,
        diffCount,
        blockerCount: stats.blocker,
        majorCount: stats.major,
        minorCount: stats.minor,
        recognizedPages: allPages.length - pendingCount,
        totalPages: allPages.length,
      },
      visionModelsUsed: usedVisionModels,
    };
  }, [
    oldPdf,
    newPdf,
    threeWayResult.checks,
    diffs.length,
    currentVerificationMode,
    parsedData,
    xmlFileName,
    stats,
    usedVisionModels,
  ]);

  const handleCreateVerificationRecord = async (input: {
    verdict: VerificationVerdict;
    reviewer: string;
    notes: string;
  }) => {
    setSavingRecord(true);
    setRecordsError(null);
    try {
      const policyNo = resolvePolicyContractNo({
        xmlContNo: parsedData.lcCont.contNo,
        xmlFileName,
        oldPdf,
        newPdf,
        checks: threeWayResult.checks,
      });
      if (!policyNo) {
        throw new Error(
          '未能解析保单合同号。请确认承保 XML 含 ContNo，或 PDF/文件名中含合同号。'
        );
      }
      const payload = {
        ...currentSnapshotPreview,
        policyNo,
        verdict: input.verdict,
        reviewer: input.reviewer,
        notes: input.notes,
        source: 'MANUAL',
        checksSnapshot: threeWayResult.checks.map((c) => ({
          fieldKey: c.fieldKey,
          fieldLabel: c.fieldLabel,
          xmlValue: c.xmlValue,
          oldPdfValue: c.oldPdfValue,
          newPdfValue: c.newPdfValue,
          status: c.status,
          note: c.note,
        })),
        topDiffsSummary: diffs
          .slice(0, 10)
          .map((d) => `[${d.severity}] ${d.fieldLabel}: ${d.rootCause}`),
      };
      const { response, data } = await apiJson<{
        data?: { record?: VerificationRecord };
        error?: { message?: string };
      }>('/api/v1/verification-records', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify(payload),
      });
      const created = data?.data?.record;
      if (!response.ok || !created) {
        throw new Error(data?.error?.message || '保存对比验证记录失败');
      }
      setVerificationRecords((prev) => [created, ...prev]);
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
  };

  const handleDeleteVerificationRecord = async (id: string) => {
    setRecordsError(null);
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
  };

  const handleQuickSaveRecordClick = () => {
    setActiveTab('reconciliation');
    setSaveRecordFormOpen(true);
  };

  const handleInspectXml = (keyword?: string) => {
    if (keyword) setXmlSearchKeyword(keyword);
    setIsXmlModalOpen(true);
  };


  useEffect(() => {
    apiJson<{ data?: { settings?: WorkbenchSettings } }>('/api/v1/workbench-settings')
      .then(({ data }) => {
        const fields = data?.data?.settings?.focusFields;
        if (fields && fields.length > 0) setDefaultFocusKeys(fields);
      })
      .catch(() => {});
  }, []);

  const navItems = [
    { id: 'visual' as const, label: '对比验证', count: diffs.length },
    {
      id: 'uploads' as const,
      label: '上传合同',
      count: verificationRecords.length,
    },
    {
      id: 'reconciliation' as const,
      label: '偏差清单',
      count: verificationRecords.length,
    },
    { id: 'batch' as const, label: '批量任务' },
    { id: 'settings' as const, label: '设置' },
    { id: 'methodology' as const, label: '实施指南' },
  ];

  const exportEnabled =
    activeTab === 'reconciliation' && selectedExportIds.length > 0;
  const exportTitle =
    activeTab !== 'reconciliation'
      ? '仅在「偏差清单」页可导出'
      : selectedExportIds.length === 0
        ? '请先勾选保单合同号'
        : `导出已选 ${selectedExportIds.length} 份记录`;

  const collageCards = buildCollageCards({
    xmlFileName: xmlFileName || '尚未上传 XML',
    contNo: parsedData.lcCont.contNo,
    oldPdf,
    newPdf,
    checksCount: threeWayResult.checks.length,
    diffCount: diffs.length,
    recordsCount: verificationRecords.length,
    onOpenXml: () => handleInspectXml(),
    onGoVisual: () => setActiveTab('visual'),
    onGoUploads: () => setActiveTab('uploads'),
    onGoRecords: () => setActiveTab('reconciliation'),
  });

  return (
    <div className="min-h-screen bg-surface-1 text-ink-700 font-sans antialiased">
      <DirectoryEdgeScrims />
      <DirectoryFloatingPillNav
        items={navItems}
        activeId={activeTab}
        onSelect={setActiveTab}
      />

      <main className="relative z-10 mx-auto w-full max-w-[1120px] px-4 sm:px-8 pt-24 pb-28 space-y-12">
        <header className="space-y-5">
          <div className="wb-brand-lockup">
            <img
              src="/assets/rui-insurance-logo.jpg"
              alt="瑞众保险 RUI INSURANCE"
              className="wb-brand-logo"
            />
            <h1 className="wb-display">保险电子保单比对</h1>
          </div>
          {activeTab === 'visual' && (
            <div className="pt-2">
              <DirectoryCollage cards={collageCards} />
            </div>
          )}
        </header>

        {activeTab === 'visual' && (
          <div className="space-y-12">
            <ThreeWayUploadPanel
              xmlFileName={xmlFileName}
              xmlSize={xmlSize}
              isCustomXml={isCustomXml}
              oldPdf={oldPdf}
              newPdf={newPdf}
              isParsing={isParsing}
              parseProgress={parseProgress}
              parseError={parseError}
              onUploadXml={handleUploadXml}
              onUploadOldPdf={handleUploadOldPdf}
              onUploadNewPdf={handleUploadNewPdf}
              onClearOldPdf={() => setOldPdf(null)}
              onClearNewPdf={() => setNewPdf(null)}
              onResetWorkspace={handleResetWorkspace}
            />

            {hasUploadedPdf ? (
              <section className="space-y-4" aria-label="验证对比展示">
                <h2 className="wb-title">验证对比展示</h2>
                <div className="dir-tray">
                  <div className="dir-sheet overflow-x-auto p-5 sm:p-6">
                    <RealPdfDualViewer
                      parsedXml={parsedData}
                      oldPdf={oldPdf}
                      newPdf={newPdf}
                      checks={threeWayResult.checks}
                      diffs={diffs}
                      lineDiffs={threeWayResult.lineDiffs}
                      selectedDiffId={selectedDiffId}
                      visionConfigured={visionConfigured}
                      modelPlatformConfigured={modelPlatformConfigured}
                      modelPlatformModel={modelPlatformModel}
                      visionProviders={visionProviders}
                      ocrInProgress={ocrInProgress}
                      ocrError={ocrError}
                      aiAuditMap={aiAuditMap}
                      onSelectDiff={(id) => setSelectedDiffId(id)}
                      onRecognizeSinglePage={handleRecognizeSinglePage}
                      onOneClickVerify={handleOneClickVerify}
                      onRunAiPageAudit={handleRunAiPageAudit}
                      onSaveVerificationRecord={handleQuickSaveRecordClick}
                    />
                  </div>
                </div>
              </section>
            ) : (
              <section className="space-y-4" aria-label="验证对比展示">
                <h2 className="wb-title">验证对比展示</h2>
                <div className="dir-tray">
                  <div className="dir-sheet px-8 py-16 text-center space-y-3">
                    <p className="wb-title">尚未上传合同 PDF</p>
                    <p className="wb-meta">
                      请上传旧平台与新平台 PDF 后查看双屏对比。
                    </p>
                  </div>
                </div>
              </section>
            )}
          </div>
        )}

        {activeTab === 'uploads' && (
          <UploadedContractsPanel
            xmlFileName={xmlFileName}
            xmlSize={xmlSize}
            isCustomXml={isCustomXml}
            oldPdf={oldPdf}
            newPdf={newPdf}
            records={verificationRecords}
            loading={recordsLoading}
            error={recordsError}
            onRefresh={fetchVerificationRecords}
          />
        )}

        {activeTab === 'reconciliation' && (
          <div className="dir-tray">
            <div className="dir-sheet p-3 sm:p-4">
              <VerificationRecordsPanel
                records={verificationRecords}
                loading={recordsLoading}
                error={recordsError}
                saving={savingRecord}
                saveFormOpen={saveRecordFormOpen}
                onToggleSaveForm={setSaveRecordFormOpen}
                currentSnapshotPreview={currentSnapshotPreview}
                visionProviders={visionProviders}
                selectedExportIds={selectedExportIds}
                onChangeSelectedExportIds={setSelectedExportIds}
                onCreateRecord={handleCreateVerificationRecord}
                onUpdateRecord={handleUpdateVerificationRecord}
                onDeleteRecord={handleDeleteVerificationRecord}
                onRefresh={fetchVerificationRecords}
              />
            </div>
          </div>
        )}

        {activeTab === 'batch' && (
          <div className="dir-tray">
            <div className="dir-sheet p-3 sm:p-4">
              <BatchJobsPanel />
            </div>
          </div>
        )}


        {activeTab === 'settings' && (
          <div className="dir-tray">
            <div className="dir-sheet p-4 sm:p-5">
              <WorkbenchSettingsPanel onSaved={(settings) => setDefaultFocusKeys(settings.focusFields)} />
            </div>
          </div>
        )}

        {activeTab === 'methodology' && (
          <div className="dir-tray">
            <div className="dir-sheet p-4">
              <MethodologyGuide />
            </div>
          </div>
        )}

        <DirectoryStickyCta
          onSaveRecord={handleQuickSaveRecordClick}
          onExportReport={exportSelectedVerificationRecords}
          diffCount={diffs.length}
          exportEnabled={exportEnabled}
          exportTitle={exportTitle}
        />

        <DirectoryFooter
          templateCode={parsedData.control.template || '标准保单'}
          onOpenMethodology={() => setActiveTab('methodology')}
        />
      </main>

      <XmlInspectorModal
        isOpen={isXmlModalOpen}
        onClose={() => setIsXmlModalOpen(false)}
        highlightKeyword={xmlSearchKeyword}
        xmlContent={xmlContent}
        fileName={xmlFileName || '未命名.xml'}
      />
    </div>
  );
}
