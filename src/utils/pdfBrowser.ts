import * as pdfjsLib from 'pdfjs-dist/legacy/build/pdf.mjs';
import { PdfPageData, PdfTextItem, UploadedPdfDoc } from '../types/contract';
import { groupPdfItemsIntoLines } from './pdfReconciler';
import { extractPageElementsFromVector } from './pageElements';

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

    const items: PdfTextItem[] = [];
    for (const rawItem of textContent.items) {
      if ('str' in rawItem && typeof rawItem.str === 'string') {
        const tx = rawItem.transform;
        items.push({
          str: rawItem.str,
          x: tx[4] ?? 0,
          y: tx[5] ?? 0,
          width: rawItem.width ?? 0,
          height: rawItem.height ?? Math.abs(tx[3] ?? 12),
        });
      }
    }

    // Inspect operator list to detect rasterized/embedded image pages, seals, QR, barcodes
    let imageOpCount = 0;
    try {
      const opList = await page.getOperatorList();
      const ops = pdfjsLib.OPS;
      for (const fnId of opList.fnArray) {
        if (
          fnId === ops.paintImageXObject ||
          fnId === ops.paintInlineImageXObject ||
          fnId === ops.paintImageMaskXObject
        ) {
          imageOpCount += 1;
        }
      }
    } catch {
      imageOpCount = 0;
    }

    const lines = groupPdfItemsIntoLines(items);
    const fullText = lines.join('\n');
    const hasEmbeddedImages = imageOpCount > 0;

    const basePage: PdfPageData = {
      pageNumber: pageNum,
      lines,
      fullText,
      items,
      hasEmbeddedImages,
      imageOpCount,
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

/**
 * Parses an uploaded PDF File
 */
export async function parsePdfFile(
  file: File,
  onProgress?: (current: number, total: number) => void
): Promise<UploadedPdfDoc> {
  const arrayBuffer = await file.arrayBuffer();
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

/**
 * Renders a specific PDF page to an offscreen JPEG base64 image for backend Domestic Multimodal Vision OCR
 */
export async function renderPdfPageToBase64Image(
  arrayBuffer: ArrayBuffer,
  pageNumber: number,
  scale = 1.45,
  quality = 0.82
): Promise<{ base64: string; mimeType: string }> {
  const loadingTask = pdfjsLib.getDocument(
    getDocumentParams(new Uint8Array(arrayBuffer.slice(0)))
  );
  const pdf = await loadingTask.promise;

  const safePage = Math.min(Math.max(1, pageNumber), pdf.numPages);
  const page = await pdf.getPage(safePage);
  const viewport = page.getViewport({ scale });

  const offscreen = document.createElement('canvas');
  offscreen.width = Math.floor(viewport.width);
  offscreen.height = Math.floor(viewport.height);

  const context = offscreen.getContext('2d');
  if (!context) {
    await loadingTask.destroy();
    throw new Error('无法创建离屏 Canvas 上下文');
  }

  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, offscreen.width, offscreen.height);

  await page.render({
    canvasContext: context,
    viewport,
  }).promise;

  await loadingTask.destroy();

  const dataUrl = offscreen.toDataURL('image/jpeg', quality);
  return {
    base64: dataUrl.replace(/^data:image\/\w+;base64,/, ''),
    mimeType: 'image/jpeg',
  };
}
