import * as pdfjsLib from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFPageProxy } from 'pdfjs-dist/legacy/build/pdf.mjs';
import jsQR from 'jsqr';
import {
  PdfPageData,
  PdfTextItem,
  PlacedPdfImage,
  UploadedPdfDoc,
} from '../types/contract';
import { groupPdfItemsIntoLines } from './pdfReconciler';
import { extractPageElementsFromVector } from './pageElements';
import { collectPlacedImages, refineSquareMark } from './pdfImagePlacement';

// Configure PDF.js legacy worker for broad browser compatibility
if (typeof window !== 'undefined' && pdfjsLib.GlobalWorkerOptions) {
  pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
    'pdfjs-dist/legacy/build/pdf.worker.min.mjs',
    import.meta.url
  ).toString();
}

function getDocumentParams(data: Uint8Array) {
  return {
    data,
    cMapUrl: '/pdfjs/cmaps/',
    cMapPacked: true,
    standardFontDataUrl: '/pdfjs/standard_fonts/',
  };
}

/**
 * Parses an ArrayBuffer into page text, image-op presence, and per-page comparable elements
 */
export async function parsePdfArrayBuffer(
  arrayBuffer: ArrayBuffer,
  fileName: string,
  fileSize: number,
  onProgress?: (current: number, total: number) => void
): Promise<UploadedPdfDoc> {
  const loadingTask = pdfjsLib.getDocument(
    getDocumentParams(new Uint8Array(arrayBuffer.slice(0)))
  );
  const pdf = await loadingTask.promise;

  const pages: PdfPageData[] = [];

  for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
    const page = await pdf.getPage(pageNum);
    const textContent = await page.getTextContent();

    const baseViewport = page.getViewport({ scale: 1 });
    const items: PdfTextItem[] = [];
    for (const rawItem of textContent.items) {
      if ('str' in rawItem && typeof rawItem.str === 'string') {
        const tx = rawItem.transform;
        const [vx, vy] = pdfjsLib.Util.applyTransform(
          [tx[4] ?? 0, tx[5] ?? 0],
          baseViewport.transform
        );
        const fontHeight =
          Math.hypot(tx[2] ?? 0, tx[3] ?? 0) || rawItem.height || 12;
        items.push({
          str: rawItem.str,
          x: vx,
          y: baseViewport.height - vy,
          width: rawItem.width ?? 0,
          height: fontHeight,
        });
      }
    }
    let placedImages: PlacedPdfImage[] = [];
    try {
      const opList = await page.getOperatorList();
      const ops = pdfjsLib.OPS;
      placedImages = collectPlacedImages(
        opList.fnArray,
        opList.argsArray,
        {
          save: ops.save,
          restore: ops.restore,
          transform: ops.transform,
          paintImageXObject: ops.paintImageXObject,
          paintInlineImageXObject: ops.paintInlineImageXObject,
          paintImageMaskXObject: ops.paintImageMaskXObject,
          paintFormXObjectBegin: ops.paintFormXObjectBegin,
          paintFormXObjectEnd: ops.paintFormXObjectEnd,
          beginAnnotation: ops.beginAnnotation,
          endAnnotation: ops.endAnnotation,
        },
        baseViewport.width,
        baseViewport.height
      );
    } catch {
      placedImages = [];
    }

    const lines = groupPdfItemsIntoLines(items);
    const fullText = lines.join('\n');
    const mentionsQr = /保单验真|二维码|微信扫/.test(fullText);
    if (
      placedImages.some((image) => image.kind === 'qr') &&
      typeof document !== 'undefined'
    ) {
      placedImages = await decodeQrMarks(page, placedImages, mentionsQr);
    } else {
      placedImages = placedImages.map((image) =>
        refineSquareMark(image, null, mentionsQr)
      );
    }
    const imageOpCount = placedImages.length;
    const hasEmbeddedImages = imageOpCount > 0;

    const basePage: PdfPageData = {
      pageNumber: pageNum,
      lines,
      fullText,
      items,
      pageWidth: baseViewport.width,
      pageHeight: baseViewport.height,
      hasEmbeddedImages,
      imageOpCount,
      placedImages,
    };

    basePage.elements = extractPageElementsFromVector(basePage);
    pages.push(basePage);

    if (onProgress) {
      onProgress(pageNum, pdf.numPages);
    }
  }

  await loadingTask.destroy();

  return {
    fileName,
    fileSize,
    pageCount: pages.length,
    pages,
    fullText: pages.map((p) => p.elements?.fullText || p.fullText).join('\n\n'),
    arrayBuffer,
  };
}

async function decodeQrMarks(
  page: PDFPageProxy,
  images: PlacedPdfImage[],
  pageMentionsQr: boolean
): Promise<PlacedPdfImage[]> {
  const viewport = page.getViewport({ scale: 3 });
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.floor(viewport.width));
  canvas.height = Math.max(1, Math.floor(viewport.height));
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) {
    return images.map((image) => refineSquareMark(image, null, pageMentionsQr));
  }
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  await page.render({ canvasContext: context, viewport }).promise;

  return images.map((image) => {
    if (image.kind !== 'qr') return image;
    const rect = viewport.convertToViewportRectangle([
      image.x,
      image.y,
      image.x + image.w,
      image.y + image.h,
    ]);
    const x = Math.max(0, Math.floor(Math.min(rect[0], rect[2])) - 6);
    const y = Math.max(0, Math.floor(Math.min(rect[1], rect[3])) - 6);
    const w = Math.min(
      canvas.width - x,
      Math.ceil(Math.abs(rect[2] - rect[0])) + 12
    );
    const h = Math.min(
      canvas.height - y,
      Math.ceil(Math.abs(rect[3] - rect[1])) + 12
    );
    if (w < 20 || h < 20) return refineSquareMark(image, null, pageMentionsQr);
    try {
      const pixels = context.getImageData(x, y, w, h);
      const code = jsQR(new Uint8ClampedArray(pixels.data), w, h);
      return refineSquareMark(image, code?.data ?? null, pageMentionsQr);
    } catch {
      return refineSquareMark(image, null, pageMentionsQr);
    }
  });
}

/**
 * Reads a local PDF and reports byte progress from the file reader.
 */
export function readFileWithProgress(
  file: File,
  onProgress?: (loaded: number, total: number) => void
): Promise<ArrayBuffer> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onprogress = (event) => {
      if (!onProgress || !event.lengthComputable) return;
      onProgress(event.loaded, event.total || file.size);
    };
    reader.onload = () => {
      if (reader.result instanceof ArrayBuffer) {
        onProgress?.(file.size, file.size || 1);
        resolve(reader.result);
        return;
      }
      reject(new Error('无法读取 PDF'));
    };
    reader.onerror = () => {
      reject(reader.error ?? new Error('读取 PDF 失败'));
    };
    reader.readAsArrayBuffer(file);
  });
}

/**
 * Parses an uploaded PDF File
 */
export async function parsePdfFile(
  file: File,
  onProgress?: (current: number, total: number) => void
): Promise<UploadedPdfDoc> {
  const arrayBuffer = await readFileWithProgress(file);
  return parsePdfArrayBuffer(arrayBuffer, file.name, file.size, onProgress);
}

/**
 * Renders a specific page of a stored PDF ArrayBuffer onto an HTMLCanvasElement
 */
export async function renderPdfPageToCanvas(
  arrayBuffer: ArrayBuffer,
  pageNumber: number,
  canvas: HTMLCanvasElement,
  scale = 1.4
): Promise<{ width: number; height: number }> {
  const loadingTask = pdfjsLib.getDocument(
    getDocumentParams(new Uint8Array(arrayBuffer.slice(0)))
  );
  const pdf = await loadingTask.promise;

  const safePage = Math.min(Math.max(1, pageNumber), pdf.numPages);
  const page = await pdf.getPage(safePage);
  const viewport = page.getViewport({ scale });

  const context = canvas.getContext('2d');
  if (!context) {
    await loadingTask.destroy();
    throw new Error('无法获取 Canvas 2D 渲染上下文');
  }

  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(viewport.width * dpr);
  canvas.height = Math.floor(viewport.height * dpr);
  canvas.style.width = '100%';
  canvas.style.height = 'auto';

  context.setTransform(dpr, 0, 0, dpr, 0, 0);

  await page.render({
    canvasContext: context,
    viewport,
  }).promise;

  await loadingTask.destroy();

  return { width: viewport.width, height: viewport.height };
}

/** pdf.js scale=1 ≈ 72 DPI；3 ≈ 216 DPI，兼顾细字可读与浏览器 Canvas 上限。 */
export const RECOGNITION_RENDER_SCALE = 3;
/** 识别链路默认用 PNG，避免 JPEG 有损压缩造成文字边缘失真。 */
export const RECOGNITION_IMAGE_MIME = 'image/png' as const;
/** 单边最长像素，避免超大页触发浏览器 Canvas 限制。 */
export const RECOGNITION_MAX_EDGE_PX = 4096;

export type RenderPageImageOptions = {
  /** 渲染倍率；默认 RECOGNITION_RENDER_SCALE。过大时会按 MAX_EDGE 自动下调。 */
  scale?: number;
  /** 输出格式；识别默认 PNG（无损）。仅预览可用 JPEG。 */
  mimeType?: 'image/png' | 'image/jpeg';
  /** 仅 mimeType=image/jpeg 时生效；识别链路不要用。 */
  jpegQuality?: number;
  /** 最长边像素上限。 */
  maxEdgePx?: number;
};

/**
 * 将 PDF 单页渲成高保真页图（默认 PNG）。
 * 矢量页光栅化不可避免，但通过高 DPI + 无损 PNG 最大程度保持版面与文字边缘一致性。
 */
export async function renderPdfPageToBase64Image(
  arrayBuffer: ArrayBuffer,
  pageNumber: number,
  options: RenderPageImageOptions = {}
): Promise<{ base64: string; mimeType: string; scaleUsed: number; width: number; height: number }> {
  const mimeType = options.mimeType || RECOGNITION_IMAGE_MIME;
  const maxEdgePx = options.maxEdgePx || RECOGNITION_MAX_EDGE_PX;
  let scale = options.scale ?? RECOGNITION_RENDER_SCALE;

  const loadingTask = pdfjsLib.getDocument(
    getDocumentParams(new Uint8Array(arrayBuffer.slice(0)))
  );
  const pdf = await loadingTask.promise;

  const safePage = Math.min(Math.max(1, pageNumber), pdf.numPages);
  const page = await pdf.getPage(safePage);
  const baseViewport = page.getViewport({ scale: 1 });
  const maxEdge = Math.max(baseViewport.width, baseViewport.height);
  if (maxEdge > 0 && maxEdge * scale > maxEdgePx) {
    scale = maxEdgePx / maxEdge;
  }
  const viewport = page.getViewport({ scale });

  const offscreen = document.createElement('canvas');
  offscreen.width = Math.max(1, Math.floor(viewport.width));
  offscreen.height = Math.max(1, Math.floor(viewport.height));

  const context = offscreen.getContext('2d', {
    alpha: false,
    willReadFrequently: false,
  });
  if (!context) {
    await loadingTask.destroy();
    throw new Error('无法创建离屏 Canvas 上下文');
  }

  context.imageSmoothingEnabled = false;
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, offscreen.width, offscreen.height);

  await page.render({
    canvasContext: context,
    viewport,
  }).promise;

  await loadingTask.destroy();

  const dataUrl =
    mimeType === 'image/jpeg'
      ? offscreen.toDataURL('image/jpeg', options.jpegQuality ?? 0.95)
      : offscreen.toDataURL('image/png');

  return {
    base64: dataUrl.replace(/^data:image\/\w+;base64,/, ''),
    mimeType,
    scaleUsed: scale,
    width: offscreen.width,
    height: offscreen.height,
  };
}
