import type { PlacedPdfImage, PlacedPdfImageKind } from '../types/contract';

export type PdfMatrix = [number, number, number, number, number, number];

export interface ImagePaintOps {
  save: number;
  restore: number;
  transform: number;
  paintImageXObject: number;
  paintInlineImageXObject: number;
  paintImageMaskXObject: number;
  paintFormXObjectBegin?: number;
  paintFormXObjectEnd?: number;
  beginAnnotation?: number;
  endAnnotation?: number;
}

type RawKind = PlacedPdfImageKind | 'background' | 'dot';

const IDENTITY: PdfMatrix = [1, 0, 0, 1, 0, 0];

export function multiplyMatrix(current: PdfMatrix, next: PdfMatrix): PdfMatrix {
  const [a1, b1, c1, d1, e1, f1] = current;
  const [a2, b2, c2, d2, e2, f2] = next;
  return [
    a1 * a2 + c1 * b2,
    b1 * a2 + d1 * b2,
    a1 * c2 + c1 * d2,
    b1 * c2 + d1 * d2,
    a1 * e2 + c1 * f2 + e1,
    b1 * e2 + d1 * f2 + f1,
  ];
}

function asMatrix(arg: unknown): PdfMatrix | null {
  const source = Array.isArray(arg) && Array.isArray(arg[0]) ? arg[0] : arg;
  if (!source || typeof source !== 'object' || !('length' in source)) return null;
  const list = Array.from(source as ArrayLike<unknown>);
  if (list.length < 6) return null;
  const nums = list.slice(0, 6).map((value) => Number(value));
  if (nums.some((value) => !Number.isFinite(value))) return null;
  return nums as PdfMatrix;
}

/** Bounding box of the unit square after the current text/image matrix. */
export function imageBoxFromMatrix(ctm: PdfMatrix): {
  x: number;
  y: number;
  w: number;
  h: number;
} {
  const [a, b, c, d, e, f] = ctm;
  const xs = [e, a + e, c + e, a + c + e];
  const ys = [f, b + f, d + f, b + d + f];
  const minX = Math.min(...xs);
  const minY = Math.min(...ys);
  return {
    x: minX,
    y: minY,
    w: Math.max(...xs) - minX,
    h: Math.max(...ys) - minY,
  };
}

export function classifyPlacedBox(
  box: { w: number; h: number },
  pageWidth: number,
  pageHeight: number
): RawKind {
  const { w, h } = box;
  if (w < 8 || h < 8) return 'dot';
  if (w > pageWidth * 0.72 && h > pageHeight * 0.72) return 'background';
  const ratio = w / Math.max(h, 0.01);
  if (ratio > 1.7 && h >= 16 && h <= 55 && w >= 60) return 'signature';
  const square = ratio > 0.8 && ratio < 1.25;
  if (square && w >= 40 && w <= 180) return 'qr';
  return 'logo';
}

/**
 * A near-square mark is only a QR code after a decoder succeeds, or when the
 * page itself tells the reader to scan one. Otherwise a large square is a seal
 * and a small square is a logo. Neither is read as Chinese characters.
 */
export function refineSquareMark(
  image: PlacedPdfImage,
  decoded: string | null,
  pageMentionsQr: boolean
): PlacedPdfImage {
  if (image.kind !== 'qr') return image;
  const payload = decoded?.trim();
  if (payload) return { ...image, kind: 'qr', text: payload };
  if (image.w >= 70 && image.h >= 70) return { ...image, kind: 'seal' };
  if (pageMentionsQr && image.w >= 40 && image.w <= 80) return { ...image, kind: 'qr' };
  return { ...image, kind: 'logo' };
}

function samePlace(
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number }
): boolean {
  return (
    Math.abs(a.x - b.x) <= 8 &&
    Math.abs(a.y - b.y) <= 8 &&
    Math.abs(a.w - b.w) <= 8 &&
    Math.abs(a.h - b.h) <= 8
  );
}

export function dedupePlacedImages(images: PlacedPdfImage[]): PlacedPdfImage[] {
  const kept: PlacedPdfImage[] = [];
  for (const image of images) {
    const existing = kept.find((item) => samePlace(item, image));
    if (!existing) {
      kept.push({ ...image });
      continue;
    }
    if (!existing.text && image.text) {
      existing.text = image.text;
      existing.kind = image.kind;
    }
  }
  return kept;
}

/**
 * Walks a PDF content stream, keeps seals, signatures, QR candidates, and
 * logos, and drops full-page backgrounds plus hairline or bullet images.
 */
export function collectPlacedImages(
  fnArray: ArrayLike<number>,
  argsArray: ArrayLike<unknown>,
  ops: ImagePaintOps,
  pageWidth: number,
  pageHeight: number
): PlacedPdfImage[] {
  let ctm: PdfMatrix = IDENTITY;
  const stack: PdfMatrix[] = [];
  const found: PlacedPdfImage[] = [];

  for (let i = 0; i < fnArray.length; i++) {
    const fn = fnArray[i];
    if (fn === ops.save) {
      stack.push(ctm);
      continue;
    }
    if (fn === ops.restore) {
      ctm = stack.pop() ?? IDENTITY;
      continue;
    }
    if (fn === ops.transform) {
      const matrix = asMatrix(argsArray[i]);
      if (matrix) ctm = multiplyMatrix(ctm, matrix);
      continue;
    }
    if (ops.paintFormXObjectBegin !== undefined && fn === ops.paintFormXObjectBegin) {
      stack.push(ctm);
      const arg = argsArray[i];
      const matrix = Array.isArray(arg) ? asMatrix(arg[0]) : asMatrix(arg);
      if (matrix) ctm = multiplyMatrix(ctm, matrix);
      continue;
    }
    if (ops.paintFormXObjectEnd !== undefined && fn === ops.paintFormXObjectEnd) {
      ctm = stack.pop() ?? IDENTITY;
      continue;
    }
    if (ops.beginAnnotation !== undefined && fn === ops.beginAnnotation) {
      stack.push(ctm);
      ctm = IDENTITY;
      const arg = argsArray[i];
      if (Array.isArray(arg)) {
        const placed = asMatrix(arg[2]);
        const inner = asMatrix(arg[3]);
        if (placed) ctm = multiplyMatrix(ctm, placed);
        if (inner) ctm = multiplyMatrix(ctm, inner);
      }
      continue;
    }
    if (ops.endAnnotation !== undefined && fn === ops.endAnnotation) {
      ctm = stack.pop() ?? IDENTITY;
      continue;
    }
    const paints =
      fn === ops.paintImageXObject ||
      fn === ops.paintInlineImageXObject ||
      fn === ops.paintImageMaskXObject;
    if (!paints) continue;

    const box = imageBoxFromMatrix(ctm);
    const kind = classifyPlacedBox(box, pageWidth, pageHeight);
    if (kind === 'dot' || kind === 'background') continue;
    found.push({ ...box, kind });
  }

  return dedupePlacedImages(found);
}
