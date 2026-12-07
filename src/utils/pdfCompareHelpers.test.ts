import test from 'node:test';
import assert from 'node:assert/strict';
import {
  COVERAGE_STATUS_LABEL,
  DOCUMENT_TYPE_LABELS,
  formatDiffTypeLabel,
  formatReadableDiffText,
  hasReflowOrMultiPageMatches,
  isInformationalDiff,
  isOversizedOrWholePageHighlight,
  LLM_ASSIST_STATUS_LABEL,
  mapEngineCoreChecksToThreeWay,
  recordGroupKey,
  resolveArchiveIdentityPayload,
  resolveHeatmapPair,
  shouldIncludeLocalComparisonDiffs,
} from './pdfCompareHelpers.ts';
import type { PdfCompareTask } from '../types/pdfCompare.ts';

function makeMinimalTask(overrides: Partial<PdfCompareTask> = {}): PdfCompareTask {
  return {
    id: 'PC-TEST-1',
    status: 'succeeded',
    verdict: '一致',
    statement: '一致',
    createdAt: '2026-12-03T00:00:00Z',
    finishedAt: '2026-12-03T00:00:01Z',
    oldFile: { name: 'old.pdf', size: 100, sha256: 'a', pageCount: 2, pdfVersion: '1.7' },
    newFile: { name: 'new.pdf', size: 100, sha256: 'b', pageCount: 2, pdfVersion: '1.7' },
    summary: {
      oldPageCount: 2,
      newPageCount: 2,
      matchedPages: 2,
      addedPages: 0,
      missingPages: 0,
      splitMergeCandidates: 0,
      diffCount: 0,
      highRiskCount: 0,
      reviewCount: 0,
      coverage: {
        text: 'verified',
        tables: 'verified',
        vectors: 'verified',
        images: 'verified',
        visual: 'verified',
        ocr: 'verified',
        qr: 'verified',
        objects: 'verified',
        notes: [],
      },
    },
    pageMatches: [
      {
        relation: 'one_to_one',
        oldPages: [1],
        newPages: [1],
        oldPage: 1,
        newPage: 1,
        score: 0.99,
        confident: true,
        needsReview: false,
        reason: 'exact',
      },
    ],
    diffs: [],
    limitations: [],
    error: '',
    reviews: {},
    ...overrides,
  };
}

test('V-10: resolveHeatmapPair strictly requires exact oldPage + shownRightPage match', () => {
  const visualPages = [
    { oldPage: 1, newPage: 1, heatmapAfter: '/h1.png' },
  ];
  assert.equal(resolveHeatmapPair(visualPages, 1, 1)?.heatmapAfter, '/h1.png');
  assert.equal(resolveHeatmapPair(visualPages, 1, 2), null);
  assert.equal(resolveHeatmapPair(visualPages, 3, 2), null);
  assert.equal(resolveHeatmapPair([], 1, 1), null);
});

test('V-13: shouldIncludeLocalComparisonDiffs is false when authoritative backend succeeded', () => {
  const task = makeMinimalTask();
  assert.equal(shouldIncludeLocalComparisonDiffs('succeeded', task), false);
  assert.equal(shouldIncludeLocalComparisonDiffs('running', null), true);
  assert.equal(shouldIncludeLocalComparisonDiffs('failed', null), true);
});

test('pdf_object label, informational pill, canonical coverage & LLM status helpers', () => {
  assert.equal(formatDiffTypeLabel('pdf_object'), 'PDF 对象差异');
  assert.equal(DOCUMENT_TYPE_LABELS.product_manual, '产品说明书');
  assert.equal(COVERAGE_STATUS_LABEL.partially_verified, '部分核验');
  assert.equal(COVERAGE_STATUS_LABEL.skipped_by_mode, '按模式跳过');
  assert.equal(COVERAGE_STATUS_LABEL.degraded, '已降级');
  assert.equal(LLM_ASSIST_STATUS_LABEL.degraded_unconfigured, '未配置大模型（已平滑降级）');
  assert.equal(LLM_ASSIST_STATUS_LABEL.skipped_no_complex_diffs, '无复杂差异已跳过');
  assert.equal(isInformationalDiff({ risk: 'low', evidence: { informational: true } }), true);
  assert.equal(isInformationalDiff({ risk: 'high', evidence: { informational: true } }), false);
});

test('hasReflowOrMultiPageMatches detects reflow windows or non-1:1 matches', () => {
  assert.equal(hasReflowOrMultiPageMatches(makeMinimalTask()), false);
  const withReflow = makeMinimalTask({
    summary: {
      ...makeMinimalTask().summary,
      globalReflow: { windowCount: 1, windows: [] },
    },
  });
  assert.equal(hasReflowOrMultiPageMatches(withReflow), true);
});

test('resolveArchiveIdentityPayload supports product manuals without leaking fallbackPolicyNo', () => {
  const manualTask = makeMinimalTask({
    documentType: 'product_manual',
    documentIdentity: {
      documentType: 'product_manual',
      documentKey: 'RZ:111107:瑞众一号版',
      policyNo: null,
    },
  });
  assert.deepEqual(
    resolveArchiveIdentityPayload({
      engineTask: manualTask,
      fallbackPolicyNo: '9999111122223333',
    }),
    {
      documentType: 'product_manual',
      documentKey: 'RZ:111107:瑞众一号版',
      policyNo: '',
    },
  );
});

test('mapEngineCoreChecksToThreeWay & recordGroupKey map non-policy checks and ledger keys cleanly', () => {
  const manualTask = makeMinimalTask({
    documentType: 'product_manual',
    coreChecks: [
      {
        fieldKey: 'InsurerName',
        fieldLabel: '公司主体名称',
        oldPdfValue: '华夏人寿保险股份有限公司',
        newPdfValue: '瑞众人寿保险有限责任公司',
        oldPage: 1,
        newPage: 1,
        status: 'NEW_PLATFORM_ERR',
        note: '不一致',
      },
    ],
  });
  const mapped = mapEngineCoreChecksToThreeWay(manualTask);
  assert.equal(mapped.length, 1);
  assert.equal(mapped[0].id, 'engine-check:InsurerName');
  assert.equal(mapped[0].status, 'NEW_PLATFORM_ERR');
  assert.equal(
    recordGroupKey({
      id: 'VR-1',
      documentType: 'product_manual',
      documentKey: 'RZ:111107:瑞众一号版',
      policyNo: '',
    }),
    'product_manual::RZ:111107:瑞众一号版',
  );
});

test('isOversizedOrWholePageHighlight protects >50% boxes and whole-page technical diffs while keeping localized highlights', () => {
  assert.equal(isOversizedOrWholePageHighlight({ w: 98, h: 98 }), true);
  assert.equal(isOversizedOrWholePageHighlight({ w: 72, h: 72 }), true);
  assert.equal(isOversizedOrWholePageHighlight({ w: 12, h: 4 }), false);
  assert.equal(
    isOversizedOrWholePageHighlight({ w: 10, h: 5 }, { diffType: 'layout', evidence: { kind: 'global_margin_shift' } }),
    true,
  );
  assert.equal(
    isOversizedOrWholePageHighlight({ w: 10, h: 5 }, { diffType: 'technical', evidence: { kind: 'font' } }),
    true,
  );
  assert.equal(
    isOversizedOrWholePageHighlight({ w: 15, h: 8 }, { diffType: 'graphic', evidence: { kind: 'visual_content' } }),
    false,
  );
});

test('formatReadableDiffText replaces raw SHA256 hex prefixes with readable Chinese descriptions', () => {
  const imgDiff = {
    diffType: 'graphic' as const,
    oldText: '1e617c9eae29',
    newText: '6b696b677b57',
    oldBBox: { x: 10, y: 12, w: 18, h: 10 },
    newBBox: { x: 10, y: 12, w: 18, h: 10 },
    evidence: { kind: 'image_content' },
  };
  const oldLabel = formatReadableDiffText(imgDiff, 'old');
  const newLabel = formatReadableDiffText(imgDiff, 'new');
  assert.ok(!oldLabel.includes('1e617c9eae29'));
  assert.ok(!newLabel.includes('6b696b677b57'));
  assert.ok(oldLabel.includes('局部图像内容存在差异'));
  assert.ok(newLabel.includes('候选版'));

  const textDiff = {
    diffType: 'numeric' as const,
    oldText: '保额 10000 元',
    newText: '保额 10001 元',
    oldBBox: { x: 20, y: 40, w: 20, h: 4 },
    newBBox: { x: 20, y: 40, w: 20, h: 4 },
    evidence: { kind: 'replace' },
  };
  assert.equal(formatReadableDiffText(textDiff, 'old'), '保额 10000 元');
  assert.equal(formatReadableDiffText(textDiff, 'new'), '保额 10001 元');
});
