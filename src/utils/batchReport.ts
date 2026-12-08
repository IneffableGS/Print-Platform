import {
  BatchFinding,
  BatchJob,
  BatchJobItem,
  BatchJobReport,
  BatchReportCoreField,
  BatchReportCoreFieldSummary,
  BatchReportPolicyItem,
} from '../types/batch';

export interface CoreFieldCheckInput {
  fieldKey: string;
  fieldLabel?: string;
  oldPdfValue?: string;
  newPdfValue?: string;
  status?: string;
  page?: number | null;
  oldPage?: number | null;
  newPage?: number | null;
  note?: string;
  exempted?: boolean;
  exemptReason?: string;
}

export const BATCH_REPORT_VERSION = '1.0';
export const BATCH_REPORT_SCOPE = 'core_fields_only';
export const BATCH_REPORT_SCOPE_RULE =
  '仅关注核心字段，只要核心字段全部一致（含白名单豁免），即判定该电子保单一致';

export type BatchReportFilterMode = 'all' | 'inconsistent' | 'consistent';

const CONSISTENT_CHECK_STATUSES = new Set([
  'MATCH',
  'OLD_MATCH_XML_ONLY',
  'NEW_MATCH_XML_ONLY',
  'XML_ONLY',
]);

const EXECUTION_VERDICT_LABELS: Record<string, string> = {
  FAILED: '执行失败',
  INTERRUPTED: '已中断',
  SKIPPED: '已跳过',
  PENDING: '排队中',
  RUNNING: '执行中',
};

export interface CoreFieldEvaluationResult {
  consistent: boolean;
  verdict: 'CONSISTENT' | 'INCONSISTENT';
  verdictLabel: '一致' | '不一致';
  coreFieldSummary: BatchReportCoreFieldSummary;
  coreFields: BatchReportCoreField[];
  diffCoreFields: BatchReportCoreField[];
}

export function evaluateCoreFieldsConsistency(
  checksSnapshot: ReadonlyArray<CoreFieldCheckInput> | null | undefined,
  focusFields?: string[] | null
): CoreFieldEvaluationResult {
  const rawChecks = Array.isArray(checksSnapshot) ? checksSnapshot : [];
  const focusList = Array.isArray(focusFields) && focusFields.length > 0 ? focusFields : null;
  const focusSet = focusList ? new Set(focusList) : null;

  let selected = rawChecks;
  if (focusSet) {
    const overlap = rawChecks.filter((c) => focusSet.has(String(c.fieldKey || '')));
    if (overlap.length > 0) {
      selected = overlap;
    }
  }

  const coreFields: BatchReportCoreField[] = [];
  const diffCoreFields: BatchReportCoreField[] = [];
  let matchedCount = 0;
  let exemptedCount = 0;

  for (const check of selected) {
    const fieldKey = String(check.fieldKey || '');
    const fieldLabel = String(check.fieldLabel || fieldKey);
    const rawStatus = String(check.status || '');
    const exempted = Boolean(check.exempted);
    const isMatch = CONSISTENT_CHECK_STATUSES.has(rawStatus);
    const isConsistent = isMatch || exempted;

    if (exempted) {
      exemptedCount += 1;
    } else if (isMatch) {
      matchedCount += 1;
    }

    const entry: BatchReportCoreField = {
      fieldKey,
      fieldLabel,
      oldValue: String(check.oldPdfValue || ''),
      newValue: String(check.newPdfValue || ''),
      consistent: isConsistent,
      status: exempted ? 'EXEMPTED' : isMatch ? 'MATCH' : rawStatus || 'DIFF',
      rawStatus,
      exempted,
      oldPage: check.oldPage ?? check.page ?? null,
      newPage: check.newPage ?? check.page ?? null,
      note: String(check.exemptReason || check.note || ''),
    };
    coreFields.push(entry);
    if (!isConsistent) {
      diffCoreFields.push(entry);
    }
  }

  const consistent = diffCoreFields.length === 0;
  return {
    consistent,
    verdict: consistent ? 'CONSISTENT' : 'INCONSISTENT',
    verdictLabel: consistent ? '一致' : '不一致',
    coreFieldSummary: {
      total: coreFields.length,
      matched: matchedCount,
      exempted: exemptedCount,
      diff: diffCoreFields.length,
    },
    coreFields,
    diffCoreFields,
  };
}

function isCoreFieldFinding(finding: BatchFinding): boolean {
  if (finding.section === '核心保单字段') return true;
  if (
    finding.positionJson &&
    typeof finding.positionJson === 'object' &&
    finding.positionJson.source === 'core_field_check'
  ) {
    return true;
  }
  return false;
}

/**
 * Fallback client-side core-fields-only report builder when backend /report
 * endpoint is unavailable on an older server deployment.
 */
export function buildFallbackBatchReport(
  job: BatchJob,
  items: BatchJobItem[],
  findings: BatchFinding[],
  focusFields: string[] = []
): BatchJobReport {
  const findingsByItem = new Map<string, BatchFinding[]>();
  for (const f of findings) {
    if (!isCoreFieldFinding(f)) continue;
    const list = findingsByItem.get(f.itemId) || [];
    list.push(f);
    findingsByItem.set(f.itemId, list);
  }

  const policies: BatchReportPolicyItem[] = [];
  let consistentPolicies = 0;
  let inconsistentPolicies = 0;
  let failedPolicies = 0;
  let interruptedPolicies = 0;
  let skippedPolicies = 0;
  let pendingPolicies = 0;
  let totalCoreChecked = 0;
  let totalCoreExempted = 0;
  let totalCoreDiff = 0;

  for (const item of items) {
    const execStatus = item.status || 'PENDING';
    if (execStatus === 'SUCCESS') {
      const itemFindings = findingsByItem.get(item.id) || [];
      const coreFields: BatchReportCoreField[] = [];
      const diffCoreFields: BatchReportCoreField[] = [];
      let exempted = 0;

      for (const f of itemFindings) {
        const isExempted = (f.status || 'open') === 'exempted';
        if (isExempted) exempted += 1;
        const rawStatus =
          f.positionJson && typeof f.positionJson === 'object' && typeof f.positionJson.status === 'string'
            ? f.positionJson.status
            : '';
        const entry: BatchReportCoreField = {
          fieldKey: f.fieldKey || '',
          fieldLabel: f.fieldLabel || f.fieldKey || '',
          oldValue: f.oldValue || '',
          newValue: f.newValue || '',
          consistent: isExempted,
          status: isExempted ? 'EXEMPTED' : 'DIFF',
          rawStatus,
          exempted: isExempted,
          oldPage: f.oldPage ?? null,
          newPage: f.newPage ?? null,
          note: f.basis || '',
        };
        coreFields.push(entry);
        if (!isExempted) {
          diffCoreFields.push(entry);
        }
      }

      const consistent = diffCoreFields.length === 0;
      if (consistent) {
        consistentPolicies += 1;
      } else {
        inconsistentPolicies += 1;
      }
      totalCoreChecked += coreFields.length;
      totalCoreExempted += exempted;
      totalCoreDiff += diffCoreFields.length;

      policies.push({
        policyNo: item.policyNo,
        itemId: item.id,
        verificationRecordId: item.verificationRecordId ?? null,
        contractName: item.contractName || '',
        executionStatus: execStatus,
        consistent,
        verdict: consistent ? 'CONSISTENT' : 'INCONSISTENT',
        verdictLabel: consistent ? '一致' : '不一致',
        coreFieldSummary: {
          total: coreFields.length,
          matched: 0,
          exempted,
          diff: diffCoreFields.length,
        },
        coreFields,
        diffCoreFields,
        oldPdfName: item.oldPdfName || '',
        newPdfName: item.newPdfName || '',
        oldPageCount: item.oldPageCount ?? 0,
        newPageCount: item.newPageCount ?? 0,
        durationMs: item.durationMs ?? 0,
        pairingState: item.pairingState || 'PAIRED',
        skipReason: item.skipReason || '',
        errorMessage: item.errorMessage || '',
      });
    } else {
      let consistentVal: boolean | null = null;
      if (execStatus === 'FAILED') {
        failedPolicies += 1;
        consistentVal = false;
      } else if (execStatus === 'INTERRUPTED') {
        interruptedPolicies += 1;
        consistentVal = false;
      } else if (execStatus === 'SKIPPED') {
        skippedPolicies += 1;
      } else {
        pendingPolicies += 1;
      }

      policies.push({
        policyNo: item.policyNo,
        itemId: item.id,
        verificationRecordId: item.verificationRecordId ?? null,
        contractName: item.contractName || '',
        executionStatus: execStatus,
        consistent: consistentVal,
        verdict: execStatus,
        verdictLabel: EXECUTION_VERDICT_LABELS[execStatus] || execStatus,
        coreFieldSummary: {
          total: 0,
          matched: 0,
          exempted: 0,
          diff: 0,
        },
        coreFields: [],
        diffCoreFields: [],
        oldPdfName: item.oldPdfName || '',
        newPdfName: item.newPdfName || '',
        oldPageCount: item.oldPageCount ?? 0,
        newPageCount: item.newPageCount ?? 0,
        durationMs: item.durationMs ?? 0,
        pairingState: item.pairingState || 'PAIRED',
        skipReason: item.skipReason || '',
        errorMessage: item.errorMessage || '',
      });
    }
  }

  const comparedPolicies = consistentPolicies + inconsistentPolicies;
  const consistencyRate =
    comparedPolicies > 0 ? Math.round((consistentPolicies / comparedPolicies) * 10000) / 100 : 0;

  return {
    reportVersion: BATCH_REPORT_VERSION,
    reportScope: BATCH_REPORT_SCOPE,
    scopeRule: BATCH_REPORT_SCOPE_RULE,
    generatedAt: new Date().toISOString(),
    job: {
      id: job.id,
      name: job.name || job.id,
      status: job.status,
      trigger: job.trigger,
      source: job.source || '',
      actor: job.actor || '',
      createdAt: job.createdAt || null,
      startedAt: job.startedAt || null,
      finishedAt: job.finishedAt || null,
      durationMs: job.durationMs ?? 0,
      rulesVersion: job.rulesVersion || '',
      execVersion: job.execVersion || '1.0.0',
      s3Prefix: job.s3Prefix || '',
    },
    focusFields,
    summary: {
      totalPolicies: items.length,
      comparedPolicies,
      consistentPolicies,
      inconsistentPolicies,
      failedPolicies,
      interruptedPolicies,
      skippedPolicies,
      pendingPolicies,
      consistencyRate,
      totalCoreFieldsChecked: totalCoreChecked,
      matchedCoreFields: 0,
      exemptedCoreFields: totalCoreExempted,
      diffCoreFields: totalCoreDiff,
    },
    policies,
  };
}

export function filterBatchReportPolicies(
  report: BatchJobReport,
  mode: BatchReportFilterMode
): BatchJobReport {
  if (mode === 'all') return report;
  const filtered = report.policies.filter((p) =>
    mode === 'inconsistent' ? p.verdict === 'INCONSISTENT' : p.verdict === 'CONSISTENT'
  );
  return {
    ...report,
    policies: filtered,
  };
}

export function formatBatchReportJson(report: BatchJobReport): string {
  return JSON.stringify(report, null, 2);
}
