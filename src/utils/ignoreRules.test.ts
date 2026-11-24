import test from 'node:test';
import assert from 'node:assert/strict';
import { applyIgnoreRulesClient } from './ignoreRules.ts';
import { IgnoreRule, ThreeWayFieldCheck } from '../types/contract.ts';
import { PdfCompareDiff } from '../types/pdfCompare.ts';

const baseRule = (over: Partial<IgnoreRule>): IgnoreRule => ({
  id: 'IR-01',
  name: 'rule',
  ruleType: 'field',
  templatePrefix: '',
  fieldKey: '',
  page: null,
  x1: null,
  y1: null,
  x2: null,
  y2: null,
  tolerance: 1,
  enabled: true,
  reason: '合理变化',
  createdBy: 'tester',
  createdAt: null,
  updatedAt: null,
  ...over,
});

test('applyIgnoreRulesClient exempts matching templatePrefix field checks and region bbox', () => {
  const rules: IgnoreRule[] = [
    baseRule({
      id: 'IR-FLD',
      name: '打印时间忽略',
      ruleType: 'field',
      templatePrefix: '8600',
      fieldKey: 'PrintTime',
    }),
    baseRule({
      id: 'IR-REG',
      name: '签章区容差',
      ruleType: 'region',
      page: 2,
      x1: 0.5,
      y1: 0.7,
      x2: 0.9,
      y2: 0.95,
      tolerance: 0.15,
    }),
  ];

  const checks: ThreeWayFieldCheck[] = [
    {
      id: 'c1',
      fieldKey: 'PrintTime',
      fieldLabel: '打印时间',
      xmlXPath: '',
      xmlValue: '',
      oldPdfValue: '08:00',
      newPdfValue: '09:00',
      status: 'NEW_PLATFORM_ERR',
      severity: 'major',
      page: 1,
      note: 'diff',
    },
    {
      id: 'c2',
      fieldKey: 'Amnt',
      fieldLabel: '保险金额',
      xmlXPath: '',
      xmlValue: '',
      oldPdfValue: '100',
      newPdfValue: '200',
      status: 'NEW_PLATFORM_ERR',
      severity: 'blocker',
      page: 1,
      note: 'diff',
    },
  ];

  const engineDiffs: PdfCompareDiff[] = [
    {
      id: 'D1',
      diffType: 'graphic',
      risk: 'medium',
      confidence: 0.9,
      needsReview: true,
      oldPage: 2,
      newPage: 2,
      oldText: '',
      newText: '',
      oldBBox: { x: 60, y: 75, w: 15, h: 10 },
      newBBox: { x: 60, y: 75, w: 15, h: 10 },
      oldBBoxPdf: null,
      newBBoxPdf: null,
      method: 'visual',
      evidence: { ssimAfter: 0.92 },
    },
    {
      id: 'D2',
      diffType: 'graphic',
      risk: 'high',
      confidence: 0.9,
      needsReview: true,
      oldPage: 2,
      newPage: 2,
      oldText: '',
      newText: '',
      oldBBox: { x: 60, y: 75, w: 15, h: 10 },
      newBBox: { x: 60, y: 75, w: 15, h: 10 },
      oldBBoxPdf: null,
      newBBoxPdf: null,
      method: 'visual',
      evidence: { ssimAfter: 0.5 },
    },
  ];

  const matched = applyIgnoreRulesClient(
    rules,
    { policyNo: '8600999' },
    checks,
    engineDiffs
  );
  assert.equal(matched.exemptedCount, 2);
  assert.equal(matched.checks[0].exempted, true);
  assert.equal(matched.checks[1].exempted, undefined);
  assert.equal(matched.engineDiffs[0].exempted, true);
  assert.equal(matched.engineDiffs[1].exempted, undefined);

  // Prefix mismatch keeps PrintTime non-exempt
  const other = applyIgnoreRulesClient(
    rules,
    { policyNo: '9900111' },
    checks,
    []
  );
  assert.equal(other.checks[0].exempted, undefined);
});
