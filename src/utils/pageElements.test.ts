import test from 'node:test';
import assert from 'node:assert/strict';
import {
  arrangeOcrReadingOrder,
  comparePageElements,
  extractPageElementsFromVector,
  isUnreliableVectorText,
  mergeVisionOcrIntoPageElements,
  pageHasReliableVectorText,
  sanitizePdfText,
} from './pageElements.ts';
import { contractRecognizer } from '../config/newContractRecognizer.ts';
import { PdfPageData } from '../types/contract.ts';

test('sanitizePdfText strips replacement chars and repairs grid-box digits and spaced CJK headings', () => {
  const dirty = '\ufffd\x00保 险 合 同 证件号码：1 4 0 1 0 1 1 9 9 0 1 0 0 1 0 4 9 3';
  const cleaned = sanitizePdfText(dirty);
  assert.ok(!cleaned.includes('\ufffd'));
  assert.ok(cleaned.includes('保险合同'));
  assert.ok(cleaned.includes('140101199010010493'));
});

test('broken print-engine encodings and watermark overlays are sent to OCR', () => {
  const garbled = `${'B^^^BĬîĊĊĊîĬ­ĢËĐË'.repeat(8)}\n保险合同编号`;
  assert.equal(isUnreliableVectorText(garbled), true);
  const page: PdfPageData = {
    pageNumber: 3,
    lines: garbled.split('\n'),
    fullText: garbled,
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 2,
  };
  const parsed = extractPageElementsFromVector(page);
  assert.equal(parsed.needsVisionOcr, true);
  assert.equal(parsed.recognitionMode, 'PENDING_OCR');

  const watermark = '17018342@hualife.cc、田玉莹、2026-11-11';
  const cover: PdfPageData = {
    pageNumber: 6,
    lines: [watermark, watermark, watermark, watermark],
    fullText: [watermark, watermark, watermark, watermark].join('\n'),
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 1,
  };
  assert.equal(extractPageElementsFromVector(cover).needsVisionOcr, true);
  assert.equal(isUnreliableVectorText('保险合同编号：8808126719615388\n投保人姓名：夏龙燕\n被保险人姓名：夏龙燕'), false);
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

test('extractPageElementsFromVector accurately classifies P03 SEAL_PAGE, P04/P44 VECTOR_TEXT, P08 cash value, P43 service guide', () => {
  // P03 扉页: >=60 chars + multiple embedded seal/QR images -> SEAL_PAGE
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
  assert.equal(p3El.recognitionMode, 'SEAL_PAGE');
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

test('cash value columns follow text coordinates instead of a concatenated line', () => {
  const page: PdfPageData = {
    pageNumber: 8,
    lines: ['现金价值表', '1 19 1921.00 42240.25'],
    fullText: '现金价值表\n1 19 1921.00 42240.25',
    items: [
      { str: '1', x: 40, y: 700, width: 8, height: 10 },
      { str: '1921.00', x: 90, y: 700, width: 40, height: 10 },
      { str: '19', x: 220, y: 700, width: 12, height: 10 },
      { str: '42240.25', x: 270, y: 700, width: 50, height: 10 },
    ],
  };
  const el = extractPageElementsFromVector(page);
  assert.deepEqual(el.tables[0]?.rows, [
    ['1', '1921.00'],
    ['19', '42240.25'],
  ]);
});

test('placed seals are kept once, and QR text comes from the decoder', () => {
  const page: PdfPageData = {
    pageNumber: 3,
    lines: [
      '个人保险合同',
      '保险合同编号：202611120000654091',
      '请使用微信扫一扫进行保单验真。欢迎您成为瑞众人寿的客户，本合同由保险单和条款组成。',
    ],
    fullText: '',
    items: [],
    hasEmbeddedImages: true,
    imageOpCount: 3,
    placedImages: [
      { x: 400, y: 80, w: 100, h: 100, kind: 'seal' },
      { x: 402, y: 81, w: 100, h: 100, kind: 'seal' },
      { x: 80, y: 500, w: 56, h: 56, kind: 'qr', text: 'https://example.test/policy' },
      { x: 200, y: 40, w: 140, h: 28, kind: 'signature' },
    ],
  };
  page.fullText = page.lines.join('\n');
  const el = extractPageElementsFromVector(page);
  const seals = el.visualElements.filter((item) => item.type === 'SEAL');
  const qr = el.visualElements.find((item) => item.type === 'QR_CODE');
  const signature = el.visualElements.find((item) => item.type === 'SIGNATURE');
  assert.equal(seals.length, 1);
  assert.match(seals[0].detail, /不把章面识别成汉字/);
  assert.equal(qr?.detail, '解码内容：https://example.test/policy');
  assert.equal(signature?.label, '手写签名');
  assert.equal(el.visualElements.some((item) => item.id.endsWith('-CAND')), false);
});

test('short OCR lines join by column and a vertical title stays intact', () => {
  const arranged = arrangeOcrReadingOrder([
    { text: '客', x0: 20, y0: 10, x1: 40, y1: 30 },
    { text: '户', x0: 22, y0: 34, x1: 42, y1: 54 },
    { text: '服', x0: 21, y0: 58, x1: 41, y1: 78 },
    { text: '务', x0: 20, y0: 82, x1: 40, y1: 102 },
    { text: '犹豫', x0: 120, y0: 10, x1: 180, y1: 30 },
    { text: '期', x0: 120, y0: 34, x1: 160, y1: 54 },
    { text: '15日', x0: 120, y0: 58, x1: 180, y1: 78 },
  ]);
  assert.ok(arranged.headings.includes('客户服务'));
  assert.equal(arranged.paragraphs.includes('犹豫期15日'), true);
  assert.equal(arranged.fullText.includes('客户服务'), true);
});

test('replacement glyphs are removed before a paragraph is kept', () => {
  assert.equal(sanitizePdfText('合同\uFFFD编号\uFFFC\uE000 8808'), '合同编号 8808');
});

test('a reliable text layer is not replaced by a later whole-page OCR transcript', () => {
  const base = extractPageElementsFromVector({
    pageNumber: 5,
    lines: [
      '保险单 01/02',
      '保险合同编号：2026509234063588',
      '投保人姓名：内成亦',
      '本合同自成立之日起生效，投保人、被保险人及相关权益以保险单和条款记载为准，请妥善保管。',
    ],
    fullText: '',
    items: [],
    hasEmbeddedImages: false,
    imageOpCount: 0,
  });
  const merged = mergeVisionOcrIntoPageElements(base, {
    pageNumber: 5,
    sectionName: '保险单明细',
    headings: ['整页底图误读'],
    keyValues: [],
    tables: [],
    visualElements: [],
    paragraphs: ['整页底图误读成另一段文字，不应覆盖文字层。'],
    fullText: '整页底图误读成另一段文字',
  });
  assert.match(merged.fullText, /2026509234063588/);
  assert.equal(merged.fullText.includes('整页底图误读'), false);
  assert.equal(pageHasReliableVectorText(base), true);
});

test('contractRecognizer defaults to auto so reliable vector pages skip remote VLM', () => {
  assert.equal(contractRecognizer('old'), 'auto');
  assert.equal(contractRecognizer('new'), 'auto');
});


