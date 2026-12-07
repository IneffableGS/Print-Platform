import { IgnoreRule, ThreeWayFieldCheck } from '../types/contract';
import { PdfBBoxPct, PdfCompareDiff } from '../types/pdfCompare';

export interface RuleMatchContext {
  policyNo?: string;
  productName?: string;
  oldFileName?: string;
  newFileName?: string;
}

const NON_BLOCKING_STATUSES = new Set([
  'MATCH',
  'OLD_MATCH_XML_ONLY',
  'NEW_MATCH_XML_ONLY',
  'XML_ONLY',
]);

function templateMatches(rule: IgnoreRule, ctx: RuleMatchContext): boolean {
  const prefix = (rule.templatePrefix || '').trim().toLowerCase();
  if (!prefix) return true;
  const haystacks = [
    ctx.policyNo || '',
    ctx.productName || '',
    ctx.oldFileName || '',
    ctx.newFileName || '',
  ].map((s) => s.trim().toLowerCase());
  return haystacks.some((h) => h && (h.startsWith(prefix) || h.includes(prefix)));
}

function fieldMatchesText(rule: IgnoreRule, candidates: string[]): boolean {
  const key = (rule.fieldKey || '').trim().toLowerCase();
  if (!key) return false;
  return candidates.some((raw) => {
    const t = (raw || '').trim().toLowerCase();
    if (!t) return false;
    return t === key || (key.length >= 2 && t.includes(key));
  });
}

function bboxPctToUnit(
  bbox?: PdfBBoxPct | null
): [number, number, number, number] | null {
  if (!bbox) return null;
  const x = Number(bbox.x);
  const y = Number(bbox.y);
  const w = Number(bbox.w);
  const h = Number(bbox.h);
  if (![x, y, w, h].every((v) => Number.isFinite(v))) return null;
  if (w <= 0 && h <= 0) return null;
  const rx1 = Math.max(0, Math.min(1, x / 100));
  const ry1 = Math.max(0, Math.min(1, y / 100));
  const rx2 = Math.max(rx1, Math.min(1, (x + Math.max(w, 0.2)) / 100));
  const ry2 = Math.max(ry1, Math.min(1, (y + Math.max(h, 0.2)) / 100));
  return [rx1, ry1, rx2, ry2];
}

function visualWithinTolerance(diff: PdfCompareDiff, tolerance: number): boolean {
  if (tolerance >= 1) return true;
  const evidence = diff.evidence || {};
  const hasVisualScore =
    diff.diffType === 'graphic' ||
    typeof evidence.ssimBefore === 'number' ||
    typeof evidence.ssimAfter === 'number';
  if (!hasVisualScore) return true;
  const scores: number[] = [];
  if (typeof evidence.ssimAfter === 'number') scores.push(evidence.ssimAfter);
  if (typeof evidence.ssimBefore === 'number') scores.push(evidence.ssimBefore);
  if (typeof evidence.ssim === 'number') scores.push(evidence.ssim);
  if (scores.length === 0) return true;
  const delta = Math.max(0, 1 - Math.max(...scores));
  return delta <= tolerance;
}

function regionMatchesDiff(rule: IgnoreRule, diff: PdfCompareDiff): boolean {
  if (
    rule.x1 == null ||
    rule.y1 == null ||
    rule.x2 == null ||
    rule.y2 == null
  ) {
    return false;
  }
  const tol = typeof rule.tolerance === 'number' ? rule.tolerance : 1;
  if (!visualWithinTolerance(diff, tol)) return false;

  const sides: Array<{ page: number | null; box: PdfBBoxPct | null }> = [
    { page: diff.oldPage, box: diff.oldBBox },
    { page: diff.newPage, box: diff.newBBox },
  ];
  for (const side of sides) {
    if (rule.page != null && rule.page > 0) {
      if (side.page == null || Number(side.page) !== Number(rule.page)) {
        continue;
      }
    }
    const unit = bboxPctToUnit(side.box);
    if (!unit) continue;
    const [bx1, by1, bx2, by2] = unit;
    const cx = (bx1 + bx2) / 2;
    const cy = (by1 + by2) / 2;
    const centerInside =
      rule.x1 <= cx && cx <= rule.x2 && rule.y1 <= cy && cy <= rule.y2;
    const ix1 = Math.max(rule.x1, bx1);
    const iy1 = Math.max(rule.y1, by1);
    const ix2 = Math.min(rule.x2, bx2);
    const iy2 = Math.min(rule.y2, by2);
    const interArea = Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
    const boxArea = Math.max((bx2 - bx1) * (by2 - by1), 1e-9);
    if (centerInside || interArea / boxArea >= 0.5) {
      return true;
    }
  }
  return false;
}

export type AnnotatedPdfCompareDiff = PdfCompareDiff & {
  exempted?: boolean;
  exemptRuleId?: string;
  exemptRuleName?: string;
  exemptReason?: string;
};

export function applyIgnoreRulesClient(
  rules: IgnoreRule[],
  ctx: RuleMatchContext,
  checks: ThreeWayFieldCheck[],
  engineDiffs: PdfCompareDiff[]
): {
  checks: ThreeWayFieldCheck[];
  engineDiffs: AnnotatedPdfCompareDiff[];
  exemptedCount: number;
} {
  const applicable = rules.filter((r) => r.enabled && templateMatches(r, ctx));
  let exemptedCount = 0;

  const nextChecks = checks.map((chk) => {
    if (NON_BLOCKING_STATUSES.has(chk.status)) {
      return chk;
    }
    const matched = applicable.find((r) => {
      if (r.ruleType === 'field') {
        return fieldMatchesText(r, [
          chk.fieldKey,
          chk.fieldLabel,
          chk.oldPdfValue,
          chk.newPdfValue,
        ]);
      }
      if (r.ruleType === 'region' && (chk.oldBBox || chk.newBBox)) {
        return regionMatchesDiff(r, {
          id: chk.id,
          diffType: 'business_content',
          risk: 'high',
          confidence: 1,
          needsReview: false,
          oldPage: chk.oldPage ?? chk.page,
          newPage: chk.newPage ?? chk.page,
          oldText: chk.oldPdfValue,
          newText: chk.newPdfValue,
          oldBBox: chk.oldBBox ?? null,
          newBBox: chk.newBBox ?? null,
          oldBBoxPdf: null,
          newBBoxPdf: null,
          method: 'check',
          evidence: {},
        });
      }
      return false;
    });
    if (!matched) return chk;
    exemptedCount += 1;
    return {
      ...chk,
      exempted: true,
      exemptRuleId: matched.id,
      exemptRuleName: matched.name,
      exemptReason: matched.reason || matched.name,
    };
  });

  const nextDiffs: AnnotatedPdfCompareDiff[] = engineDiffs.map((diff) => {
    const matched = applicable.find((r) => {
      if (r.ruleType === 'field') {
        const col =
          typeof diff.evidence?.column === 'string' ? diff.evidence.column : '';
        return fieldMatchesText(r, [
          diff.fieldKey ?? '',
          diff.fieldLabel ?? '',
          diff.oldText,
          diff.newText,
          col,
        ]);
      }
      if (r.ruleType === 'region') {
        return regionMatchesDiff(r, diff);
      }
      return false;
    });
    if (!matched) return diff;
    exemptedCount += 1;
    return {
      ...diff,
      exempted: true,
      exemptRuleId: matched.id,
      exemptRuleName: matched.name,
      exemptReason: matched.reason || matched.name,
    };
  });

  return { checks: nextChecks, engineDiffs: nextDiffs, exemptedCount };
}
