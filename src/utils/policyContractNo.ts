import { ThreeWayFieldCheck, UploadedPdfDoc } from '../types/contract';

const POLICY_NO_RE = /\b(\d{12,22})\b/;

function fromFilename(name?: string): string {
  if (!name) return '';
  const hit = name.match(POLICY_NO_RE);
  return hit?.[1] || '';
}

function fromText(text?: string): string {
  if (!text) return '';
  const labeled = text.match(
    /(?:保单合同号|保险合同编号|合同号|保单号)[：:\s]*([0-9]{12,22})/
  );
  if (labeled?.[1]) return labeled[1];
  const hit = text.match(POLICY_NO_RE);
  return hit?.[1] || '';
}

/** Resolve a non-empty 保单合同号 from XML / matrix / PDF / filename. */
export function resolvePolicyContractNo(input: {
  xmlContNo?: string;
  xmlFileName?: string;
  oldPdf?: UploadedPdfDoc | null;
  newPdf?: UploadedPdfDoc | null;
  checks?: ThreeWayFieldCheck[];
}): string {
  const xml = (input.xmlContNo || '').trim();
  if (xml && xml !== '未知保单号') return xml;

  const contCheck = input.checks?.find((c) => c.fieldKey === 'ContNo');
  for (const value of [
    contCheck?.xmlValue,
    contCheck?.oldPdfValue,
    contCheck?.newPdfValue,
  ]) {
    const v = (value || '').trim();
    if (v && v !== '未知保单号' && v !== '(空)' && v !== '[未检出]') return v;
  }

  const fromFiles = [
    fromFilename(input.xmlFileName),
    fromFilename(input.oldPdf?.fileName),
    fromFilename(input.newPdf?.fileName),
    fromText(input.oldPdf?.fullText),
    fromText(input.newPdf?.fullText),
  ].find(Boolean);

  return fromFiles || '';
}
