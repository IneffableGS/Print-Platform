import test from 'node:test';
import assert from 'node:assert/strict';
import { extractXmlTag, parseInsuranceXml, generateContractDiffs, calculateDiffStats, generateAuditReport } from './diffEngine';
import { SAMPLE_XML_RAW } from '../data/sampleXml';

test('extractXmlTag parses simple and nested tags cleanly', () => {
  const sample = '<LCCont><ContNo>2026155082668088</ContNo><AppntName>付付</AppntName></LCCont>';
  assert.equal(extractXmlTag(sample, 'ContNo'), '2026155082668088');
  assert.equal(extractXmlTag(sample, 'AppntName'), '付付');
  assert.equal(extractXmlTag(sample, 'NonExistent'), '');
});

test('parseInsuranceXml successfully parses user XML file dataset', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  assert.equal(parsed.control.template, 'SinglePersonMelon.vts');
  assert.equal(parsed.lcCont.contNo, '2026155082668088');
  assert.equal(parsed.lcCont.appntName, '付付');
  assert.equal(parsed.lcInsured.insuredIDNo, '150402195701160600');
  assert.equal(parsed.lcPol.riskName, '喜临门养老年金保险');
  assert.equal(parsed.cashValues.length >= 10, true);
  assert.equal(parsed.cashValues[0].cashValue, '74804.00');
});

test('generateContractDiffs detects critical discrepancies between old and new platforms', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  const diffs = generateContractDiffs(parsed);
  
  assert.equal(diffs.length >= 8, true);
  
  const policyNoDiff = diffs.find(d => d.fieldKey === 'ContNo');
  assert.ok(policyNoDiff);
  assert.equal(policyNoDiff.oldPlatformValue, '2026155082668088');
  assert.equal(policyNoDiff.newPlatformValue, '2026155082668000');
  assert.equal(policyNoDiff.severity, 'blocker');
  assert.equal(policyNoDiff.category, 'XPATH_MAPPING_ERROR');

  const stats = calculateDiffStats(diffs);
  assert.equal(stats.blocker >= 3, true);
  assert.equal(stats.passStatus, 'PROHIBITED_FROM_LAUNCH');
});

test('generateAuditReport outputs complete markdown report with all findings', () => {
  const parsed = parseInsuranceXml(SAMPLE_XML_RAW);
  const diffs = generateContractDiffs(parsed);
  const report = generateAuditReport(parsed, diffs);
  
  assert.match(report, /电子保单打印服务商与打印平台对比分析与排障定责报告/);
  assert.match(report, /SinglePersonMelon\.vts/);
  assert.match(report, /2026155082668088/);
  assert.match(report, /DIFF-001/);
});
