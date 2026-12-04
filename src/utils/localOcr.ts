import type {
  PlacedPdfImage,
  UploadedPdfDoc,
  VisionPageRecognitionResult,
} from '../types/contract';
import {
  arrangeOcrReadingOrder,
  dropLinesOverMarks,
  extractKeyValuesFromLines,
  pageHasReliableVectorText,
  sanitizePdfText,
  visualsFromPlacedImages,
  type OcrLineBox,
} from './pageElements';
import { renderPdfPageToBase64Image } from './pdfBrowser';

type TesseractWorker = Awaited<
  ReturnType<(typeof import('tesseract.js'))['createWorker']>
>;

let workerPromise: Promise<TesseractWorker> | null = null;
let progressCallback: ((statusText: string) => void) | null = null;

async function getSharedOcrWorker(): Promise<TesseractWorker> {
  if (!workerPromise) {
    workerPromise = (async () => {
      const { createWorker } = await import('tesseract.js');
      const worker = await createWorker('chi_sim+eng', 1, {
        workerPath: '/tesseract/worker.min.js',
        corePath: '/tesseract/core',
        langPath: '/tesseract/lang-data',
        workerBlobURL: false,
        logger: (m) => {
          if (!progressCallback) return;
          if (m.status === 'loading tesseract core') {
            progressCallback('正在加载 OCR 核心引擎...');
          } else if (m.status === 'loading language traineddata') {
            progressCallback(
              `正在下载中文语言字库 (${Math.round((m.progress || 0) * 100)}%)`
            );
          } else if (m.status === 'initializing api') {
            progressCallback('正在初始化中文 OCR 引擎...');
          } else if (m.status === 'recognizing text') {
            progressCallback(
              `正在 OCR 识别图像文字 (${Math.round((m.progress || 0) * 100)}%)`
            );
          }
        },
      });
      return worker;
    })().catch((err) => {
      workerPromise = null;
      throw err;
    });
  }
  return workerPromise;
}

function linesFromOcrBlocks(data: {
  text?: string | null;
  blocks?: Array<{
    paragraphs?: Array<{
      lines?: Array<{ text?: string; bbox?: { x0: number; y0: number; x1: number; y1: number } }>;
    }>;
  }> | null;
}): OcrLineBox[] {
  const lines: OcrLineBox[] = [];
  for (const block of data.blocks || []) {
    for (const paragraph of block.paragraphs || []) {
      for (const line of paragraph.lines || []) {
        if (!line.bbox || !line.text) continue;
        lines.push({ text: line.text, ...line.bbox });
      }
    }
  }
  return lines;
}

function markBoxesOnCanvas(
  images: PlacedPdfImage[],
  pageWidth: number,
  pageHeight: number,
  scale: number
): OcrLineBox[] {
  if (pageWidth <= 0 || pageHeight <= 0) return [];
  return images
    .filter((image) => image.kind === 'seal' || image.kind === 'signature' || image.kind === 'qr')
    .map((image) => ({
      text: '',
      x0: image.x * scale,
      x1: (image.x + image.w) * scale,
      y0: (pageHeight - image.y - image.h) * scale,
      y1: (pageHeight - image.y) * scale,
    }));
}

/**
 * Built-in browser-side OCR engine (Tesseract.js chi_sim+eng) that runs with zero cloud API keys.
 * Used automatically when no Domestic Multimodal LLM key is configured.
 */
export async function recognizePdfPageLocally(
  doc: UploadedPdfDoc,
  pageNumber: number,
  onProgress?: (statusText: string) => void
): Promise<VisionPageRecognitionResult> {
  progressCallback = onProgress || null;
  try {
    const sourcePage = doc.pages.find((p) => p.pageNumber === pageNumber);
    if (pageHasReliableVectorText(sourcePage?.elements)) {
      onProgress?.(`第 ${pageNumber} 页文字层可读，跳过整页识别`);
      const marks = visualsFromPlacedImages(
        pageNumber,
        sourcePage?.placedImages
      );
      return {
        pageNumber,
        sectionName: sourcePage?.elements?.sectionName || `第 ${pageNumber} 页`,
        pageCode: sourcePage?.elements?.pageCode,
        headings: sourcePage?.elements?.headings || [],
        keyValues: (sourcePage?.elements?.keyValues || []).map((kv) => ({
          label: kv.label,
          value: kv.value,
          category: kv.category,
          importance: kv.importance,
        })),
        tables: (sourcePage?.elements?.tables || []).map((table) => ({
          title: table.title,
          headers: table.headers,
          rows: table.rows,
        })),
        visualElements: marks.map((mark) => ({
          type: mark.type,
          label: mark.label,
          detail: mark.detail,
          checked: mark.checked,
        })),
        paragraphs: sourcePage?.elements?.paragraphs || [],
        fullText: sourcePage?.elements?.fullText || '',
        providerUsed: '矢量文字层',
        modelUsed: '跳过整页 OCR',
        ocrEngineType: 'local-tesseract',
        ocrNote:
          '该页文字层可读，已跳过整页图像识别，避免和整页底图抢文字。印章与签名只确认位置，二维码单独解码。',
      };
    }

    onProgress?.(`正在渲染第 ${pageNumber} 页高保真页图...`);
    const { base64, mimeType, scaleUsed } = await renderPdfPageToBase64Image(
      doc.arrayBuffer,
      pageNumber
    );

    const dataUrl = `data:${mimeType};base64,${base64}`;
    const worker = await getSharedOcrWorker();

    onProgress?.(`正在识别第 ${pageNumber} 页图像文字...`);
    const { data } = await worker.recognize(dataUrl, {}, { text: true, blocks: true });
    const markBoxes = markBoxesOnCanvas(
      sourcePage?.placedImages || [],
      sourcePage?.pageWidth || 0,
      sourcePage?.pageHeight || 0,
      scaleUsed
    );
    const located = dropLinesOverMarks(linesFromOcrBlocks(data), markBoxes);
    const arranged =
      located.length > 0
        ? arrangeOcrReadingOrder(located)
        : arrangeOcrReadingOrder(
            ((data.text as string) || '')
              .split(/\r?\n/)
              .map((text, index) => ({
                text,
                x0: 0,
                y0: index * 20,
                x1: 200,
                y1: index * 20 + 16,
              }))
          );

    const rawLines = arranged.paragraphs
      .map((line) => sanitizePdfText(line))
      .filter((line) => line.length > 0);
    const cleanedFullText = arranged.fullText || rawLines.join('\n');
    const parsedKv = extractKeyValuesFromLines(rawLines, pageNumber);
    const headings = arranged.headings;
    const paragraphs = arranged.paragraphs;

    const pageEl = doc.pages.find((p) => p.pageNumber === pageNumber)?.elements;

    return {
      pageNumber,
      sectionName: pageEl?.sectionName || `第 ${pageNumber} 页`,
      pageCode: pageEl?.pageCode,
      headings,
      keyValues: parsedKv.map((kv) => ({
        label: kv.label,
        value: kv.value,
        category: kv.category,
        importance: kv.importance,
      })),
      tables: [],
      visualElements: visualsFromPlacedImages(
        pageNumber,
        sourcePage?.placedImages
      ).map((mark) => ({
        type: mark.type,
        label: mark.label,
        detail: mark.detail,
        checked: mark.checked,
      })),
      paragraphs,
      fullText:
        cleanedFullText ||
        pageEl?.fullText ||
        '(该页主要为装饰图形/空白背景，未检出可读文字)',
      providerUsed: '内置本地离线 OCR 引擎',
      modelUsed: 'Tesseract.js (chi_sim+eng)',
      ocrEngineType: 'local-tesseract',
      ocrNote:
        '已由内置本地离线 OCR 按分栏整理图像文字。印章和签名只确认位置，二维码由解码器读取，不把图案强行识别成汉字。',
    };
  } catch (err) {
    const rawMsg = err instanceof Error ? err.message : String(err);
    throw new Error(
      `本地离线 OCR 识别失败（请确认 /tesseract/ 离线资源完整，或在 API 进程配置私有化模型平台 MODEL_CLIENT_KEY / MODEL_BASE_URL）：${rawMsg}`
    );
  } finally {
    progressCallback = null;
  }
}
