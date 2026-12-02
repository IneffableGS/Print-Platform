import test from 'node:test';
import assert from 'node:assert/strict';
import {
  decodeXmlBuffer,
  groupPdfItemsIntoLines,
  reconcileThreeWay,
  computePageLineDiffs,
} from './pdfReconciler';
import { parseInsuranceXml } from './diffEngine';
import { SAMPLE_XML_RAW } from '../data/sampleXml';
import { PdfPageData } from '../types/contract';

test('decodeXmlBuffer decodes UTF-8 XML cleanly', () => {
  const xml = '<?xml version="1.0" encoding="UTF-8"?><DATASET><ContNo>2026155082668088</ContNo></DATASET>';
  const buf = new TextEncoder().encode(xml).buffer;
  const decoded = decodeXmlBuffer(buf);
  assert.match(decoded, /2026155082668088/);
});

test('groupPdfItemsIntoLines reconstructs reading-order lines from coordinates', () => {
  const items = [
    { str: '2026155082668088', x: 300, y: 700, width: 80, height: 12 },
    { str: '保单合同号:', x: 220, y: 700, width: 60, height: 12 },
    { str: '投保人姓名: 付付', x: 100, y: 650, width: 90, height: 12 },
  ];
  const lines = groupPdfItemsIntoLines(items);
  assert.equal(lines.length, 2);
  assert.equal(lines[0], '保单合同号: 2026155082668088');
  assert.equal(lines[1], '投保人姓名: 付付');
});

test('reconcileThreeWay detects real mismatches across XML, Old PDF, and New PDF', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);

  const oldPages: PdfPageData[] = [
    {
      pageNumber: 1,
      lines: [
        '保单合同号: 2026155082668088',
        '投保单印刷号: 10058682568252',
        '生效日: 2026年09月18日零时',
      ],
      fullText: '保单合同号: 2026155082668088 投保单印刷号: 10058682568252 生效日: 2026年09月18日零时',
      items: [],
    },
    {
      pageNumber: 2,
      lines: [
        '投保人姓名: 付付 证件号码: 身份证 15000000001160665',
        '邮政编码: 024000',
        '被保险人姓名: 付付 被保险人证件: 150402195701160600',
        '证件有效期: 长期',
        '险种名称: 喜临门养老年金保险 基本保险金额: RMB2400.00 交费期间: 一次交清',
        '首期保险费合计: 壹拾万元整（100000.00）',
        '业务人员姓名及编码: 李晗 158010084',
      ],
      fullText:
        '投保人姓名: 付付 证件号码: 身份证 15000000001160665 邮政编码: 024000 被保险人姓名: 付付 被保险人证件: 150402195701160600 证件有效期: 长期 险种名称: 喜临门养老年金保险 基本保险金额: RMB2400.00 交费期间: 一次交清 首期保险费合计: 壹拾万元整（100000.00） 业务人员姓名及编码: 李晗 158010084',
      items: [],
    },
  ];

  const newPages: PdfPageData[] = [
    {
      pageNumber: 1,
      lines: [
        '保单合同号: 2026155082668000',
        '投保单印刷号: 10058682568200',
        '生效日: 2026年09月18日零时',
      ],
      fullText: '保单合同号: 2026155082668000 投保单印刷号: 10058682568200 生效日: 2026年09月18日零时',
      items: [],
    },
    {
      pageNumber: 2,
      lines: [
        '投保人姓名: 付付 证件号码: 身份证 15000000001160665',
        '邮政编码:',
        '被保险人姓名: 付付 被保险人证件: 150402195701160600',
        '证件有效期: 3000-01-01',
        '险种名称: 喜临门养老年金保险 基本保险金额: RMB2400.00 交费期间: —————————',
        '首期保险费合计: 100000.00',
        '业务人员姓名及编码: 李晗 158010',
      ],
      fullText:
        '投保人姓名: 付付 证件号码: 身份证 15000000001160665 邮政编码: 被保险人姓名: 付付 被保险人证件: 150402195701160600 证件有效期: 3000-01-01 险种名称: 喜临门养老年金保险 基本保险金额: RMB2400.00 交费期间: ————————— 首期保险费合计: 100000.00 业务人员姓名及编码: 李晗 158010',
      items: [],
    },
  ];

  const result = reconcileThreeWay(parsed, SAMPLE_XML_RAW, oldPages, newPages);

  const contNoCheck = result.checks.find((c) => c.fieldKey === 'ContNo');
  assert.ok(contNoCheck);
  assert.equal(contNoCheck.xmlValue, '2026155082668088');
  assert.equal(contNoCheck.oldPdfValue, '2026155082668088');
  assert.equal(contNoCheck.newPdfValue, '2026155082668000');
  assert.equal(contNoCheck.status, 'NEW_PLATFORM_ERR');

  const validDateCheck = result.checks.find((c) => c.fieldKey === 'InsuredIdTypeValidDate');
  assert.ok(validDateCheck);
  assert.equal(validDateCheck.oldPdfValue, '长期');
  assert.equal(validDateCheck.newPdfValue, '3000-01-01');
  assert.equal(validDateCheck.status, 'OLD_PLATFORM_DIFF');

  const agentCheck = result.checks.find((c) => c.fieldKey === 'AgentNameAndCode');
  assert.equal(agentCheck, undefined);

  assert.equal(result.diffs.length >= 5, true);
  assert.equal(result.lineDiffs.length >= 7, true);
});

test('reconcileThreeWay extracts tabular Amnt and skips blank ShiftPremAndPrem placeholder on earlier pages', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);

  const oldPages: PdfPageData[] = [
    {
      pageNumber: 6,
      lines: [
        '险种名称 基本保险金额/ 份数/ 档次 每期保险费 保险期间 交费年期 交费频率',
        '瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 RMB10000.00 终身 5年 年交',
        '首期保险费合计：（本栏以下空白）',
      ],
      fullText:
        '险种名称 基本保险金额/ 份数/ 档次 每期保险费 保险期间 交费年期 交费频率\n瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 RMB10000.00 终身 5年 年交\n首期保险费合计：（本栏以下空白）',
      items: [],
    },
    {
      pageNumber: 10,
      lines: [
        '主附险 代码 险种名称 基本保险金额（元）/份数 保障期间 每期保险费（元）',
        '311114 瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 终身 RMB10000.00 5年 年交',
        '首期保险费合计：（大写）壹万元整 （小写）¥10,000.00元',
      ],
      fullText:
        '主附险 代码 险种名称 基本保险金额（元）/份数 保障期间 每期保险费（元）\n311114 瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 终身 RMB10000.00 5年 年交\n首期保险费合计：（大写）壹万元整 （小写）¥10,000.00元',
      items: [],
    },
  ];

  const result = reconcileThreeWay(parsed, SAMPLE_XML_RAW, oldPages, []);
  const amntCheck = result.checks.find((c) => c.fieldKey === 'Amnt');
  assert.ok(amntCheck);
  assert.equal(amntCheck.oldPdfValue, 'RMB44950.00');

  const premCheck = result.checks.find((c) => c.fieldKey === 'ShiftPremAndPrem');
  assert.ok(premCheck);
  assert.equal(premCheck.oldPdfValue, '（大写）壹万元整 （小写）¥10,000.00元');
});

test('reconcileThreeWay never reports MATCH when only one PDF is uploaded or when both PDFs fail to extract', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);

  const singleMatchingPage: PdfPageData[] = [
    {
      pageNumber: 2,
      lines: [
        '交费期间: 一次交清',
        '险种名称: 喜临门养老年金保险',
      ],
      fullText: '交费期间: 一次交清\n险种名称: 喜临门养老年金保险',
      items: [],
    },
  ];

  // Only New PDF uploaded -> must be NEW_MATCH_XML_ONLY, NOT MATCH ("三方一致")
  const newOnly = reconcileThreeWay(parsed, SAMPLE_XML_RAW, [], singleMatchingPage);
  const payNewOnly = newOnly.checks.find((c) => c.fieldKey === 'PayYears');
  assert.equal(payNewOnly?.status, 'NEW_MATCH_XML_ONLY');

  // Only Old PDF uploaded -> must be OLD_MATCH_XML_ONLY, NOT MATCH
  const oldOnly = reconcileThreeWay(parsed, SAMPLE_XML_RAW, singleMatchingPage, []);
  const payOldOnly = oldOnly.checks.find((c) => c.fieldKey === 'PayYears');
  assert.equal(payOldOnly?.status, 'OLD_MATCH_XML_ONLY');

  // Both PDFs uploaded but neither contains BankAccNo -> must be BOTH_DIFF, NOT MATCH (both with XML and without XML)
  const emptyBoth = reconcileThreeWay(parsed, SAMPLE_XML_RAW, singleMatchingPage, singleMatchingPage);
  const bankBoth = emptyBoth.checks.find((c) => c.fieldKey === 'AppntBankAccNo');
  assert.equal(bankBoth?.status, 'BOTH_DIFF');

  const emptyBothNoXml = reconcileThreeWay(parsed, '', singleMatchingPage, singleMatchingPage);
  const bankBothNoXml = emptyBothNoXml.checks.find((c) => c.fieldKey === 'AppntBankAccNo');
  assert.equal(bankBothNoXml?.status, 'BOTH_DIFF');
});

test('reconcileThreeWay extracts 5年 PayYears, InsuredIDNo, and concrete ValidDate despite boilerplate terms', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  const realLikePages: PdfPageData[] = [
    {
      pageNumber: 5,
      lines: [
        '被保险人：内成亦性别：男证件类型：身份证证件号码：140101199010010493',
      ],
      fullText: '被保险人：内成亦性别：男证件类型：身份证证件号码：140101199010010493',
      items: [],
    },
    {
      pageNumber: 6,
      lines: [
        '基本保险金额/险种名称每期保险费保险期间交费年期交费频率份数/档次',
        '保险瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 RMB10000.00 终身 5年年交',
      ],
      fullText:
        '基本保险金额/险种名称每期保险费保险期间交费年期交费频率份数/档次\n保险瑞众聚宝盆（鑫瑞版）终身寿险 RMB44950.00 RMB10000.00 终身 5年年交',
      items: [],
    },
    {
      pageNumber: 9,
      lines: ['证件号码 140101199010010493 证件有效期限： 2044年10月21日长期'],
      fullText: '证件号码 140101199010010493 证件有效期限： 2044年10月21日长期',
      items: [],
    },
    {
      pageNumber: 20,
      lines: ['条款说明：客户可选择一次交清或分期交纳，提供长期保障。'],
      fullText: '条款说明：客户可选择一次交清或分期交纳，提供长期保障。',
      items: [],
    },
  ];

  const res = reconcileThreeWay(parsed, SAMPLE_XML_RAW, [], realLikePages);
  assert.equal(res.checks.find((c) => c.fieldKey === 'PayYears')?.newPdfValue, '5年');
  assert.equal(res.checks.find((c) => c.fieldKey === 'InsuredIDNo')?.newPdfValue, '140101199010010493');
  assert.equal(res.checks.find((c) => c.fieldKey === 'InsuredIdTypeValidDate')?.newPdfValue, '2044年10月21日');
});

test('computePageLineDiffs identifies exact differing lines across pages', () => {
  const oldP: PdfPageData[] = [
    { pageNumber: 1, lines: ['保单号: 111', '姓名: 张三'], fullText: '', items: [] },
  ];
  const newP: PdfPageData[] = [
    { pageNumber: 1, lines: ['保单号: 222', '姓名: 张三'], fullText: '', items: [] },
  ];
  const lineDiffs = computePageLineDiffs(oldP, newP, '<ContNo>111</ContNo>');
  assert.equal(lineDiffs.length, 1);
  assert.equal(lineDiffs[0].oldLine, '保单号: 111');
  assert.equal(lineDiffs[0].newLine, '保单号: 222');
});

test('reconcileThreeWay normalizes semantically identical PayIntv and Years and excludes removed fields', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  const oldP: PdfPageData[] = [
    {
      pageNumber: 6,
      lines: [
        '险种名称 基本保险金额 每期保险费 保险期间 交费年期 交费频率',
        '瑞众传家宝（恒盈版）终身寿险 RMB2746000.00 RMB100000.00 被保险人终身 一次交清 趸交',
      ],
      fullText:
        '险种名称 基本保险金额 每期保险费 保险期间 交费年期 交费频率\n瑞众传家宝（恒盈版）终身寿险 RMB2746000.00 RMB100000.00 被保险人终身 一次交清 趸交',
      items: [],
    },
  ];
  const newP: PdfPageData[] = [
    {
      pageNumber: 6,
      lines: [
        '险种名称 基本保险金额 每期保险费 保险期间 交费年期 交费频率',
        '瑞众传家宝（恒盈版）终身寿险 RMB2746000.00 RMB100000.00 终身 一次交清 一次交清',
      ],
      fullText:
        '险种名称 基本保险金额 每期保险费 保险期间 交费年期 交费频率\n瑞众传家宝（恒盈版）终身寿险 RMB2746000.00 RMB100000.00 终身 一次交清 一次交清',
      items: [],
    },
    {
      pageNumber: 19,
      lines: ['三、交费方式：一次交清、3 年交、5 年交、10 年交。'],
      fullText: '三、交费方式：一次交清、3 年交、5 年交、10 年交。',
      items: [],
    },
  ];

  const res = reconcileThreeWay(parsed, SAMPLE_XML_RAW, oldP, newP);
  const payIntv = res.checks.find((c) => c.fieldKey === 'PayIntv');
  const years = res.checks.find((c) => c.fieldKey === 'Years');
  assert.equal(payIntv?.status, 'MATCH');
  assert.equal(years?.status, 'MATCH');
  for (const removed of ['RelationToAppnt', 'RiskCode', 'GetYear', 'BankName', 'AppntZipCode']) {
    assert.equal(
      res.checks.some((c) => c.fieldKey === removed),
      false
    );
  }
});

test('reconcileThreeWay prefers plan-table PayIntv over product-guide option lists', () => {
  // Regression: 8808128326495588 — schedule says 年交, brochure lists 一次交清、3年交…
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  const pages: PdfPageData[] = [
    {
      pageNumber: 6,
      lines: [
        '险种名称 每期保险费 保险期间 交费年期 交费频率',
        '瑞众常青树（多倍6.0版）重大疾 RMB20000.00 RMB1879.20 终身 5年 年交',
      ],
      fullText:
        '险种名称 每期保险费 保险期间 交费年期 交费频率\n瑞众常青树（多倍6.0版）重大疾 RMB20000.00 RMB1879.20 终身 5年 年交',
      items: [],
    },
    {
      pageNumber: 10,
      lines: [
        '主附险代码 险种名称 基本保险金额（元）/份数 保障期间 每期保险费（元） 交费年期 交费频率',
        '111522 瑞众常青树（多倍6.0版）重大疾病保险 RMB20000.00 终身 RMB1879.20 5年 年交',
        '交费方式： 银行自动转账 柜面代收 其他 年金开始领取日： 被保险人年满22周岁后的首个保单周年日',
      ],
      fullText:
        '主附险代码 险种名称 基本保险金额（元）/份数 保障期间 每期保险费（元） 交费年期 交费频率\n111522 瑞众常青树（多倍6.0版）重大疾病保险 RMB20000.00 终身 RMB1879.20 5年 年交\n交费方式： 银行自动转账 柜面代收 其他 年金开始领取日： 被保险人年满22周岁后的首个保单周年日',
      items: [],
    },
    {
      pageNumber: 19,
      lines: [
        '投保范围：0周岁（须出生满28日）至60周岁。',
        '保险期间：终身。',
        ' 交费方式：一次交清、3年交、5年交、6年交、10年交、15年交、18年交、20年交、25年交、30年交。',
      ],
      fullText:
        '投保范围：0周岁（须出生满28日）至60周岁。\n保险期间：终身。\n 交费方式：一次交清、3年交、5年交、6年交、10年交、15年交、18年交、20年交、25年交、30年交。',
      items: [],
    },
  ];

  const res = reconcileThreeWay(parsed, SAMPLE_XML_RAW, pages, pages);
  const payIntv = res.checks.find((c) => c.fieldKey === 'PayIntv');
  assert.equal(payIntv?.oldPdfValue, '年交');
  assert.equal(payIntv?.newPdfValue, '年交');
  assert.equal(payIntv?.page, 6);
});

test('reconcileThreeWay PDF-PDF (no XML) treats format-equivalent values as MATCH but keeps real ContNo mismatches', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  const oldP: PdfPageData[] = [
    {
      pageNumber: 1,
      lines: [
        '保单合同号: 2026509234238988',
        '基本保险金额: RMB100000.00',
        '证件有效期限： 长期',
      ],
      fullText: '保单合同号: 2026509234238988 基本保险金额: RMB100000.00 证件有效期限： 长期',
      items: [],
    },
  ];
  const newP: PdfPageData[] = [
    {
      pageNumber: 1,
      lines: [
        '保单合同号: 8808128326495588',
        '基本保险金额: 100000.00',
        '证件有效期限： 3000-01-01',
      ],
      fullText: '保单合同号: 8808128326495588 基本保险金额: 100000.00 证件有效期限： 3000-01-01',
      items: [],
    },
  ];

  const res = reconcileThreeWay(parsed, '', oldP, newP);
  const contNo = res.checks.find((c) => c.fieldKey === 'ContNo');
  const amnt = res.checks.find((c) => c.fieldKey === 'Amnt');
  const validDate = res.checks.find((c) => c.fieldKey === 'InsuredIdTypeValidDate');
  assert.equal(contNo?.status, 'NEW_PLATFORM_ERR');
  assert.equal(amnt?.status, 'MATCH');
  assert.equal(validDate?.status, 'MATCH');
});
