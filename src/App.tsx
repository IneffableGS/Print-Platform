import React, { useEffect, useMemo, useState } from 'react';
import { SAMPLE_XML_RAW } from './data/sampleXml';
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
import {
  ContractFieldDiff,
  DomesticVisionProviderInfo,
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
import { XmlInspectorModal } from './components/XmlInspectorModal';
import { VerificationRecordsPanel } from './components/VerificationRecordsPanel';
import { UploadedContractsPanel } from './components/UploadedContractsPanel';
import { FileCode2, Download, BookmarkCheck } from 'lucide-react';

const DEFAULT_XML_NAME = '2026155082668088___faker_-____2fc388cc.xml';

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
  const [activeTab, setActiveTab] = useState<
    'visual' | 'uploads' | 'reconciliation' | 'methodology'
  >('visual');
  const [selectedDiffId, setSelectedDiffId] = useState<string | null>(null);
  const [isXmlModalOpen, setIsXmlModalOpen] = useState<boolean>(false);
  const [xmlSearchKeyword, setXmlSearchKeyword] = useState<string>('');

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
  const [xmlContent, setXmlContent] = useState<string>(SAMPLE_XML_RAW);
  const [xmlFileName, setXmlFileName] = useState<string>(DEFAULT_XML_NAME);
  const [xmlSize, setXmlSize] = useState<number>(SAMPLE_XML_RAW.length);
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

  const fetchVerificationRecords = async () => {
    setRecordsLoading(true);
    setRecordsError(null);
    try {
      const r = await fetch('/api/v1/verification-records');
      const data = await r.json();
      if (!r.ok || !data?.data?.records) {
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
    fetch('/api/v1/pdf/vision-health')
      .then((r) => r.json())
      .then((data) => {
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

    const response = await fetch('/api/v1/pdf/recognize-page', {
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

    const data = await response.json();
    if (!response.ok || !data?.data?.result) {
      const err = new Error(data?.error?.message || `第 ${pageNumber} 页 AI 识别失败`) as Error & {
        isQuotaExhausted?: boolean;
      };
      err.isQuotaExhausted = Boolean(data?.error?.isQuotaExhausted);
      throw err;
    }
    const resObj = data.data.result as VisionPageRecognitionResult;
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

    if (oldPdf) {
      for (const pg of oldPdf.pages) {
        if (pg.elements?.needsVisionOcr) {
          queue.push({ side: 'old', pageNumber: pg.pageNumber, doc: oldPdf });
        }
      }
    }
    if (newPdf) {
      for (const pg of newPdf.pages) {
        if (pg.elements?.needsVisionOcr) {
          queue.push({ side: 'new', pageNumber: pg.pageNumber, doc: newPdf });
        }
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
        ? '正在渲染页图并提交 AI 基座识别'
        : visionConfigured
          ? '正在渲染图片页并打包提交 AI 识别'
          : '正在启动内置本地 OCR 批量识别',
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
          const response = await fetch('/api/v1/pdf/recognize-batch', {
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
          const data = await response.json();

          if (!response.ok || !Array.isArray(data?.data?.results)) {
            const err = new Error(
              data?.error?.message || '批量 AI 视觉识别请求失败'
            ) as Error & { isQuotaExhausted?: boolean };
            err.isQuotaExhausted = Boolean(data?.error?.isQuotaExhausted);
            throw err;
          }

          const results = data.data.results as VisionPageRecognitionResult[];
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

  const handleRunAiPageAudit = async (pageNumber: number) => {
    const oldEl = oldPdf?.pages.find((p) => p.pageNumber === pageNumber)?.elements;
    const newEl = newPdf?.pages.find((p) => p.pageNumber === pageNumber)?.elements;
    if (!oldEl || !newEl) return;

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
                : [`已核对键值对 ${Math.max(oldEl.keyValues.length, newEl.keyValues.length)} 项、表格 ${Math.max(oldEl.tables.length, newEl.tables.length)} 张，未发现异常。`],
            templateFixSuggestion:
              cmp.diffs.length > 0
                ? `核对新平台第 ${pageNumber} 页（${cmp.sectionName}）涉及差异字段的 XPath 取数、表格循环条件或字典转义配置。`
                : '本页规则预审通过；如含电子印章/二维码，建议配置 AI 基座平台（GLM-5.3-Flash）进一步做语义复核。',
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
      const response = await fetch('/api/v1/pdf/compare-page', {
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
      const data = await response.json();
      if (!response.ok || !data?.data) {
        throw new Error(data?.error?.message || 'AI 语义核对失败');
      }
      setAiAuditMap((prev) => ({
        ...prev,
        [pageNumber]: { loading: false, result: data.data.aiAudit },
      }));
      if (data.data?.aiAudit?.modelUsed) {
        const tag = data.data.aiAudit.providerUsed
          ? `${data.data.aiAudit.providerUsed} (${data.data.aiAudit.modelUsed})`
          : String(data.data.aiAudit.modelUsed);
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
      setOcrError(err instanceof Error ? err.message : 'AI 语义核对失败');
    }
  };

  const handleResetWorkspace = () => {
    setXmlContent(SAMPLE_XML_RAW);
    setXmlFileName(DEFAULT_XML_NAME);
    setXmlSize(SAMPLE_XML_RAW.length);
    setIsCustomXml(false);
    setOldPdf(null);
    setNewPdf(null);
    setParseError(null);
    setOcrError(null);
    setAiAuditMap({});
    setUsedVisionModels([]);
    setSelectedDiffId(null);
  };

  const handleNavigateToFix = (diffId: string) => {
    setSelectedDiffId(diffId);
    setActiveTab('visual');
  };

  const handleInspectXml = (keyword?: string) => {
    if (keyword) setXmlSearchKeyword(keyword);
    setIsXmlModalOpen(true);
  };

  const exportAuditReport = () => {
    const reportText = generateAuditReport(parsedData, diffs, {
      fileName: xmlFileName,
      illustrative: !hasUploadedPdf,
      scopeNote: !hasUploadedPdf
        ? '内置样例推演，不能作为生产保单的上线结论'
        : oldPdf && newPdf
          ? '真实三方比对（承保 XML × 旧平台 PDF × 新平台 PDF）'
          : '单边预核对，缺少对侧 PDF，不能作为上线结论',
    });
    const blob = new Blob([reportText], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `新旧电子保单打印平台对比分析与定责报告_${parsedData.lcCont.contNo}.md`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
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

    return {
      policyNo: parsedData.lcCont.contNo || '未知保单号',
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
      const payload = {
        ...currentSnapshotPreview,
        verdict: input.verdict,
        reviewer: input.reviewer,
        notes: input.notes,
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
      const res = await fetch('/api/v1/verification-records', {
        method: 'POST',
        headers: jsonHeaders(),
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || !data?.data?.record) {
        throw new Error(data?.error?.message || '保存对比验证记录失败');
      }
      setVerificationRecords((prev) => [data.data.record, ...prev]);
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
    const res = await fetch(`/api/v1/verification-records/${id}`, {
      method: 'PATCH',
      headers: jsonHeaders(),
      body: JSON.stringify(patch),
    });
    const data = await res.json();
    if (!res.ok || !data?.data?.record) {
      const msg = data?.error?.message || '更新验证记录失败';
      setRecordsError(msg);
      throw new Error(msg);
    }
    setVerificationRecords((prev) =>
      prev.map((r) => (r.id === id ? data.data.record : r))
    );
  };

  const handleDeleteVerificationRecord = async (id: string) => {
    setRecordsError(null);
    const res = await fetch(`/api/v1/verification-records/${id}`, {
      method: 'DELETE',
    });
    const data = await res.json();
    if (!res.ok || !data?.data?.deleted) {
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

  const tabClass = (active: boolean) =>
    `wb-nav shrink-0 ${active ? 'wb-nav-active' : ''}`;

  return (
    <div className="min-h-screen bg-surface-1 text-ink-700 flex flex-col font-sans antialiased">
      <header className="sticky top-0 z-30 bg-surface-1">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 pt-6 pb-4 flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
          <div className="min-w-0 max-w-xl">
            <div className="flex items-center gap-2.5">
              <div className="grid size-8 place-items-center rounded-md bg-brand-600 text-[11px] font-semibold tracking-wide text-white shrink-0">
                RUI
              </div>
              <h1 className="text-[15px] font-medium leading-[22.5px] text-ink-900">
                保险电子保单比对
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-1.5 flex-wrap justify-end">
            <span
              className={`wb-badge ${
                modelPlatformConfigured || visionConfigured
                  ? 'wb-badge-success'
                  : 'wb-badge-brand'
              }`}
            >
              {modelPlatformConfigured
                ? `AI 基座已配置 · ${modelPlatformModel}`
                : visionConfigured
                  ? '视觉模型已配置'
                  : '视觉模型未配置 · 可走本地 OCR'}
            </span>
            <button
              onClick={handleQuickSaveRecordClick}
              className="wb-btn-primary"
            >
              <BookmarkCheck className="w-3.5 h-3.5" />
              <span>保存验证记录</span>
            </button>

            <button
              onClick={() => handleInspectXml()}
              className="wb-btn-ghost"
            >
              <FileCode2 className="w-3.5 h-3.5 text-brand-600" />
              <span>查看原始承保XML</span>
            </button>

            <button
              onClick={exportAuditReport}
              className="wb-btn-secondary"
            >
              <Download className="w-3.5 h-3.5" />
              <span>导出偏差清单</span>
            </button>
          </div>
        </div>

        <div
          role="status"
          className="max-w-7xl mx-auto px-4 sm:px-8 pb-1 flex flex-wrap items-baseline justify-end gap-x-6 gap-y-2 text-[15px] font-medium leading-[22.5px]"
        >
          <div className="flex items-center gap-4 font-mono text-[12px] font-medium tabular-nums text-ink-600">
            <span className="text-danger">致命 {stats.blocker}</span>
            <span className="text-warning">严重 {stats.major}</span>
            <span className="text-brand-700">轻微 {stats.minor}</span>
          </div>
        </div>

        <nav
          aria-label="工作台步骤"
          className="max-w-7xl mx-auto px-2 sm:px-6 pb-3 flex gap-0.5 overflow-x-auto"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'visual'}
            title="视觉双屏与逐页对比要素"
            onClick={() => setActiveTab('visual')}
            className={tabClass(activeTab === 'visual')}
          >
            <span className="wb-nav-dot" aria-hidden="true" />
            <span>视觉双屏</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'uploads'}
            title="已上传合同文件一览"
            onClick={() => setActiveTab('uploads')}
            className={tabClass(activeTab === 'uploads')}
          >
            <span className="wb-nav-dot" aria-hidden="true" />
            <span>上传合同</span>
            <span className="wb-count">{verificationRecords.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'reconciliation'}
            title="已验证保单偏差清单"
            onClick={() => setActiveTab('reconciliation')}
            className={tabClass(activeTab === 'reconciliation')}
          >
            <span className="wb-nav-dot" aria-hidden="true" />
            <span>偏差清单</span>
            <span className="wb-count">{verificationRecords.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'methodology'}
            title="技术方案与实施指南"
            onClick={() => setActiveTab('methodology')}
            className={tabClass(activeTab === 'methodology')}
          >
            <span className="wb-nav-dot" aria-hidden="true" />
            <span>实施指南</span>
          </button>
        </nav>
        <div className="h-px bg-border-strong" />
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-8 py-6 space-y-6">
        {activeTab === 'visual' && (
          <>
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
                onNavigateToFix={handleNavigateToFix}
                onRecognizeSinglePage={handleRecognizeSinglePage}
                onBatchRecognizePending={handleBatchRecognizePending}
                onRunAiPageAudit={handleRunAiPageAudit}
                onSaveVerificationRecord={handleQuickSaveRecordClick}
              />
            ) : (
              <div className="wb-card px-5 py-12 text-center space-y-2">
                <p className="text-[15px] font-medium text-ink-900">
                  尚未上传合同 PDF
                </p>
                <p className="text-[13px] font-medium text-ink-600">
                  请在上方上传旧平台与新平台 PDF 后查看双屏对比。不再展示样例双屏。
                </p>
              </div>
            )}
          </>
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
          <VerificationRecordsPanel
            records={verificationRecords}
            loading={recordsLoading}
            error={recordsError}
            saving={savingRecord}
            saveFormOpen={saveRecordFormOpen}
            onToggleSaveForm={setSaveRecordFormOpen}
            currentSnapshotPreview={currentSnapshotPreview}
            visionProviders={visionProviders}
            onCreateRecord={handleCreateVerificationRecord}
            onUpdateRecord={handleUpdateVerificationRecord}
            onDeleteRecord={handleDeleteVerificationRecord}
            onRefresh={fetchVerificationRecords}
          />
        )}

        {activeTab === 'methodology' && <MethodologyGuide />}
      </main>

      <XmlInspectorModal
        isOpen={isXmlModalOpen}
        onClose={() => setIsXmlModalOpen(false)}
        highlightKeyword={xmlSearchKeyword}
        xmlContent={xmlContent}
        fileName={xmlFileName}
      />

      <footer className="mt-10 px-4 sm:px-8 py-8 text-[13px] font-medium text-ink-600">
        <div className="max-w-7xl mx-auto flex flex-wrap items-baseline justify-end gap-3 border-t border-border-strong pt-6">
          <p className="font-mono text-[12px] tabular-nums">
            模板 {parsedData.control.template} · 规则引擎 V4.0
          </p>
        </div>
      </footer>
    </div>
  );
}
