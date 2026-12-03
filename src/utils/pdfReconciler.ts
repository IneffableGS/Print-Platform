import {
  ContractFieldDiff,
  DiffCategory,
  DiffSeverity,
  PageLineDiff,
  ParsedXmlDataset,
  PdfPageData,
  PdfTextItem,
  ThreeWayFieldCheck,
  ThreeWayStatus,
} from '../types/contract';
import { extractXmlTag } from './diffEngine';
import { sanitizePdfText } from './pageElements';

/**
 * Decodes an XML ArrayBuffer respecting encoding="GB2312" / "GBK" / "UTF-8"
 */
export function decodeXmlBuffer(buffer: ArrayBuffer): string {
  const utf8Head = new TextDecoder('utf-8', { fatal: false }).decode(
    buffer.slice(0, 256)
  );
  const encMatch = utf8Head.match(/encoding=["']([^"']+)["']/i);
  const declared = encMatch ? encMatch[1].toLowerCase() : 'utf-8';

  if (
    declared.includes('gb2312') ||
    declared.includes('gbk') ||
    declared.includes('gb18030')
  ) {
    try {
      return new TextDecoder('gb18030').decode(buffer);
    } catch {
      // fallback to utf-8
    }
  }
  return new TextDecoder('utf-8').decode(buffer);
}

/**
 * Groups raw PDF.js text items into reading-order lines based on Y coordinates,
 * deduplicating overlapping multi-stroke items rendered by PDF print engines.
 */
export function groupPdfItemsIntoLines(items: PdfTextItem[]): string[] {
  if (!items || items.length === 0) return [];

  const filtered = items.filter((it) => sanitizePdfText(it.str).length > 0);
  // Sort by Y descending (PDF coordinates start at bottom-left), then X ascending
  const sorted = [...filtered].sort((a, b) => {
    if (Math.abs(a.y - b.y) > 4) {
      return b.y - a.y;
    }
    return a.x - b.x;
  });

  const rows: PdfTextItem[][] = [];
  for (const item of sorted) {
    const lastRow = rows[rows.length - 1];
    if (lastRow && Math.abs(lastRow[0].y - item.y) <= 4.5) {
      lastRow.push(item);
    } else {
      rows.push([item]);
    }
  }

  return rows
    .map((row) => {
      row.sort((a, b) => a.x - b.x);
      let line = '';
      let prevEnd = -1;
      let prevX = -9999;
      let prevNormStr = '';
      for (const item of row) {
        const cleanStr = sanitizePdfText(item.str);
        if (!cleanStr) continue;
        // Skip duplicate multi-stroke text drawn at the same or overlapping X position
        if (
          cleanStr === prevNormStr &&
          (Math.abs(item.x - prevX) <= 18 || item.x < prevEnd + 2)
        ) {
          continue;
        }
        if (prevEnd >= 0 && item.x - prevEnd > 4) {
          line += ' ';
        }
        line += item.str;
        prevX = item.x;
        prevNormStr = cleanStr;
        prevEnd = Math.max(prevEnd, item.x + (item.width || cleanStr.length * 8));
      }
      return sanitizePdfText(line);
    })
    .filter((l) => l.length > 0);
}

function normalizeForMatch(val: string): string {
  return val.replace(/[\s\u00A0]+/g, '').trim();
}

interface FieldSpec {
  fieldKey: string;
  fieldLabel: string;
  xmlXPath: string;
  getXmlValue: (xml: ParsedXmlDataset, rawXml: string) => string;
  labelPatterns: RegExp[];
  valuePattern?: RegExp;
  fuzzyPrefixLen?: number;
  severity: DiffSeverity;
  category: DiffCategory;
  oldExpectedAlias?: (xmlVal: string) => string[];
}

const CORE_FIELD_SPECS: FieldSpec[] = [
  {
    fieldKey: 'ContNo',
    fieldLabel: '保单合同号',
    xmlXPath: '/DATASET/LCCont/ContNo',
    getXmlValue: (d) => d.lcCont.contNo,
    labelPatterns: [
      /保险合同编号[：:\s]*([A-Za-z0-9]{8,25})/,
      /保单合同[号编码]*[：:\s]*([A-Za-z0-9]{8,25})/,
      /合同编码[：:\s]*([A-Za-z0-9]{8,25})/,
      /(?<!投)保单号[：:\s]*([A-Za-z0-9]{8,25})/,
    ],
    fuzzyPrefixLen: 8,
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'PrtNo',
    fieldLabel: '投保单印刷号',
    xmlXPath: '/DATASET/LCCont/PrtNo',
    getXmlValue: (d) => d.lcCont.prtNo,
    labelPatterns: [
      /投保单印刷号[为：:\s]*([A-Za-z0-9]{8,25})/,
      /投保单号[：:\s]*([A-Za-z0-9]{8,25})/,
      /印刷[单]*号[：:\s]*([A-Za-z0-9]{8,25})/,
    ],
    fuzzyPrefixLen: 8,
    severity: 'major',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'AppntName',
    fieldLabel: '投保人姓名',
    xmlXPath: '/DATASET/LCCont/AppntName',
    getXmlValue: (d) => d.lcCont.appntName,
    labelPatterns: [
      /投保人姓名[：:\s]*([^\s（(]+?)(?=性别|证件|$)/,
      /投保人[：:\s]+([^\s（(]+?)(?=性别|证件|$)/,
    ],
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'AppntIDNo',
    fieldLabel: '投保人证件号码',
    xmlXPath: '/DATASET/LCCont/AppntIDNo',
    getXmlValue: (d) => d.lcCont.appntIDNo,
    labelPatterns: [
      /投保人[^\n]{0,45}证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?\s*([0-9Xx*]{8,22})/,
      /证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?\s*([0-9Xx*]{8,22})/,
      /证件号码\s+([0-9Xx*]{8,22})/,
    ],
    fuzzyPrefixLen: 6,
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'InsuredName',
    fieldLabel: '被保险人姓名',
    xmlXPath: '/DATASET/LCInsured/ROW/InsuredName',
    getXmlValue: (d) => d.lcInsured.insuredName,
    labelPatterns: [
      /被保险人姓名[：:\s]*([^\s(（]+?)(?=性别|证件|与投保人|$)/,
      /被保险人[：:\s]+([^\s(（]+?)(?=性别|证件|与投保人|$)/,
      /被保人[：:\s]+([^\s(（]+?)(?=性别|证件|与投保人|$)/,
    ],
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'InsuredIDNo',
    fieldLabel: '被保险人证件号码',
    xmlXPath: '/DATASET/LCInsured/ROW/InsuredIDNo',
    getXmlValue: (d) => d.lcInsured.insuredIDNo,
    labelPatterns: [
      /被保险人[^\n]{0,45}证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?\s*([0-9Xx*]{8,22})/,
      /被保险人证件[：:\s]*(?:身份证|护照)?\s*([0-9Xx*]{8,22})/,
    ],
    fuzzyPrefixLen: 6,
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'InsuredIdTypeValidDate',
    fieldLabel: '被保险人证件有效期',
    xmlXPath: '/DATASET/LCInsured/ROW/InsuredIdTypeValidDate',
    getXmlValue: (_d, rawXml) =>
      extractXmlTag(extractXmlTag(rawXml, 'LCInsured'), 'InsuredIdTypeValidDate') ||
      '3000-01-01',
    labelPatterns: [
      /证件有效期限?[：:\s]*([0-9]{4}[-年/.][0-9]{1,2}[-月/.][0-9]{1,2}日?)/,
      /证件有效期限?[：:\s]*(长期)(?=\s|$)/,
    ],
    severity: 'minor',
    category: 'ENUM_CONVERSION_ERROR',
    oldExpectedAlias: (v) => {
      const n = normalizeForMatch(v);
      if (n === '长期' || n.startsWith('3000') || n.startsWith('9999')) {
        return ['长期', '3000-01-01', '9999-12-31', '9999-01-01'];
      }
      return [];
    },
  },
  {
    fieldKey: 'RiskName',
    fieldLabel: '主险产品名称',
    xmlXPath: '/DATASET/LCPol/ROW/RiskName',
    getXmlValue: (d) => d.lcPol.riskName,
    labelPatterns: [
      /投保险种[：:\s]+([^\s(（\d][^\s]{2,25})/,
      /主险产品[：:\s]+([^\s(（\d][^\s]{2,25})/,
      /险种名称[：:\s]+(?!基本|每期|保险期间)([^\s(（\d][^\s]{2,25})/,
    ],
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'Amnt',
    fieldLabel: '基本保险金额',
    xmlXPath: '/DATASET/LCPol/ROW/Amnt',
    getXmlValue: (d) => d.lcPol.amnt,
    labelPatterns: [
      /基本保险金额(?:[（(][^）)]*[）)])?[：:]\s*([A-Za-z¥￥]*[0-9,]+\.[0-9]{2}|[A-Za-z¥￥0-9,.]+)/,
    ],
    severity: 'blocker',
    category: 'FORMAT_TRUNCATION',
    oldExpectedAlias: (v) => {
      const m = v.match(/([0-9,]+\.\d{2})/);
      if (!m) return [];
      const rawNum = m[1].replace(/,/g, '');
      return [`RMB${rawNum}`, rawNum, `¥${rawNum}`, `￥${rawNum}`];
    },
  },
  {
    fieldKey: 'PayYears',
    fieldLabel: '交费期间',
    xmlXPath: '/DATASET/LCPol/ROW/PayYears',
    getXmlValue: (d) => d.lcPol.payYears,
    labelPatterns: [
      /交费(?:期间|年期)[：:]\s*([^\s(（]+)/,
      /交费(?:期间|年期)\s+(一次交清|趸交|[0-9]{1,2}年|至[0-9]{1,3}周?岁|—————————)/,
    ],
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'ShiftPremAndPrem',
    fieldLabel: '首期保险费合计 (含大写)',
    xmlXPath: '/DATASET/LCCont/ShiftPremAndPrem',
    getXmlValue: (d) => d.lcCont.shiftPremAndPrem,
    labelPatterns: [
      /首期保险费合计(?:[（(][^）)]*[）)])?[：:]\s*(.+?)(?=\s{2,}|红利领取|满期保险金|特别约定|银行代理|★|\n|$)/,
      /首期总保费[：:]\s*([¥￥0-9,.]+(?:\s*元)?)/,
    ],
    severity: 'major',
    category: 'FORMAT_TRUNCATION',
    oldExpectedAlias: (v) => [v.replace(/[（）()]/g, '')],
  },
  {
    fieldKey: 'CValiDate',
    fieldLabel: '合同生效日期',
    xmlXPath: '/DATASET/LCCont/CValiDate',
    getXmlValue: (d) => d.lcCont.cValiDate,
    labelPatterns: [
      /合同生效日[期]?[：:\s]*([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日[零时]*)/,
      /生效日[期]?[：:\s]*([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日[零时]*)/,
    ],
    severity: 'major',
    category: 'FORMAT_TRUNCATION',
  },
  {
    fieldKey: 'PayIntv',
    fieldLabel: '交费方式',
    xmlXPath: '/DATASET/LCCont/PayIntv',
    getXmlValue: (d) => d.lcCont.payIntv,
    labelPatterns: [
      /交费(?:频率|方式)[：:\s]*(?:□[\u4e00-\u9fa5]+\s*)*(?:[✓✔☑√R]\s*)?(一次交清|趸交|年交|半年交|季交|月交|不定期交)(?=[\s□。，、；]|$)/,
    ],
    severity: 'blocker',
    category: 'ENUM_CONVERSION_ERROR',
    oldExpectedAlias: (v) => {
      const n = normalizeForMatch(v);
      if (['一次交清', '趸交', '一次缴清', '一次性交清', '0'].includes(n)) {
        return ['一次交清', '趸交', '一次缴清', '一次性交清'];
      }
      if (['年交', '年缴', '按年交纳', '12'].includes(n)) {
        return ['年交', '年缴', '按年交纳'];
      }
      return [];
    },
  },
  {
    fieldKey: 'Years',
    fieldLabel: '保险期间',
    xmlXPath: '/DATASET/LCPol/ROW/Years',
    getXmlValue: (d) => d.lcPol.years,
    labelPatterns: [
      /(?:保险期间|保障期间)[：:\s]*(被保险人终身|保至终身|终身|[0-9]{1,3}\s*年|至被保险人年满\s*[0-9]{1,3}\s*周?岁[^\s。，；]*|至\s*[0-9]{1,3}\s*周?岁[^\s。，；]*)(?=[\s。，、；]|$)/,
    ],
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
    oldExpectedAlias: (v) => {
      const n = normalizeForMatch(v).replace(/[。，、；.,;]+$/, '');
      if (['终身', '被保险人终身', '保至终身', '至终身'].includes(n)) {
        return ['终身', '被保险人终身', '保至终身', '至终身'];
      }
      const ageM = n.match(/^(?:保?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁(?:后的首个保单周年日(?:零时)?)?$/);
      if (ageM) {
        const age = ageM[1];
        return [`至${age}周岁`, `至${age}岁`, `保至${age}周岁`, `至被保险人年满${age}周岁`];
      }
      return [];
    },
  },
  {
    fieldKey: 'AppntBankAccNo',
    fieldLabel: '银行账号',
    xmlXPath: '/DATASET/LCCont/AppntBankAccNo',
    getXmlValue: (d) => d.lcCont.appntBankAccNo,
    labelPatterns: [/银行账号[：:\s]*([0-9*]{8,30})/, /账号[：:\s]*([0-9*]{8,30})/],
    fuzzyPrefixLen: 6,
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
  {
    fieldKey: 'BnfNames',
    fieldLabel: '身故受益人',
    xmlXPath: '/DATASET/LCBnf/ROW/BnfName',
    getXmlValue: (_d, rawXml) => {
      const names: string[] = [];
      const re = /<BnfName>([\s\S]*?)<\/BnfName>/gi;
      let match: RegExpExecArray | null;
      while ((match = re.exec(rawXml)) !== null) {
        const name = match[1].trim();
        if (name && !names.includes(name)) names.push(name);
      }
      return names.join('、');
    },
    labelPatterns: [/身故受益人[：:\s]*([^\n]{2,40})/, /受益人[：:\s]*([^\n]{2,40})/],
    severity: 'blocker',
    category: 'XPATH_MAPPING_ERROR',
  },
];

function isPlaceholderExtractedValue(val: string): boolean {
  const compact = val.replace(/\s+/g, '');
  if (!compact) return true;
  if (/本栏以下空白|以下空白|^[(（]?空白[)）]?$/.test(compact)) return true;
  return false;
}

function isHighEntropyToken(val: string): boolean {
  if (!val) return false;
  // Numbers/dates/IDs with >=3 digits or long strings >= 8 chars (avoids false positives on generic words like "一次交清" or "长期")
  return /\d{3,}/.test(val) || val.length >= 8;
}

function canonicalizeFieldValue(fieldKey: string, val: string): string {
  const norm = normalizeForMatch(val).replace(/[。，、；.,;]+$/, '');
  if (!norm) return '';
  if (fieldKey === 'Amnt') {
    const m = norm.match(/([0-9,]+\.\d{2})/);
    if (m) return m[1].replace(/,/g, '');
  }
  if (fieldKey === 'ShiftPremAndPrem') {
    const m = norm.match(/([0-9,]+\.\d{2})/);
    if (m) return m[1].replace(/,/g, '');
  }
  if (fieldKey === 'PayIntv') {
    if (['一次交清', '趸交', '一次缴清', '一次性交清', '0'].includes(norm)) {
      return '一次交清';
    }
    if (['年交', '年缴', '按年交纳', '12'].includes(norm)) {
      return '年交';
    }
    if (['半年交', '半年缴', '6'].includes(norm)) {
      return '半年交';
    }
    if (['季交', '季缴', '3'].includes(norm)) {
      return '季交';
    }
    if (['月交', '月缴', '1'].includes(norm)) {
      return '月交';
    }
  }
  if (fieldKey === 'Years') {
    if (['终身', '被保险人终身', '保至终身', '至终身'].includes(norm)) {
      return '终身';
    }
    const ageM = norm.match(
      /^(?:保?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁(?:后的首个(?:保单|保险)周年日(?:零时)?)?$/
    );
    if (ageM) {
      return `至${ageM[1]}周岁`;
    }
    const yrM = norm.match(/^(\d{1,3})年(?:期)?$/);
    if (yrM) {
      return `${yrM[1]}年`;
    }
  }
  if (fieldKey === 'PayYears') {
    if (['一次交清', '趸交', '一次缴清', '一次性交清'].includes(norm)) {
      return '一次交清';
    }
    const yrM = norm.match(/^(\d{1,2})年(?:交|期)?$/);
    if (yrM) {
      return `${yrM[1]}年`;
    }
    const ageM = norm.match(/^(?:交?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁$/);
    if (ageM) {
      return `至${ageM[1]}周岁`;
    }
  }
  return norm;
}

/** PDF↔PDF（无 XML）时，判断两侧抽取值是否仅为字典/格式差异 */
function areSemanticallyEquivalent(
  fieldKey: string,
  leftRaw: string,
  rightRaw: string,
  aliasOf: (seed: string) => string[]
): boolean {
  const left = canonicalizeFieldValue(fieldKey, leftRaw);
  const right = canonicalizeFieldValue(fieldKey, rightRaw);
  if (!left || !right) return false;
  if (left === right) return true;
  const leftAliases = aliasOf(leftRaw).map((a) => canonicalizeFieldValue(fieldKey, a));
  const rightAliases = aliasOf(rightRaw).map((a) => canonicalizeFieldValue(fieldKey, a));
  return (
    leftAliases.includes(right) ||
    rightAliases.includes(left) ||
    leftAliases.some((a) => a && rightAliases.includes(a))
  );
}

/** Product guides enumerate options like "交费方式：一次交清、3年交、5年交…" — not the selected value. */
function isProductGuideOptionListText(text: string): boolean {
  const compact = text.replace(/\s+/g, '');
  return (
    /^[一二三四五六七八九十]+、/.test(compact) ||
    (/[、，]/.test(compact) && /年交|一次交清/.test(compact))
  );
}

function lineContainingMatch(fullText: string, matchIndex: number): string {
  const lineStart = fullText.lastIndexOf('\n', Math.max(0, matchIndex - 1)) + 1;
  const lineEnd = fullText.indexOf('\n', matchIndex);
  return fullText.slice(lineStart, lineEnd === -1 ? undefined : lineEnd);
}

/** Prefer insurance-plan tables (交费频率) over brochure "交费方式：" option lists. */
function extractPayIntvFromPlanTable(pages: PdfPageData[]): { value: string; page: number } | null {
  for (const p of pages) {
    for (let i = 0; i < p.lines.length; i++) {
      if (/交费(?:频率|方式)/.test(p.lines[i]) && !/[。；]/.test(p.lines[i])) {
        if (isProductGuideOptionListText(p.lines[i])) continue;
        for (let j = i; j <= Math.min(i + 5, p.lines.length - 1); j++) {
          const candidateLine = p.lines[j];
          if (isProductGuideOptionListText(candidateLine)) continue;
          if (j === i && !/一次交清|趸交|年交|半年交|季交|月交/.test(candidateLine)) continue;
          // Ignore unchecked checkbox options like "□一次交清"
          const cleanedLine = candidateLine.replace(
            /□\s*(?:一次交清|趸交|年交|半年交|季交|月交|其他[_—\s]*)/g,
            ' '
          );
          const piMatch = cleanedLine.match(
            /(?:^|\s|[✓✔☑√R]|年)(一次交清|趸交|年交|半年交|季交|月交)(?=\s|$)/
          );
          if (piMatch) {
            return { value: piMatch[1].trim(), page: p.pageNumber };
          }
        }
      }
    }
  }
  // Fallback: infer from tabular PayYears if PayYears is "一次交清"/"趸交" or "N年" in plan table
  for (const p of pages) {
    for (let i = 0; i < p.lines.length; i++) {
      if (
        /交费(?:期间|年期)/.test(p.lines[i]) &&
        /险种名称|基本保险金额|每期保险费/.test(
          p.lines.slice(Math.max(0, i - 2), i + 2).join(' ')
        )
      ) {
        for (let j = i + 1; j <= Math.min(i + 5, p.lines.length - 1); j++) {
          const candidateLine = p.lines[j];
          if (/一次交清|趸交/.test(candidateLine)) {
            return { value: '一次交清', page: p.pageNumber };
          }
          if (/(?:^|\s)(?:[0-9]{1,2}\s*年)\s*(年交|半年交|季交|月交)?/.test(candidateLine)) {
            const m = candidateLine.match(/(?:^|\s)[0-9]{1,2}\s*年\s*(年交|半年交|季交|月交)?/);
            return { value: m && m[1] ? m[1] : '年交', page: p.pageNumber };
          }
        }
      }
    }
  }
  return null;
}

function extractValueFromPdfPages(
  pages: PdfPageData[],
  xmlVal: string,
  spec: FieldSpec
): { value: string; page: number } {
  const normXml = normalizeForMatch(xmlVal);
  const aliases = spec.oldExpectedAlias ? spec.oldExpectedAlias(xmlVal) : [];

  // PayIntv: plan-table 交费频率 before free-form "交费方式：" labels (avoids product-guide enums)
  if (spec.fieldKey === 'PayIntv') {
    const fromTable = extractPayIntvFromPlanTable(pages);
    if (fromTable) return fromTable;
  }

  // 1. Anchored regex label pattern search across reconstructed lines (skip placeholder blanks & empty beneficiary template rows)
  let placeholderMatch: { value: string; page: number } | null = null;
  for (const p of pages) {
    for (const line of p.lines) {
      if (
        spec.fieldKey === 'InsuredIdTypeValidDate' &&
        (/受益顺序|法定继承人|男女出生日期/.test(line) || /姓名[：:]\s*国籍/.test(line))
      ) {
        continue;
      }
      if (
        (spec.fieldKey === 'PayIntv' || spec.fieldKey === 'Years' || spec.fieldKey === 'PayYears') &&
        isProductGuideOptionListText(line)
      ) {
        continue;
      }
      for (const rx of spec.labelPatterns) {
        const m = line.match(rx);
        if (m && m[1]) {
          const val = m[1].trim().replace(/[。，、；.,;]+$/, '');
          if (isPlaceholderExtractedValue(val)) {
            if (!placeholderMatch) placeholderMatch = { value: val, page: p.pageNumber };
            continue;
          }
          return { value: val, page: p.pageNumber };
        }
      }
    }
    // Also check fullText for multi-token label matches (same option-list skip as lines)
    for (const rx of spec.labelPatterns) {
      const re = new RegExp(rx.source, rx.flags.includes('g') ? rx.flags : `${rx.flags}g`);
      let m: RegExpExecArray | null;
      while ((m = re.exec(p.fullText)) !== null) {
        if (!m[1]) continue;
        const val = m[1].trim().replace(/[。，、；.,;]+$/, '');
        if (
          (spec.fieldKey === 'PayIntv' || spec.fieldKey === 'Years' || spec.fieldKey === 'PayYears') &&
          isProductGuideOptionListText(lineContainingMatch(p.fullText, m.index))
        ) {
          continue;
        }
        if (
          spec.fieldKey === 'InsuredIdTypeValidDate' &&
          val === '长期' &&
          /受益顺序|法定继承人/.test(p.fullText)
        ) {
          continue;
        }
        if (isPlaceholderExtractedValue(val)) {
          if (!placeholderMatch) placeholderMatch = { value: val, page: p.pageNumber };
          continue;
        }
        return { value: val, page: p.pageNumber };
      }
    }
  }

  // 2. Tabular layout extraction for Amnt, PayYears, Years, RiskName (header line -> data row below)
  if (spec.fieldKey === 'Amnt') {
    for (const p of pages) {
      for (let i = 0; i < p.lines.length; i++) {
        if (/基本保险金额/.test(p.lines[i])) {
          for (let j = i; j <= Math.min(i + 5, p.lines.length - 1); j++) {
            const candidateLine = p.lines[j];
            if (j === i && !/[0-9]/.test(candidateLine)) continue;
            const amtMatch = candidateLine.match(
              /(?:RMB|CNY|¥|￥)\s*[0-9,]+\.\d{2}|(?:RMB|CNY|¥|￥)\s*[0-9]+(?:\.\d{1,2})?/i
            );
            if (amtMatch) {
              return {
                value: amtMatch[0].replace(/\s+/g, ''),
                page: p.pageNumber,
              };
            }
          }
        }
      }
    }
  }

  if (spec.fieldKey === 'PayYears') {
    for (const p of pages) {
      for (let i = 0; i < p.lines.length; i++) {
        if (/交费(?:期间|年期)/.test(p.lines[i])) {
          for (let j = i + 1; j <= Math.min(i + 5, p.lines.length - 1); j++) {
            const candidateLine = p.lines[j];
            const pyMatch = candidateLine.match(
              /(一次交清|趸交|—————————|[0-9]{1,2}\s*年(?=(?:\s*(?:年|月|季|半年)?交|\s|$))|至\s*[0-9]{1,3}\s*周?岁)/
            );
            if (pyMatch) {
              return { value: pyMatch[1].replace(/\s+/g, ''), page: p.pageNumber };
            }
          }
        }
      }
    }
  }

  if (spec.fieldKey === 'Years') {
    for (const p of pages) {
      for (let i = 0; i < p.lines.length; i++) {
        if (/(?:保险期间|保障期间)/.test(p.lines[i]) && !/[。；]/.test(p.lines[i])) {
          for (let j = i + 1; j <= Math.min(i + 5, p.lines.length - 1); j++) {
            const candidateLine = p.lines[j];
            if (/首期保险费|特别约定/.test(candidateLine)) break;
            const yrMatch = candidateLine.match(
              /(被保险人终身|保至终身|终身|至\s*[0-9]{1,3}\s*周?岁)(?=\s|RMB|¥|￥|[0-9]|一次交清|趸交|$)/
            );
            if (yrMatch) {
              return { value: yrMatch[1].replace(/\s+/g, ''), page: p.pageNumber };
            }
            // If no 终身/至XX周岁, check if line has both insurance period and pay years (e.g. "RMB100000.00 RMB25.95 1年 一次交清")
            const allPeriods = Array.from(
              candidateLine.matchAll(/(?<![0-9.])([0-9]{1,3}\s*年)(?!\s*[0-9]{1,2}\s*月)/g)
            ).map((m) => m[1].replace(/\s+/g, ''));
            if (
              allPeriods.length >= 2 ||
              (allPeriods.length === 1 && /一次交清|趸交/.test(candidateLine))
            ) {
              return { value: allPeriods[0], page: p.pageNumber };
            }
          }
        }
      }
    }
  }

  if (spec.fieldKey === 'RiskName') {
    for (const p of pages) {
      for (let i = 0; i < p.lines.length; i++) {
        if (/险种名称/.test(p.lines[i])) {
          for (let j = i + 1; j <= Math.min(i + 5, p.lines.length - 1); j++) {
            const candidateLine = p.lines[j];
            const riskMatch = candidateLine.match(
              /(?:^(?:\d{4,8}|主险|附加险|险)?\s*)([^\s]+(?:终身寿险|年金保险|重大疾病保险|两全保险|意外伤害保险|医疗保险|养老年金保险|年金)(?:（[^）]+）|\([^)]+\))*)/
            );
            if (riskMatch) {
              let rName = riskMatch[1].replace(/^保险(?=瑞众|华夏)/, '');
              if (
                !rName.endsWith('）') &&
                j + 1 < p.lines.length &&
                /(?:^|\s)保险（[^）]+）/.test(p.lines[j + 1].trim())
              ) {
                rName += p.lines[j + 1].trim().match(/(?:^|\s)(保险（[^）]+）)/)?.[1] || '';
              }
              return { value: rName, page: p.pageNumber };
            }
          }
        }
      }
    }
  }

  // 3. Exact XML value or alias match ONLY for high-entropy values (never generic prose words like "一次交清" or "长期")
  if (normXml.length > 0 && isHighEntropyToken(normXml)) {
    for (const p of pages) {
      const normPage = normalizeForMatch(p.fullText);
      if (normPage.includes(normXml)) {
        return { value: xmlVal, page: p.pageNumber };
      }
      for (const alias of aliases) {
        if (alias && isHighEntropyToken(normalizeForMatch(alias)) && normPage.includes(normalizeForMatch(alias))) {
          return { value: alias, page: p.pageNumber };
        }
      }
    }
  }

  // 4. Fuzzy prefix token match (catches truncated/tail-modified IDs like ContNo 2026155082668000)
  if (spec.fuzzyPrefixLen && normXml.length > spec.fuzzyPrefixLen) {
    const prefix = normXml.slice(0, spec.fuzzyPrefixLen);
    const escaped = prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const tokenRx = new RegExp(`(${escaped}[A-Za-z0-9*-]{2,})`, 'g');
    for (const p of pages) {
      const m = p.fullText.match(tokenRx);
      if (m && m[0]) {
        return { value: m[0], page: p.pageNumber };
      }
    }
  }

  // 5. Special handling for ShiftPremAndPrem fallback to numeric Prem alone
  if (spec.fieldKey === 'ShiftPremAndPrem') {
    const numMatch = xmlVal.match(/([0-9]+\.[0-9]{2})/);
    if (numMatch) {
      const numStr = numMatch[1];
      for (const p of pages) {
        if (p.fullText.includes(numStr)) {
          return { value: numStr, page: p.pageNumber };
        }
      }
    }
  }

  if (placeholderMatch) {
    return placeholderMatch;
  }

  return { value: '', page: 1 };
}

/**
 * Performs core field reconciliation across Old Platform PDF and New Platform PDF
 * (with optional XML baseline if rawXml is non-empty).
 */
export function reconcileThreeWay(
  parsedXml: ParsedXmlDataset,
  rawXml: string,
  oldPages: PdfPageData[],
  newPages: PdfPageData[]
): {
  checks: ThreeWayFieldCheck[];
  diffs: ContractFieldDiff[];
  lineDiffs: PageLineDiff[];
} {
  const checks: ThreeWayFieldCheck[] = [];
  const diffs: ContractFieldDiff[] = [];
  const hasXml = rawXml.trim().length > 0;

  CORE_FIELD_SPECS.forEach((spec, idx) => {
    const xmlVal = hasXml ? spec.getXmlValue(parsedXml, rawXml) : '';
    const oldRes =
      oldPages.length > 0
        ? extractValueFromPdfPages(oldPages, xmlVal, spec)
        : { value: '', page: 1 };
    const newRes =
      newPages.length > 0
        ? extractValueFromPdfPages(newPages, xmlVal, spec)
        : { value: '', page: 1 };

    const normXml = canonicalizeFieldValue(spec.fieldKey, xmlVal);
    const normOld = canonicalizeFieldValue(spec.fieldKey, oldRes.value);
    const normNew = canonicalizeFieldValue(spec.fieldKey, newRes.value);
    const aliases = (spec.oldExpectedAlias ? spec.oldExpectedAlias(xmlVal || newRes.value) : []).map(
      (a) => canonicalizeFieldValue(spec.fieldKey, a)
    );

    const oldMatchesExact = normOld !== '' && normOld === normXml;
    const oldMatchesAlias = normOld !== '' && aliases.includes(normOld);
    const oldMatchesXml = oldMatchesExact || oldMatchesAlias;

    const newMatchesExact = normNew !== '' && normNew === normXml;
    const newMatchesAlias = normNew !== '' && aliases.includes(normNew);
    const newMatchesXml = newMatchesExact || newMatchesAlias;

    let status: ThreeWayStatus = 'XML_ONLY';
    let note = '尚未上传打印服务商/打印平台PDF';

    if (!hasXml) {
      if (oldPages.length > 0 && newPages.length > 0) {
        const aliasSeed = (seed: string) =>
          spec.oldExpectedAlias ? spec.oldExpectedAlias(seed) : [];
        if (normOld !== '' && normOld === normNew) {
          status = 'MATCH';
          note = '打印服务商PDF与打印平台PDF核对一致';
        } else if (
          areSemanticallyEquivalent(spec.fieldKey, oldRes.value, newRes.value, aliasSeed)
        ) {
          status = 'MATCH';
          note = `打印服务商与打印平台取值语义一致（已归一格式差异：${oldRes.value} ≈ ${newRes.value}）`;
        } else if (normOld === '' && normNew === '') {
          status = 'BOTH_DIFF';
          note = '打印服务商与打印平台PDF均未检出该字段，无法判定一致';
        } else if (normOld !== '' && normNew === '') {
          status = 'NEW_PLATFORM_ERR';
          note = `打印平台PDF未检出该字段（打印服务商为 ${oldRes.value}）`;
        } else if (normOld === '' && normNew !== '') {
          status = 'OLD_PLATFORM_DIFF';
          note = `打印服务商PDF未检出该字段（打印平台为 ${newRes.value}）`;
        } else {
          status = 'NEW_PLATFORM_ERR';
          note = `打印平台PDF(${newRes.value})与打印服务商PDF(${oldRes.value})不一致`;
        }
      } else if (newPages.length > 0) {
        status = 'NEW_MATCH_XML_ONLY';
        note = normNew
          ? `打印平台PDF已提取(${newRes.value})，待上传打印服务商PDF比对`
          : '打印平台PDF未检出该字段，待上传打印服务商PDF比对';
      } else if (oldPages.length > 0) {
        status = 'OLD_MATCH_XML_ONLY';
        note = normOld
          ? `打印服务商PDF已提取(${oldRes.value})，待上传打印平台PDF比对`
          : '打印服务商PDF未检出该字段，待上传打印平台PDF比对';
      }
    } else if (oldPages.length > 0 && newPages.length > 0) {
      if (oldMatchesXml && newMatchesXml && normOld === normNew) {
        status = 'MATCH';
        note = 'XML、打印服务商PDF、打印平台PDF 三方一致';
      } else if (oldMatchesExact && newMatchesExact) {
        status = 'MATCH';
        note = 'XML、打印服务商PDF、打印平台PDF 三方一致';
      } else if (oldMatchesAlias && newMatchesExact) {
        status = 'OLD_PLATFORM_DIFF';
        note = `打印服务商PDF做了字典转换(${xmlVal} → ${oldRes.value})，打印平台直接输出原始XML(${newRes.value})`;
      } else if (oldMatchesXml && !newMatchesXml) {
        status = 'NEW_PLATFORM_ERR';
        note =
          normNew === ''
            ? '打印平台PDF未检出该字段（可能漏映射或空白），打印服务商与XML一致'
            : `打印平台PDF生成值(${newRes.value})与打印服务商/XML(${oldRes.value})不一致`;
      } else if (!oldMatchesXml && newMatchesXml) {
        status = 'OLD_PLATFORM_DIFF';
        note = `打印服务商PDF(${oldRes.value || '未检出'})与XML(${xmlVal})有格式差异，打印平台直接输出XML原值(${newRes.value})`;
      } else if (normOld === '' && normNew === '') {
        status = 'BOTH_DIFF';
        note = `打印服务商PDF与打印平台PDF均未检出该字段（XML值为 ${xmlVal}），无法判定一致`;
      } else if (normOld !== '' && normOld === normNew) {
        status = 'BOTH_DIFF';
        note = `新旧PDF抽取内容一致(${oldRes.value})，但与当前XML(${xmlVal})不符，请确认XML是否匹配`;
      } else {
        status = 'BOTH_DIFF';
        note = `新旧PDF均与XML存在差异：旧=${oldRes.value || '未检出'}，新=${newRes.value || '未检出'}`;
      }
    } else if (newPages.length > 0) {
      if (newMatchesXml) {
        status = 'NEW_MATCH_XML_ONLY';
        note = '打印平台PDF与承保XML核对一致（打印服务商PDF未上传，尚不能判定三方一致）';
      } else {
        status = 'NEW_PLATFORM_ERR';
        note = `打印平台PDF(${newRes.value || '未检出'})与承保XML(${xmlVal})不一致（打印服务商PDF未上传）`;
      }
    } else if (oldPages.length > 0) {
      if (oldMatchesXml) {
        status = 'OLD_MATCH_XML_ONLY';
        note = '打印服务商PDF与承保XML核对一致（打印平台PDF未上传，尚不能判定三方一致）';
      } else {
        status = 'OLD_PLATFORM_DIFF';
        note = `打印服务商PDF(${oldRes.value || '未检出'})与承保XML(${xmlVal})存在差异（打印平台PDF未上传）`;
      }
    }

    const page =
      (newPages.length > 0 ? newRes.page : 0) ||
      (oldPages.length > 0 ? oldRes.page : 0) ||
      1;
    const checkId = `CHK-${String(idx + 1).padStart(3, '0')}`;

    checks.push({
      id: checkId,
      fieldKey: spec.fieldKey,
      fieldLabel: spec.fieldLabel,
      xmlXPath: spec.xmlXPath,
      xmlValue: xmlVal,
      oldPdfValue: oldRes.value,
      newPdfValue: newRes.value,
      status,
      severity: spec.severity,
      page,
      note,
    });

    if (
      status === 'NEW_PLATFORM_ERR' ||
      status === 'BOTH_DIFF' ||
      (status === 'OLD_PLATFORM_DIFF' && oldPages.length > 0 && newPages.length > 0)
    ) {
      const diffId = `DIFF-${String(diffs.length + 1).padStart(3, '0')}`;
      diffs.push({
        id: diffId,
        fieldKey: spec.fieldKey,
        fieldLabel: spec.fieldLabel,
        page,
        xmlXPath: spec.xmlXPath,
        xmlValue: xmlVal,
        oldPlatformValue: oldRes.value || xmlVal,
        newPlatformValue: newRes.value,
        severity: status === 'OLD_PLATFORM_DIFF' ? 'minor' : spec.severity,
        category: spec.category,
        bbox: { x: 20, y: 20, w: 30, h: 4 },
        rootCause:
          status === 'OLD_PLATFORM_DIFF'
            ? `打印服务商对该字段做了业务字典/格式转换（${oldRes.value}），而打印平台输出了不同格式（${newRes.value}）。`
            : newRes.value === ''
            ? `打印平台模板未能成功渲染或抽取到字段 ${spec.fieldLabel}（打印服务商值为 "${oldRes.value || xmlVal}"），导致PDF对应位置缺失或空白。`
            : `打印平台模板字段输出异常：打印服务商输出 "${oldRes.value}"，但打印平台错误输出 "${newRes.value}"。`,
        fixRecommendation: `核对打印平台模板字段 ${spec.fieldKey} 的数据源绑定路径，并保持与打印服务商一致的字典转换与宽度自适应规则。`,
        impactAnalysis:
          spec.severity === 'blocker'
            ? '高风险致命差异(Blocker)：核心保单凭据数据在打印服务商与打印平台间不一致，直接影响合同法律效力与理赔核验，核验不通过。'
            : spec.severity === 'major'
            ? '中风险严重差异(Major)：违反保单凭证规范或影响佣金/单证核销，需优先修复。'
            : '轻微格式差异(Minor)：建议对齐打印服务商字典格式化规范以提升客户体验。',
        vtsPatch: `[Field: ${spec.fieldKey}]\nDataSource = "${parsedXml.control.xmlDataSource}"\nXPath = "${spec.xmlXPath}"\nAutoTruncate = False`,
        xslfoPatch: `<fo:block><xsl:value-of select="${spec.xmlXPath}"/></fo:block>`,
        javaPatch: `fieldMap.put("${spec.fieldKey}", xpath.evaluate("${spec.xmlXPath}", doc));`,
      });
    }
  });

  // Also check CashValue table rows if both PDFs and XML have cash values
  if (parsedXml.cashValues.length > 0 && oldPages.length > 0 && newPages.length > 0) {
    const oldAll = oldPages.map((p) => p.fullText).join('\n');
    const newAll = newPages.map((p) => p.fullText).join('\n');
    parsedXml.cashValues.slice(0, 10).forEach((row) => {
      const inOld = oldAll.includes(row.cashValue);
      const inNew = newAll.includes(row.cashValue);
      if (inOld && !inNew) {
        const diffId = `DIFF-${String(diffs.length + 1).padStart(3, '0')}`;
        const pageFound =
          oldPages.find((p) => p.fullText.includes(row.cashValue))?.pageNumber || 3;
        diffs.push({
          id: diffId,
          fieldKey: `CashValueRow${row.years}`,
          fieldLabel: `现金价值表第${row.years}年金额缺失/异常`,
          page: pageFound,
          xmlXPath: `/DATASET/Value/ROW[${row.years}]/CashValue`,
          xmlValue: row.cashValue,
          oldPlatformValue: row.cashValue,
          newPlatformValue: '0.00 / 未检出',
          severity: 'blocker',
          category: 'LOOP_PAGINATION_BUG',
          bbox: { x: 40, y: 40, w: 20, h: 3 },
          rootCause: `打印平台PDF在现金价值表第${row.years}保单年度未正确输出金额 ${row.cashValue}（打印服务商已正常输出），通常由跨页表格循环游标重置或分页截断引起。`,
          fixRecommendation: `检查模板现金价值循环表(Value/ROW)分页属性，关闭分页重置游标(ResetScopeOnPageBreak=False)。`,
          impactAnalysis: '致命阻断(Blocker)：现金价值利益表数据缺失或归零将引发严重退保/理赔法律纠纷。',
          vtsPatch: `[Repeater: CashValueTable]\nXPath = "/DATASET/Value/ROW"\nKeepCursorAlive = True\nResetScopeOnPageBreak = False`,
          xslfoPatch: `<xsl:for-each select="/DATASET/Value/ROW"><fo:table-row>...</fo:table-row></xsl:for-each>`,
          javaPatch: `table.setKeepWithNext(true);`,
        });
      }
    });
  }

  const lineDiffs = computePageLineDiffs(oldPages, newPages, rawXml);

  return { checks, diffs, lineDiffs };
}

/**
 * Computes page-by-page line differences between Old PDF and New PDF
 */
export function computePageLineDiffs(
  oldPages: PdfPageData[],
  newPages: PdfPageData[],
  rawXml: string
): PageLineDiff[] {
  if (oldPages.length === 0 || newPages.length === 0) return [];

  const maxPages = Math.max(oldPages.length, newPages.length);
  const results: PageLineDiff[] = [];

  for (let p = 1; p <= maxPages; p++) {
    const oldLines = oldPages.find((pg) => pg.pageNumber === p)?.lines || [];
    const newLines = newPages.find((pg) => pg.pageNumber === p)?.lines || [];
    const maxLen = Math.max(oldLines.length, newLines.length);

    for (let i = 0; i < maxLen; i++) {
      const o = (oldLines[i] || '').trim();
      const n = (newLines[i] || '').trim();
      if (o === n) continue;

      // Ignore minor whitespace-only diffs
      if (normalizeForMatch(o) === normalizeForMatch(n)) continue;

      let diffType: 'CHANGED' | 'ONLY_OLD' | 'ONLY_NEW' = 'CHANGED';
      if (o && !n) diffType = 'ONLY_OLD';
      else if (!o && n) diffType = 'ONLY_NEW';

      // Check if numbers/tokens from old line exist in XML
      const tokens = o.match(/[A-Za-z0-9.-]{4,}/g) || [];
      const xmlMatched =
        tokens.length > 0 && tokens.some((tok) => rawXml.includes(tok));

      results.push({
        pageNumber: p,
        lineIndex: i + 1,
        oldLine: o,
        newLine: n,
        xmlMatched,
        diffType,
      });
    }
  }

  return results;
}
