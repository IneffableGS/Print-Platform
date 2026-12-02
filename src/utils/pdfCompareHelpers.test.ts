import test from 'node:test';
import assert from 'node:assert/strict';
import {
  COVERAGE_STATUS_LABEL,
  DOCUMENT_TYPE_LABELS,
  formatDiffTypeLabel,
  hasReflowOrMultiPageMatches,
  isInformationalDiff,
  LLM_ASSIST_STATUS_LABEL,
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

test('V-10: resolveHeatmapPair returns null instead of falling back to visualPages[0]', () => {
  const visualPages = [
    { oldPage: 1, newPage: 1, heatmapAfter: '/h1.png' },
  ];
  assert.equal(resolveHeatmapPair(visualPages, 1, 1)?.heatmapAfter, '/h1.png');
  assert.equal(resolveHeatmapPair(visualPages, 3, 2), null);
  assert.equal(resolveHeatmapPair([], 1, 1), null);
});

test('V-13: shouldIncludeLocalComparisonDiffs is false when authoritative backend succeeded', () => {
  const task = makeMinimalTask();
  assert.equal(shouldIncludeLocalComparisonDiffs('succeeded', task), false);
  assert.equal(shouldIncludeLocalComparisonDiffs('running', null), true);
  assert.equal(shouldIncludeLocalComparisonDiffs('failed', null), true);
});

test('pdf_object label, informational pill, coverage & LLM status helpers', () => {
  assert.equal(formatDiffTypeLabel('pdf_object'), 'PDF 对象差异');
  assert.equal(DOCUMENT_TYPE_LABELS.product_manual, '产品说明书');
  assert.equal(COVERAGE_STATUS_LABEL.unverified, '未核验');
  assert.equal(LLM_ASSIST_STATUS_LABEL.degraded_unconfigured, '未配置大模型（已平滑降级）');
  assert.equal(isInformationalDiff({ risk: 'low', evidence: { informational: true } }), true);
  assert.equal(isInformationalDiff({ risk: 'high', evidence: { informational: true } }), false);
});

test('hasReflowOrMultiPageMatches detects reflow windows or non-1:1 matches', () => {
  assert.equal(hasReflowOrMultiPageMatches(makeMinimalTask()), false);
  const withReflow = makeMinimalTask({
    summary: {
      ...makeMinimalTask().summary,
      globalReflow: { windowCount: 1, crossPageParagraphs: 2, movedParagraphs: 0 },
    },
  });
  assert.equal(hasReflowOrMultiPageMatches(withReflow), true);
});

test('resolveArchiveIdentityPayload supports product manuals without policyNo', () => {
  const manualTask = makeMinimalTask({
    documentType: 'product_manual',
    documentIdentity: {
      documentType: 'product_manual',
      documentKey: 'RZ:111107:瑞众一号版',
      policyNo: null,
    },
  });
  assert.deepEqual(resolveArchiveIdentityPayload({ engineTask: manualTask }), {
    documentType: 'product_manual',
    documentKey: 'RZ:111107:瑞众一号版',
    policyNo: '',
  });
});
