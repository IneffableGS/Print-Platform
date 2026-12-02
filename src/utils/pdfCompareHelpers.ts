import {
  DIFF_TYPE_LABEL,
  DocumentTypeOption,
  PdfCompareDiff,
  PdfCompareDiffType,
  PdfCompareTask,
  PdfVisualPage,
} from '../types/pdfCompare';

export const DOCUMENT_TYPE_LABELS: Record<DocumentTypeOption | string, string> = {
  auto: '自动识别',
  policy_contract: '电子保单',
  product_manual: '产品说明书',
  generic_doc: '通用文档',
};

export const COVERAGE_STATUS_LABEL: Record<string, string> = {
  verified: '已核验',
  partial: '部分核验',
  unverified: '未核验',
  failed: '异常',
  skipped: '已跳过',
  error: '异常',
};

export const LLM_ASSIST_STATUS_LABEL: Record<string, string> = {
  completed: '已完成（只读辅助）',
  disabled_by_setting: '全局设置已关闭',
  disabled_by_task: '本次任务已关闭',
  degraded_unconfigured: '未配置大模型（已平滑降级）',
  degraded_timeout: '模型超时（已平滑降级）',
  degraded_error: '调用异常（已平滑降级）',
  skipped: '已跳过',
};

/**
 * Resolve visual heatmap pair strictly for the currently visible pages.
 * Fixes V-10 by never falling back to `visualPages[0]` on unmatched/reflowed pages.
 */
export function resolveHeatmapPair(
  visualPages: PdfVisualPage[] | undefined,
  currentPage: number,
  shownRightPage: number,
): PdfVisualPage | null {
  if (!visualPages || visualPages.length === 0) return null;
  return (
    visualPages.find(
      (item) => item.oldPage === currentPage && item.newPage === shownRightPage,
    ) ??
    visualPages.find((item) => item.oldPage === currentPage) ??
    null
  );
}

/**
 * Fixes V-13: when authoritative backend engine results are available,
 * never merge local heuristic page-comparison element diffs into changeCards.
 */
export function shouldIncludeLocalComparisonDiffs(
  enginePhase: 'idle' | 'running' | 'succeeded' | 'failed',
  engineTask: PdfCompareTask | null | undefined,
): boolean {
  return !(enginePhase === 'succeeded' && Boolean(engineTask));
}

export function isInformationalDiff(diff: Pick<PdfCompareDiff, 'risk' | 'evidence'>): boolean {
  return diff.risk === 'low' && Boolean(diff.evidence?.informational);
}

export function formatDiffTypeLabel(diffType: PdfCompareDiffType | string): string {
  return DIFF_TYPE_LABEL[diffType as PdfCompareDiffType] || String(diffType || '未分类');
}

export function hasReflowOrMultiPageMatches(task: PdfCompareTask | null | undefined): boolean {
  if (!task) return false;
  if ((task.summary?.globalReflow?.windowCount ?? 0) > 0) return true;
  return (task.pageMatches || []).some(
    (m) => !m.confident || m.relation !== 'one_to_one',
  );
}

export function resolveArchiveIdentityPayload(input: {
  engineTask?: PdfCompareTask | null;
  fallbackPolicyNo?: string;
  selectedDocumentType?: DocumentTypeOption;
}): {
  documentType: string;
  documentKey: string;
  policyNo: string;
} {
  const { engineTask, fallbackPolicyNo = '', selectedDocumentType = 'auto' } = input;
  const docType =
    engineTask?.documentIdentity?.documentType ||
    engineTask?.documentType ||
    (selectedDocumentType !== 'auto' ? selectedDocumentType : 'policy_contract');
  const rawPolicyNo = (
    engineTask?.documentIdentity?.policyNo ||
    fallbackPolicyNo ||
    ''
  ).trim();
  const docKey = (
    engineTask?.documentIdentity?.documentKey ||
    rawPolicyNo ||
    engineTask?.newFile?.name ||
    engineTask?.oldFile?.name ||
    '未命名文档'
  ).trim();
  return {
    documentType: docType,
    documentKey: docKey,
    policyNo: docType === 'policy_contract' ? rawPolicyNo || docKey : rawPolicyNo,
  };
}
