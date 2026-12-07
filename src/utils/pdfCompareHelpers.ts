import { ThreeWayFieldCheck, ThreeWayStatus, VerificationRecord } from '../types/contract';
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
  partially_verified: '部分核验',
  partial_gm: '部分核验（含缺口）',
  partial: '部分核验',
  skipped_by_mode: '按模式跳过',
  degraded: '已降级',
  unverified: '未核验',
  not_present: '无该对象',
  not_needed: '无需执行',
  not_run: '未执行',
  pending: '待处理',
  failed: '失败',
  skipped: '已跳过',
  error: '异常',
};

export const LLM_ASSIST_STATUS_LABEL: Record<string, string> = {
  completed: '已完成（只读辅助）',
  disabled_by_setting: '全局设置已关闭',
  disabled_by_task: '本次任务已关闭',
  skipped_no_complex_diffs: '无复杂差异已跳过',
  degraded_unconfigured: '未配置大模型（已平滑降级）',
  degraded_timeout: '模型超时（已平滑降级）',
  degraded_error: '调用异常（已平滑降级）',
  skipped: '已跳过',
};

/**
 * Resolve visual heatmap pair strictly for the exact currently paired pages.
 * Fixes V-10 by never falling back to `visualPages[0]` or mismatched page pairs.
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
    ) ?? null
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

const RAW_HEX_HASH_RE = /^[0-9a-f]{8,64}$/i;
const WHOLE_PAGE_TECH_KINDS = new Set([
  'global_margin_shift',
  'visual_shift',
  'page_geometry',
  'dense_drawing_mismatch',
  'metadata',
  'digital_signature',
]);

/**
 * Determine whether a highlight box is oversized (>50% of page area) or represents a
 * whole-page/technical diff that must NEVER paint a red translucent overlay across the page.
 */
export function isOversizedOrWholePageHighlight(
  box: { w: number; h: number } | null | undefined,
  diff?: Pick<PdfCompareDiff, 'diffType' | 'evidence'> | null,
): boolean {
  if (box) {
    const areaRatio = (Math.max(0, box.w) * Math.max(0, box.h)) / 10000;
    if (areaRatio > 0.5) return true;
  }
  if (!diff) return false;
  if (diff.diffType === 'technical') return true;
  const kind = String(diff.evidence?.kind || '');
  return WHOLE_PAGE_TECH_KINDS.has(kind);
}

function describeBoxRegion(box: { x: number; y: number; w: number; h: number } | null | undefined): string {
  if (!box) return '';
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  const vPos = cy < 33 ? '上部' : cy > 67 ? '下部' : '中部';
  const hPos = cx < 33 ? '左侧' : cx > 67 ? '右侧' : '居中';
  return `页面${hPos}${vPos}`;
}

/**
 * Format diff card text for business reviewers so raw SHA256 hex prefixes (e.g. `1e617c9eae29`)
 * are never exposed directly as user-facing diff content.
 */
export function formatReadableDiffText(
  diff: Pick<PdfCompareDiff, 'diffType' | 'oldText' | 'newText' | 'oldBBox' | 'newBBox' | 'evidence'>,
  side: 'old' | 'new',
): string {
  const raw = String(side === 'old' ? diff.oldText || '' : diff.newText || '').trim();
  const kind = String(diff.evidence?.kind || '');
  const box = side === 'old' ? diff.oldBBox || diff.newBBox : diff.newBBox || diff.oldBBox;
  const sideLabel = side === 'old' ? '基准版' : '候选版';
  const region = describeBoxRegion(box);

  if (kind === 'image_content' || (diff.diffType === 'graphic' && RAW_HEX_HASH_RE.test(raw))) {
    const loc = region ? `（${sideLabel} · ${region}）` : `（${sideLabel}）`;
    return `局部图像内容存在差异${loc}`;
  }

  if (RAW_HEX_HASH_RE.test(raw) && (diff.diffType === 'graphic' || diff.diffType === 'technical')) {
    return region ? `局部视觉指纹不一致（${sideLabel} · ${region}）` : `局部视觉指纹不一致（${sideLabel}）`;
  }

  if (kind === 'visual_content' && raw) {
    const loc = region ? ` · ${region}` : '';
    return `局部渲染图像差异（${raw}${loc}）`;
  }

  return raw;
}

export function hasReflowOrMultiPageMatches(task: PdfCompareTask | null | undefined): boolean {
  if (!task) return false;
  if ((task.summary?.globalReflow?.windowCount ?? 0) > 0) return true;
  return (task.pageMatches || []).some(
    (m) => !m.confident || m.relation !== 'one_to_one',
  );
}

const VALID_THREE_WAY_STATUS = new Set<ThreeWayStatus>([
  'MATCH',
  'OLD_MATCH_XML_ONLY',
  'NEW_MATCH_XML_ONLY',
  'OLD_PLATFORM_DIFF',
  'NEW_PLATFORM_ERR',
  'BOTH_DIFF',
  'XML_ONLY',
]);

export function mapEngineCoreChecksToThreeWay(task: PdfCompareTask): ThreeWayFieldCheck[] {
  return (task.coreChecks || []).map((chk) => {
    const rawStatus = String(chk.status || 'MATCH') as ThreeWayStatus;
    const status: ThreeWayStatus = VALID_THREE_WAY_STATUS.has(rawStatus) ? rawStatus : 'OLD_PLATFORM_DIFF';
    const severity =
      status === 'NEW_PLATFORM_ERR' || status === 'BOTH_DIFF'
        ? 'blocker'
        : status === 'OLD_PLATFORM_DIFF'
          ? 'major'
          : 'minor';
    return {
      id: `engine-check:${chk.fieldKey}`,
      fieldKey: chk.fieldKey,
      fieldLabel: chk.fieldLabel,
      xmlXPath: `doc://${task.documentType || 'policy_contract'}/${chk.fieldKey}`,
      xmlValue: String(chk.xmlValue || ''),
      oldPdfValue: String(chk.oldPdfValue || ''),
      newPdfValue: String(chk.newPdfValue || ''),
      status,
      severity,
      page: Number(chk.newPage ?? chk.oldPage ?? 1),
      oldPage: chk.oldPage ?? null,
      newPage: chk.newPage ?? null,
      note: String(chk.note || ''),
    };
  });
}

export function recordGroupKey(
  rec: Pick<VerificationRecord, 'id' | 'documentType' | 'documentKey' | 'policyNo'>,
): string {
  const docType = (rec.documentType || 'policy_contract').trim() || 'policy_contract';
  const docKey = (rec.documentKey || rec.policyNo || rec.id || '').trim();
  return `${docType}::${docKey}`;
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
    (docType === 'policy_contract' ? fallbackPolicyNo : '') ||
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
