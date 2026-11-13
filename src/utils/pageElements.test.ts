import test from 'node:test';
import assert from 'node:assert/strict';
import {
  comparePageElements,
  extractPageElementsFromVector,
  mergeVisionOcrIntoPageElements,
  sanitizePdfText,
} from './pageElements.ts';
import { PdfPageData } from '../types/contract.ts';

test('sanitizePdfText strips replacement chars and repairs grid-box digits and spaced CJK headings', () => {
  const dirty = '\ufffd\x00保 险 合 同 证件号码：1 4 0 1 0 1 1 9 9 0 1 0 0 1 0 4 9 3';
  const cleaned = sanitizePdfText(dirty);
  assert.ok(!cleaned.includes('\ufffd'));
  assert.ok(cleaned.includes('保险合同'));
  assert.ok(cleaned.includes('140101199010010493'));
});

test('extractPageElementsFromVector flags image-only and hybrid image-body pages for Vision OCR', () => {
  const coverPage: PdfPageData = {
    pageNumber: 1,
    lines: [],
    fullText: '',
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 2,
  };
  const coverEl = extractPageElementsFromVector(coverPage);
  assert.equal(coverEl.needsVisionOcr, true);
  assert.equal(coverEl.recognitionMode, 'PENDING_OCR');
  assert.equal(coverEl.sectionName, '封面 / 风险提示');

  const serviceGuideHybrid: PdfPageData = {
    pageNumber: 35,
    lines: ['客户服务指南', '01/09'],
    fullText: '客户服务指南\n01/09',
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 3,
  };
  const guideEl = extractPageElementsFromVector(serviceGuideHybrid);
  assert.equal(guideEl.needsVisionOcr, true);
  assert.equal(guideEl.sectionName, '客户服务指南');
  assert.equal(guideEl.pageCode, '01/09');
});

test('extractPageElementsFromVector extracts cash value table, policy KV pairs, and checkboxes', () => {
  const policyPage: PdfPageData = {
    pageNumber: 5,
    lines: [
      '保 险 单 01/02',
      '保险合同编号：2026509234063588',
      '合同生效日：2026年11月13日零时 币值单位：人民币（元）',
      '投保人姓名：内成亦 | 性别：✓男 | 证件号码：140101199010010493',
      '首期保险费合计：',
      '311114 瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 RMB10000.00 终身 5年 年交',
    ],
    fullText: '',
    items: [],
    hasEmbeddedImages: false,
    imageOpCount: 0,
  };
  policyPage.fullText = policyPage.lines.join('\n');

  const el = extractPageElementsFromVector(policyPage);
  assert.equal(el.needsVisionOcr, false);
  assert.equal(el.recognitionMode, 'VECTOR_TEXT');
  assert.equal(el.sectionName, '保险单明细');
  assert.equal(el.pageCode, '01/02');
  assert.ok(el.keyValues.some((kv) => kv.label.includes('保险合同编号') && kv.value === '2026509234063588'));
  assert.ok(el.keyValues.some((kv) => kv.label.includes('首期保险费合计') && kv.value === '(空白)'));
  assert.ok(el.tables.some((t) => t.rows.length === 1));
  assert.ok(el.visualElements.some((v) => v.type === 'CHECKBOX' && v.checked === true));

  const cashPage: PdfPageData = {
    pageNumber: 7,
    lines: [
      '现金价值表 01/02',
      '1 1921.00 19 42240.25 37 78863.80 55 129377.70',
      '2 4280.00 20 44880.10 38 80956.00 56 132750.00',
    ],
    fullText: '',
    items: [],
  };
  cashPage.fullText = cashPage.lines.join('\n');
  const cashEl = extractPageElementsFromVector(cashPage);
  assert.equal(cashEl.sectionName, '现金价值表');
  assert.equal(cashEl.tables[0]?.rows.length, 8);
  assert.deepEqual(cashEl.tables[0]?.rows[0], ['1', '1921.00']);
});

test('mergeVisionOcrIntoPageElements & comparePageElements detect per-page field/table/visual diffs', () => {
  const base = extractPageElementsFromVector({
    pageNumber: 1,
    lines: [],
    fullText: '',
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 1,
  });

  const oldMerged = mergeVisionOcrIntoPageElements(base, {
    pageNumber: 1,
    sectionName: '封面 / 风险提示',
    headings: ['保险合同', '风险提示'],
    keyValues: [
      { label: '犹豫期天数', value: '15日', category: 'policy', importance: 'critical' },
    ],
    tables: [],
    visualElements: [
      { type: 'LOGO', label: '瑞众人寿LOGO', detail: '红色RUI标志完整', checked: true },
    ],
    paragraphs: ['自您签收本合同之日起，有15日的犹豫期。'],
    fullText: '保险合同 瑞众人寿 犹豫期15日',
  });

  const newMerged = mergeVisionOcrIntoPageElements(base, {
    pageNumber: 1,
    sectionName: '封面 / 风险提示',
    headings: ['保险合同', '风险提示'],
    keyValues: [
      { label: '犹豫期天数', value: '10日', category: 'policy', importance: 'critical' },
    ],
    tables: [],
    visualElements: [],
    paragraphs: ['自您签收本合同之日起，有10日的犹豫期。'],
    fullText: '保险合同 瑞众人寿 犹豫期10日',
  });

  assert.equal(oldMerged.needsVisionOcr, false);
  assert.equal(oldMerged.recognitionMode, 'VISION_OCR');

  const localMerged = mergeVisionOcrIntoPageElements(base, {
    pageNumber: 1,
    sectionName: '封面 / 风险提示',
    headings: ['保险合同'],
    keyValues: [],
    tables: [],
    visualElements: [],
    paragraphs: ['本合同包含电子保险单及投保提示书'],
    fullText: '保险合同 投保提示书',
    ocrEngineType: 'local-tesseract',
    providerUsed: '内置本地离线 OCR 引擎',
    modelUsed: 'Tesseract.js (chi_sim+eng)',
  });
  assert.equal(localMerged.needsVisionOcr, false);
  assert.equal(localMerged.recognitionMode, 'LOCAL_OCR');

  const cmp = comparePageElements(1, oldMerged, newMerged);
  assert.equal(cmp.diffCount, 2);
  assert.ok(cmp.diffs.some((d) => d.category === 'KEY_VALUE_DIFF' && d.elementLabel === '犹豫期天数'));
  assert.ok(cmp.diffs.some((d) => d.category === 'VISUAL_ELEMENT_DIFF'));
});

test('extractPageElementsFromVector accurately classifies P03 HYBRID_PENDING, P04/P44 VECTOR_TEXT, P08 cash value, P43 service guide', () => {
  // P03 扉页: >=60 chars + multiple embedded seal/QR images -> HYBRID_PENDING
  const coverTitlePage: PdfPageData = {
    pageNumber: 3,
    lines: [
      '个人保险合同',
      '保险合同编号：202611120000654091',
      '欢迎您成为瑞众人寿的客户，本合同由保险单、条款及投保单组成，请仔细阅读。',
    ],
    fullText:
      '个人保险合同\n保险合同编号：202611120000654091\n欢迎您成为瑞众人寿的客户，本合同由保险单、条款及投保单组成，请仔细阅读。',
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 6,
  };
  const p3El = extractPageElementsFromVector(coverTitlePage);
  assert.equal(p3El.sectionName, '个人保险合同扉页');
  assert.equal(p3El.recognitionMode, 'HYBRID_PENDING');
  assert.equal(p3El.needsVisionOcr, false);

  // P04 合同目录 & P44 批注栏: pure sparse vector text -> VECTOR_TEXT
  const tocPage: PdfPageData = {
    pageNumber: 4,
    lines: [
      '合同目录',
      '一、保险单（保单基本信息与保障计划）',
      '二、现金价值表（保单年度末现金价值全表）',
      '三、个人人身保险投保单与投保提示书',
      '四、产品条款、客户服务指南与批注栏',
    ],
    fullText:
      '合同目录\n一、保险单（保单基本信息与保障计划）\n二、现金价值表（保单年度末现金价值全表）\n三、个人人身保险投保单与投保提示书\n四、产品条款、客户服务指南与批注栏',
    items: [],
    hasEmbeddedImages: false,
    imageOpCount: 0,
  };
  const p4El = extractPageElementsFromVector(tocPage);
  assert.equal(p4El.sectionName, '合同目录');
  assert.equal(p4El.recognitionMode, 'VECTOR_TEXT');
  assert.equal(p4El.needsVisionOcr, false);

  const endorsementPage: PdfPageData = {
    pageNumber: 44,
    lines: [
      '批注栏',
      '本栏用于记载合同变更、减保、加保、效力恢复及受益人变更等重要批注事项。若本合同生效时未发生变更事项，本栏保留为空白批注区域供后续使用。',
    ],
    fullText:
      '批注栏\n本栏用于记载合同变更、减保、加保、效力恢复及受益人变更等重要批注事项。若本合同生效时未发生变更事项，本栏保留为空白批注区域供后续使用。',
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 1,
  };
  const p44El = extractPageElementsFromVector(endorsementPage);
  assert.equal(p44El.sectionName, '批注栏');
  assert.equal(p44El.recognitionMode, 'VECTOR_TEXT');

  // P08 fragmented cash value header
  const p8CashPage: PdfPageData = {
    pageNumber: 8,
    lines: [
      '保单年现金...度末价值',
      '19 42240.25 20 44880.10',
    ],
    fullText: '保单年现金...度末价值\n19 42240.25 20 44880.10',
    items: [],
  };
  const p8El = extractPageElementsFromVector(p8CashPage);
  assert.equal(p8El.sectionName, '现金价值表');

  // P43 交费服务指南 mentions 保险单 inside body text -> must match 客户服务指南 before 保险单明细
  const p43GuidePage: PdfPageData = {
    pageNumber: 43,
    lines: [
      '客户服务指南 09/09',
      '交费服务指南',
      '如需缴纳续期保费，请核对您的保险单号码并确保银行卡余额充足。',
    ],
    fullText:
      '客户服务指南 09/09\n交费服务指南\n如需缴纳续期保费，请核对您的保险单号码并确保银行卡余额充足。',
    items: [],
  };
  const p43El = extractPageElementsFromVector(p43GuidePage);
  assert.equal(p43El.sectionName, '客户服务指南');
});

