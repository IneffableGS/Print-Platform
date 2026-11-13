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
 * Groups raw PDF.js text items into reading-order lines based on Y coordinates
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
      for (const item of row) {
        if (prevEnd >= 0 && item.x - prevEnd > 4) {
          line += ' ';
        }
        line += item.str;
        prevEnd = item.x + item.width;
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
    fieldKey: 'AppntZipCode',
    fieldLabel: '投保人邮政编码',
    xmlXPath: '/DATASET/LCCont/AppntZipCode',
    getXmlValue: (d) => d.lcCont.appntZipCode,
    labelPatterns: [/邮政编码[：:\s]*([0-9]{6})/, /邮编[：:\s]*([0-9]{6})/],
    severity: 'minor',
    category: 'FALLBACK_EMPTY_FIELD',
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
    oldExpectedAlias: (v) =>
      v.startsWith('3000') || v.startsWith('9999') ? ['长期'] : [],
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

function extractValueFromPdfPages(
  pages: PdfPageData[],
  xmlVal: string,
  spec: FieldSpec
): { value: string; page: number } {
  const normXml = normalizeForMatch(xmlVal);
  const aliases = spec.oldExpectedAlias ? spec.oldExpectedAlias(xmlVal) : [];

  // 1. Anchored regex label pattern search FIRST across reconstructed lines (skip placeholder blanks & empty beneficiary template rows)
  let placeholderMatch: { value: string; page: number } | null = null;
  for (const p of pages) {
    for (const line of p.lines) {
      if (
        spec.fieldKey === 'InsuredIdTypeValidDate' &&
        (/受益顺序|法定继承人|男女出生日期/.test(line) || /姓名[：:]\s*国籍/.test(line))
      ) {
        continue;
      }
      for (const rx of spec.labelPatterns) {
        const m = line.match(rx);
        if (m && m[1]) {
          const val = m[1].trim();
          if (isPlaceholderExtractedValue(val)) {
            if (!placeholderMatch) placeholderMatch = { value: val, page: p.pageNumber };
            continue;
          }
          return { value: val, page: p.pageNumber };
        }
      }
    }
    // Also check fullText for multi-token label matches
    for (const rx of spec.labelPatterns) {
      const m = p.fullText.match(rx);
      if (m && m[1]) {
        const val = m[1].trim();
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

  // 2. Tabular layout extraction for Amnt, PayYears, RiskName (header line -> data row below)
  if (spec.fieldKey === 'Amnt') {
    for (const p of pages) {
      for (let i = 0; i < p.lines.length; i++) {
        if (/基本保险金额/.test(p.lines[i])) {
          for (let j = i; j <= Math.min(i + 3, p.lines.length - 1); j++) {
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
          for (let j = i + 1; j <= Math.min(i + 3, p.lines.length - 1); j++) {
            const candidateLine = p.lines[j];
            const pyMatch = candidateLine.match(
              /(一次交清|趸交|—————————|[0-9]{1,2}年(?=(?:年|月|季|半年)?交|\s|$)|至[0-9]{1,3}周?岁)/
            );
            if (pyMatch) {
              return { value: pyMatch[1], page: p.pageNumber };
            }
          }
        }
      }
    }
  }

  if (spec.fieldKey === 'RiskName') {
    for (const p of pages) {
      for (let i = 0; i < p.lines.length; i++) {
        if (/险种名称/.test(p.lines[i]) && /保险金额|保险费|保障期间|保险期间/.test(p.lines[i])) {
          for (let j = i + 1; j <= Math.min(i + 3, p.lines.length - 1); j++) {
            const candidateLine = p.lines[j];
            const riskMatch = candidateLine.match(
              /(?:^(?:\d{4,8}|主险|附加险)?\s*)([^\s\d]+(?:终身寿险|年金保险|重大疾病保险|两全保险|意外伤害保险|医疗保险|养老年金保险)[^\s]*)/
            );
            if (riskMatch) {
              return { value: riskMatch[1].replace(/^保险/, ''), page: p.pageNumber };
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
 * Performs real 3-way reconciliation across XML, Old Platform PDF, and New Platform PDF.
 * Strictly distinguishes single-side PDF comparison vs true 3-way comparison.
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

  CORE_FIELD_SPECS.forEach((spec, idx) => {
    const xmlVal = spec.getXmlValue(parsedXml, rawXml);
    const oldRes =
      oldPages.length > 0
        ? extractValueFromPdfPages(oldPages, xmlVal, spec)
        : { value: '', page: 1 };
    const newRes =
      newPages.length > 0
        ? extractValueFromPdfPages(newPages, xmlVal, spec)
        : { value: '', page: 1 };

    const normXml = normalizeForMatch(xmlVal);
    const normOld = normalizeForMatch(oldRes.value);
    const normNew = normalizeForMatch(newRes.value);
    const aliases = (spec.oldExpectedAlias ? spec.oldExpectedAlias(xmlVal) : []).map(
      normalizeForMatch
    );

    const oldMatchesExact = normOld !== '' && normOld === normXml;
    const oldMatchesAlias = normOld !== '' && aliases.includes(normOld);
    const oldMatchesXml = oldMatchesExact || oldMatchesAlias;

    const newMatchesExact = normNew !== '' && normNew === normXml;
    const newMatchesAlias = normNew !== '' && aliases.includes(normNew);
    const newMatchesXml = newMatchesExact || newMatchesAlias;

    let status: ThreeWayStatus = 'XML_ONLY';
    let note = '仅加载了XML，尚未上传旧/新平台PDF';

    if (oldPages.length > 0 && newPages.length > 0) {
      if (oldMatchesXml && newMatchesXml && normOld === normNew) {
        status = 'MATCH';
        note = 'XML、旧平台PDF、新平台PDF 三方一致';
      } else if (oldMatchesExact && newMatchesExact) {
        status = 'MATCH';
        note = 'XML、旧平台PDF、新平台PDF 三方一致';
      } else if (oldMatchesAlias && newMatchesExact) {
        status = 'OLD_PLATFORM_DIFF';
        note = `旧平台PDF做了字典转换(${xmlVal} → ${oldRes.value})，新平台直接输出原始XML(${newRes.value})`;
      } else if (oldMatchesXml && !newMatchesXml) {
        status = 'NEW_PLATFORM_ERR';
        note =
          normNew === ''
            ? '新平台PDF未检出该字段（可能漏映射或空白），旧平台与XML一致'
            : `新平台PDF生成值(${newRes.value})与旧平台/XML(${oldRes.value})不一致`;
      } else if (!oldMatchesXml && newMatchesXml) {
        status = 'OLD_PLATFORM_DIFF';
        note = `旧平台PDF(${oldRes.value || '未检出'})与XML(${xmlVal})有格式差异，新平台直接输出XML原值(${newRes.value})`;
      } else if (normOld === '' && normNew === '') {
        status = 'BOTH_DIFF';
        note = `旧平台PDF与新平台PDF均未检出该字段（XML值为 ${xmlVal}），无法判定一致`;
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
        note = '新平台PDF与承保XML核对一致（旧平台PDF未上传，尚不能判定三方一致）';
      } else {
        status = 'NEW_PLATFORM_ERR';
        note = `新平台PDF(${newRes.value || '未检出'})与承保XML(${xmlVal})不一致（旧平台PDF未上传）`;
      }
    } else if (oldPages.length > 0) {
      if (oldMatchesXml) {
        status = 'OLD_MATCH_XML_ONLY';
        note = '旧平台PDF与承保XML核对一致（新平台PDF未上传，尚不能判定三方一致）';
      } else {
        status = 'OLD_PLATFORM_DIFF';
        note = `旧平台PDF(${oldRes.value || '未检出'})与承保XML(${xmlVal})存在差异（新平台PDF未上传）`;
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
            ? `旧平台对该字段做了业务字典/格式转换（如 ${xmlVal} → ${oldRes.value}），而新平台直接输出了原始XML内容（${newRes.value}）。`
            : newRes.value === ''
            ? `新打印平台模板未能成功渲染或抽取到节点 ${spec.xmlXPath}（XML真实值为 "${xmlVal}"），导致PDF对应位置缺失或空白。`
            : `新打印平台模板绑定路径或格式化逻辑异常：XML节点 ${spec.xmlXPath} 值为 "${xmlVal}"，旧平台输出 "${oldRes.value}"，但新平台错误输出 "${newRes.value}"。`,
        fixRecommendation: `核对新打印平台模板字段 ${spec.fieldKey} 的数据源路径，严格绑定至 ${spec.xmlXPath}，并保持与旧平台一致的字典转换与宽度自适应规则。`,
        impactAnalysis:
          spec.severity === 'blocker'
            ? '致命阻断(Blocker)：核心保单凭据数据与承保中心XML不一致，直接影响合同法律效力与理赔核验，严禁上线。'
            : spec.severity === 'major'
            ? '严重缺陷(Major)：违反保单凭证规范或影响佣金/单证核销，上线前必须修复。'
            : '轻微格式差异(Minor)：建议对齐旧平台字典格式化规范以提升客户体验。',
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
          rootCause: `新平台PDF在现金价值表第${row.years}保单年度未正确输出金额 ${row.cashValue}（旧平台已正常输出），通常由跨页表格循环游标重置或分页截断引起。`,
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
