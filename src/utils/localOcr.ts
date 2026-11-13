import type {
  UploadedPdfDoc,
  VisionPageRecognitionResult,
} from '../types/contract';
import { extractKeyValuesFromLines, sanitizePdfText } from './pageElements';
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
    onProgress?.(`正在渲染第 ${pageNumber} 页高清图像...`);
    const { base64, mimeType } = await renderPdfPageToBase64Image(
      doc.arrayBuffer,
      pageNumber,
      1.8,
      0.9
    );

    const dataUrl = `data:${mimeType};base64,${base64}`;
    const worker = await getSharedOcrWorker();

    onProgress?.(`正在识别第 ${pageNumber} 页图像文字...`);
    const {
      data: { text },
    } = await worker.recognize(dataUrl);

    const rawLines = (text || '')
      .split(/\r?\n/)
      .map((l) => sanitizePdfText(l))
      .filter((l) => l.length > 0);

    const cleanedFullText = rawLines.join('\n');
    const parsedKv = extractKeyValuesFromLines(rawLines, pageNumber);

    const headings = rawLines
      .filter((l) => l.length >= 2 && l.length <= 28)
      .slice(0, 6);
    const paragraphs = rawLines.filter((l) => l.length > 18);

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
      visualElements: [],
      paragraphs,
      fullText:
        cleanedFullText ||
        pageEl?.fullText ||
        '(该页主要为装饰图形/空白背景，未检出可读文字)',
      providerUsed: '内置本地离线 OCR 引擎',
      modelUsed: 'Tesseract.js (chi_sim+eng)',
      ocrEngineType: 'local-tesseract',
      ocrNote:
        '已由内置本地离线 OCR 引擎（Tesseract 中文+英文）完成图像文字提取（无需配置云端密钥）；若需深度识别电子印章文字、二维码解码与复杂表格结构，可配置国产多模态大模型密钥。',
    };
  } catch (err) {
    const rawMsg = err instanceof Error ? err.message : String(err);
    throw new Error(
      `本地离线 OCR 识别失败（若处于无外网内网环境导致中文语言包无法拉取，请在环境变量配置企业私有化或国产大模型密钥 CUSTOM_VISION_BASE_URL / DASHSCOPE_API_KEY）：${rawMsg}`
    );
  } finally {
    progressCallback = null;
  }
}
