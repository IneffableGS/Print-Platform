import crypto from 'node:crypto';
import type {
  DomesticVisionProviderInfo,
  PageComparableElements,
  VisionAttemptTrace,
  VisionPageRecognitionResult,
} from '../src/types/contract.ts';

export interface RecognizePageInput {
  pageNumber: number;
  imageBase64: string;
  mimeType?: string;
  vectorTextHint?: string;
  sectionHint?: string;
}

export interface PageSemanticAuditResult {
  pageNumber: number;
  verdict: 'CONSISTENT' | 'MINOR_DIFF' | 'CRITICAL_DIFF';
  summary: string;
  keyFindings: string[];
  templateFixSuggestion: string;
  providerUsed?: string;
  modelUsed?: string;
  fallbackTrace?: VisionAttemptTrace[];
}

interface ProviderTierSpec {
  id: string;
  name: string;
  vendor: string;
  model: string;
  tier: number;
  envKey: string;
  role: string;
  endpoint: string;
  getApiKey: () => string | undefined;
  supportsJsonObjectMode: boolean;
}

export class VisionServiceError extends Error {
  statusCode: number;
  isQuotaExhausted: boolean;
  attempts: VisionAttemptTrace[];

  constructor(
    message: string,
    statusCode = 500,
    isQuotaExhausted = false,
    attempts: VisionAttemptTrace[] = []
  ) {
    super(message);
    this.statusCode = statusCode;
    this.isQuotaExhausted = isQuotaExhausted;
    this.attempts = attempts;
  }
}

// Server-side in-memory OCR cache keyed by SHA-256 of rendered page image bytes + pageNumber
const ocrPageCache = new Map<string, VisionPageRecognitionResult>();
const MAX_CACHE_SIZE = 200;

function computePageCacheKey(pageNumber: number, base64Clean: string): string {
  const hash = crypto.createHash('sha256').update(base64Clean).digest('hex');
  return `${pageNumber}:${hash}`;
}

function setCachedPageResult(
  key: string,
  val: VisionPageRecognitionResult
): void {
  if (ocrPageCache.size >= MAX_CACHE_SIZE) {
    const firstKey = ocrPageCache.keys().next().value;
    if (firstKey) ocrPageCache.delete(firstKey);
  }
  ocrPageCache.set(key, val);
}

/**
 * Multi-tier Chinese Domestic Multimodal Vision Failover Chain.
 * Supports cross-vendor failover AND intra-vendor heavy->light downgrade.
 */
function buildDomesticProviderChain(): ProviderTierSpec[] {
  const dashscopeEndpoint =
    process.env.DASHSCOPE_BASE_URL ||
    'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions';
  const zhipuEndpoint =
    process.env.ZHIPU_BASE_URL ||
    'https://open.bigmodel.cn/api/paas/v4/chat/completions';
  const doubaoEndpoint =
    process.env.DOUBAO_BASE_URL ||
    'https://ark.cn-beijing.volces.com/api/v3/chat/completions';
  const siliconEndpoint =
    process.env.SILICONFLOW_BASE_URL ||
    'https://api.siliconflow.cn/v1/chat/completions';
  const customEndpoint = process.env.CUSTOM_VISION_BASE_URL || '';

  const chain: ProviderTierSpec[] = [
    {
      id: 'qwen-vl-primary',
      name: '阿里云百炼 · 通义千问视觉',
      vendor: 'Alibaba Cloud (Qwen)',
      model: process.env.DASHSCOPE_MODEL || 'qwen-vl-max',
      tier: 1,
      envKey: 'DASHSCOPE_API_KEY',
      role: '主力高精度单证/表格/印章OCR',
      endpoint: dashscopeEndpoint,
      getApiKey: () => process.env.DASHSCOPE_API_KEY,
      supportsJsonObjectMode: true,
    },
    {
      id: 'qwen-vl-downgrade',
      name: '阿里云百炼 · 通义千问2.5-VL轻量降级',
      vendor: 'Alibaba Cloud (Qwen Fallback)',
      model: process.env.DASHSCOPE_FALLBACK_MODEL || 'qwen2.5-vl-7b-instruct',
      tier: 2,
      envKey: 'DASHSCOPE_API_KEY',
      role: '同厂高并发限流降级',
      endpoint: dashscopeEndpoint,
      getApiKey: () => process.env.DASHSCOPE_API_KEY,
      supportsJsonObjectMode: true,
    },
    {
      id: 'zhipu-glm4v-plus',
      name: '智谱 AI · GLM-4V-Plus',
      vendor: 'Zhipu AI (GLM)',
      model: process.env.ZHIPU_MODEL || 'glm-4v-plus',
      tier: 3,
      envKey: 'ZHIPU_API_KEY',
      role: '一级跨厂商容灾（中文保险语义强）',
      endpoint: zhipuEndpoint,
      getApiKey: () => process.env.ZHIPU_API_KEY,
      supportsJsonObjectMode: false,
    },
    {
      id: 'zhipu-glm4v-flash',
      name: '智谱 AI · GLM-4V-Flash',
      vendor: 'Zhipu AI (GLM Flash)',
      model: process.env.ZHIPU_FALLBACK_MODEL || 'glm-4v-flash',
      tier: 4,
      envKey: 'ZHIPU_API_KEY',
      role: '免费/极速高并发兜底降级',
      endpoint: zhipuEndpoint,
      getApiKey: () => process.env.ZHIPU_API_KEY,
      supportsJsonObjectMode: false,
    },
    {
      id: 'doubao-vision-pro',
      name: '火山引擎 · 豆包视觉大模型',
      vendor: 'Volcengine (Doubao)',
      model: process.env.DOUBAO_MODEL || 'doubao-1-5-vision-pro-32k-250115',
      tier: 5,
      envKey: 'DOUBAO_API_KEY',
      role: '二级跨厂商容灾（长图/密集票据）',
      endpoint: doubaoEndpoint,
      getApiKey: () => process.env.DOUBAO_API_KEY,
      supportsJsonObjectMode: true,
    },
    {
      id: 'siliconflow-qwen-vl',
      name: '硅基流动 · Qwen2.5-VL-72B',
      vendor: 'SiliconFlow (开源网关)',
      model: process.env.SILICONFLOW_MODEL || 'Qwen/Qwen2.5-VL-72B-Instruct',
      tier: 6,
      envKey: 'SILICONFLOW_API_KEY',
      role: '开源多模态多节点聚合兜底',
      endpoint: siliconEndpoint,
      getApiKey: () => process.env.SILICONFLOW_API_KEY,
      supportsJsonObjectMode: true,
    },
  ];

  if (customEndpoint) {
    chain.unshift({
      id: 'custom-private-vision',
      name: '企业私有化国产视觉网关 (Qwen2.5-VL/InternVL)',
      vendor: 'Private / Intranet',
      model: process.env.CUSTOM_VISION_MODEL || 'Qwen2.5-VL-72B-Instruct',
      tier: 0,
      envKey: 'CUSTOM_VISION_BASE_URL',
      role: '内网零外泄首选（vLLM / OneAPI）',
      endpoint: customEndpoint.endsWith('/chat/completions')
        ? customEndpoint
        : `${customEndpoint.replace(/\/$/, '')}/chat/completions`,
      getApiKey: () => process.env.CUSTOM_VISION_API_KEY || 'private-token',
      supportsJsonObjectMode: true,
    });
  }

  return chain;
}

export function getDomesticVisionHealth(): {
  visionConfigured: boolean;
  configuredCount: number;
  providers: DomesticVisionProviderInfo[];
} {
  const chain = buildDomesticProviderChain();
  const providers: DomesticVisionProviderInfo[] = chain.map((p) => ({
    id: p.id,
    name: p.name,
    vendor: p.vendor,
    model: p.model,
    tier: p.tier,
    envKey: p.envKey,
    configured: Boolean(p.getApiKey()),
    role: p.role,
  }));
  const configuredCount = providers.filter((p) => p.configured).length;
  return {
    visionConfigured: configuredCount > 0,
    configuredCount,
    providers,
  };
}

function safeJsonParse<T>(rawText: string | undefined, fallback: string): T {
  const raw = (rawText ?? fallback).trim();
  const stripped = raw
    .replace(/^```json\s*/i, '')
    .replace(/^```\s*/i, '')
    .replace(/\s*```$/i, '')
    .trim();

  try {
    return JSON.parse(stripped) as T;
  } catch {
    // Recover first JSON object/array block if model wrapped prose around JSON
    const objStart = stripped.indexOf('{');
    const objEnd = stripped.lastIndexOf('}');
    if (objStart >= 0 && objEnd > objStart) {
      return JSON.parse(stripped.slice(objStart, objEnd + 1)) as T;
    }
    throw new Error('模型未返回有效 JSON 结构');
  }
}

type OpenAiContentPart =
  | { type: 'text'; text: string }
  | { type: 'image_url'; image_url: { url: string } };

async function invokeDomesticChatCompletion(
  provider: ProviderTierSpec,
  systemInstruction: string,
  userParts: OpenAiContentPart[],
  timeoutMs = 55000
): Promise<string> {
  const apiKey = provider.getApiKey();
  if (!apiKey) {
    throw new Error(`未配置 ${provider.envKey}`);
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const body: Record<string, unknown> = {
      model: provider.model,
      messages: [
        { role: 'system', content: systemInstruction },
        { role: 'user', content: userParts },
      ],
      max_tokens: 4096,
      temperature: 0.1,
    };

    if (provider.supportsJsonObjectMode) {
      body.response_format = { type: 'json_object' };
    }

    const res = await fetch(provider.endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${apiKey}`,
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    });

    const text = await res.text();
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}: ${text.slice(0, 320)}`);
    }

    const json = JSON.parse(text) as {
      choices?: Array<{ message?: { content?: string | Array<{ text?: string }> } }>;
      error?: { message?: string };
    };

    if (json.error?.message) {
      throw new Error(json.error.message);
    }

    const content = json.choices?.[0]?.message?.content;
    if (typeof content === 'string') return content;
    if (Array.isArray(content)) {
      return content.map((c) => c.text || '').join('\n');
    }
    throw new Error('响应中未包含有效内容字段');
  } finally {
    clearTimeout(timer);
  }
}

async function executeWithDomesticFailover<T>(
  systemInstruction: string,
  userParts: OpenAiContentPart[],
  parseFn: (raw: string) => T
): Promise<{
  data: T;
  providerUsed: string;
  modelUsed: string;
  fallbackTrace: VisionAttemptTrace[];
}> {
  const chain = buildDomesticProviderChain();
  const armed = chain.filter((p) => Boolean(p.getApiKey()));

  if (armed.length === 0) {
    throw new VisionServiceError(
      '后端尚未配置中国国产多模态视觉模型密钥。请在系统环境变量（Settings > Secrets 或 .env）中至少配置一项：DASHSCOPE_API_KEY（通义千问 Qwen-VL）、ZHIPU_API_KEY（智谱 GLM-4V）、DOUBAO_API_KEY（火山豆包 Vision）、SILICONFLOW_API_KEY（硅基流动）或私有化 CUSTOM_VISION_BASE_URL。',
      503,
      false,
      []
    );
  }

  const trace: VisionAttemptTrace[] = [];
  let sawQuota = false;

  for (const provider of armed) {
    const start = Date.now();
    try {
      const rawText = await invokeDomesticChatCompletion(
        provider,
        systemInstruction,
        userParts
      );
      const parsed = parseFn(rawText);
      trace.push({
        providerId: provider.id,
        providerName: provider.name,
        model: provider.model,
        status: 'SUCCESS',
        durationMs: Date.now() - start,
      });
      return {
        data: parsed,
        providerUsed: provider.name,
        modelUsed: provider.model,
        fallbackTrace: trace,
      };
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.includes('429') || /quota|rate|limit|余额/i.test(msg)) {
        sawQuota = true;
      }
      trace.push({
        providerId: provider.id,
        providerName: provider.name,
        model: provider.model,
        status: 'FAILED',
        durationMs: Date.now() - start,
        error: msg.slice(0, 180),
      });
    }
  }

  const summary = trace
    .map((t) => `${t.providerName}(${t.model}): ${t.error || '失败'}`)
    .join(' | ');
  throw new VisionServiceError(
    `全部已配置的国产多模态视觉模型（共 ${armed.length} 级降级节点）均调用失败：${summary}`,
    sawQuota ? 429 : 502,
    sawQuota,
    trace
  );
}

/**
 * Recognizes every text and visual element on a single insurance contract PDF page
 * using the Chinese Domestic Multimodal Vision failover chain + SHA-256 cache.
 */
export async function recognizeContractPageWithVision(
  input: RecognizePageInput
): Promise<VisionPageRecognitionResult> {
  const base64Clean = input.imageBase64.replace(/^data:image\/\w+;base64,/, '');
  const cacheKey = computePageCacheKey(input.pageNumber, base64Clean);
  const cached = ocrPageCache.get(cacheKey);
  if (cached) {
    return cached;
  }

  const mimeType = input.mimeType || 'image/jpeg';
  const prompt = [
    `你是一位资深保险合同单证质检与文档结构化识别专家。请完整识别第 ${input.pageNumber} 页电子保单合同图片中的**全部可见文字、表格、键值对以及视觉元素（印章、二维码、条形码、签字、勾选框、水印、Logo）**。`,
    input.sectionHint ? `参考章节分类：${input.sectionHint}` : '',
    input.vectorTextHint
      ? `PDF矢量层已有参考文本（可能仅含侧边栏或部分字段，请以图像全貌补全全部主体内容）：\n${input.vectorTextHint.slice(0, 1200)}`
      : '该页PDF矢量文本极少或为空（纯图片/扫描页），请完整OCR识别画面内全部内容。',
    '请严格输出一个纯 JSON 对象（不要加 markdown 注释），结构如下：',
    `{
  "pageNumber": ${input.pageNumber},
  "sectionName": "章节名（如 封面/风险提示、公司简介、个人保险合同扉页、合同目录、保险单明细、现金价值表、投保单/告知声明、投保提示书、产品条款、客户服务指南、批注栏、客户须知、封底）",
  "pageCode": "边缘页码如 01/02 或空字符串",
  "headings": ["页面标题数组"],
  "keyValues": [{"label": "字段名", "value": "字段值(空白填(空白))", "category": "policy|applicant|insured|beneficiary|plan|agent|bank|meta", "importance": "critical|standard"}],
  "tables": [{"title": "表格标题", "headers": ["列1"], "rows": [["值1"]]}],
  "visualElements": [{"type": "SEAL|QR_CODE|BARCODE|SIGNATURE|CHECKBOX|WATERMARK|LOGO", "label": "元素名称", "detail": "详细内容或文字", "checked": true}],
  "paragraphs": ["正文段落列表"],
  "fullText": "按阅读顺序完整文本"
}`,
  ]
    .filter(Boolean)
    .join('\n');

  const systemInstruction =
    '你是中国保险电子保单全要素视觉识别引擎。严格按要求的 JSON Schema 输出忠实于图像内容的中文识别结果，严禁编造保单号、身份证号或金额。';

  const { data, providerUsed, modelUsed, fallbackTrace } =
    await executeWithDomesticFailover(
      systemInstruction,
      [
        {
          type: 'image_url',
          image_url: { url: `data:${mimeType};base64,${base64Clean}` },
        },
        { type: 'text', text: prompt },
      ],
      (raw) => safeJsonParse<VisionPageRecognitionResult>(raw, '{}')
    );

  const normalized: VisionPageRecognitionResult = {
    pageNumber: input.pageNumber,
    sectionName: data.sectionName || input.sectionHint || '合同页面',
    pageCode: data.pageCode,
    headings: Array.isArray(data.headings) ? data.headings : [],
    keyValues: Array.isArray(data.keyValues) ? data.keyValues : [],
    tables: Array.isArray(data.tables) ? data.tables : [],
    visualElements: Array.isArray(data.visualElements) ? data.visualElements : [],
    paragraphs: Array.isArray(data.paragraphs) ? data.paragraphs : [],
    fullText: data.fullText || '',
    ocrNote: `由国产视觉大模型 [${providerUsed} / ${modelUsed}] 完成识别`,
    providerUsed,
    modelUsed,
    fallbackTrace,
  };

  setCachedPageResult(cacheKey, normalized);
  return normalized;
}

/**
 * Recognizes a batch of up to 4 PDF pages in a single multimodal call with failover.
 */
export async function recognizeContractPagesBatchWithVision(
  inputs: RecognizePageInput[]
): Promise<{
  results: VisionPageRecognitionResult[];
  cachedCount: number;
  providerUsed?: string;
  modelUsed?: string;
  fallbackTrace?: VisionAttemptTrace[];
}> {
  if (inputs.length === 0) {
    return { results: [], cachedCount: 0 };
  }

  const resultsByPage = new Map<number, VisionPageRecognitionResult>();
  const uncached: Array<
    RecognizePageInput & { base64Clean: string; cacheKey: string }
  > = [];
  let cachedCount = 0;

  for (const item of inputs) {
    const base64Clean = item.imageBase64.replace(/^data:image\/\w+;base64,/, '');
    const cacheKey = computePageCacheKey(item.pageNumber, base64Clean);
    const hit = ocrPageCache.get(cacheKey);
    if (hit) {
      resultsByPage.set(item.pageNumber, hit);
      cachedCount += 1;
    } else {
      uncached.push({ ...item, base64Clean, cacheKey });
    }
  }

  let providerUsed: string | undefined;
  let modelUsed: string | undefined;
  let fallbackTrace: VisionAttemptTrace[] | undefined;

  if (uncached.length === 1) {
    const single = await recognizeContractPageWithVision(uncached[0]);
    resultsByPage.set(uncached[0].pageNumber, single);
    providerUsed = single.providerUsed;
    modelUsed = single.modelUsed;
    fallbackTrace = single.fallbackTrace;
  } else if (uncached.length > 1) {
    const parts: OpenAiContentPart[] = [
      {
        type: 'text',
        text: `以下是同一份电子保单合同中的 ${uncached.length} 页截图，请逐页独立完成 OCR 全要素识别，严格返回 JSON 对象 {"results": [ ... ]}（每项包含 pageNumber, sectionName, pageCode, headings, keyValues, tables, visualElements, paragraphs, fullText）。`,
      },
    ];

    for (const item of uncached) {
      parts.push({
        type: 'text',
        text: `--- 第 ${item.pageNumber} 页（参考章节：${item.sectionHint || '未指定'}${
          item.vectorTextHint
            ? `；矢量层参考文本：${item.vectorTextHint.slice(0, 300)}`
            : '；纯图片/扫描页'
        }） ---`,
      });
      parts.push({
        type: 'image_url',
        image_url: {
          url: `data:${item.mimeType || 'image/jpeg'};base64,${item.base64Clean}`,
        },
      });
    }

    const systemInstruction =
      '你是保险合同单证多模态 OCR 质检专家。请严格按每张图片真实画面逐页输出 JSON {"results": [...]}，禁止跨页混淆或编造数据。';

    const batchRes = await executeWithDomesticFailover(
      systemInstruction,
      parts,
      (raw) =>
        safeJsonParse<{ results?: VisionPageRecognitionResult[] }>(
          raw,
          '{"results":[]}'
        )
    );

    providerUsed = batchRes.providerUsed;
    modelUsed = batchRes.modelUsed;
    fallbackTrace = batchRes.fallbackTrace;

    const returned = batchRes.data.results || [];
    for (let idx = 0; idx < uncached.length; idx++) {
      const reqItem = uncached[idx];
      const matched =
        returned.find((r) => r.pageNumber === reqItem.pageNumber) ||
        returned[idx];
      if (matched) {
        const normalized: VisionPageRecognitionResult = {
          pageNumber: reqItem.pageNumber,
          sectionName: matched.sectionName || reqItem.sectionHint || '合同页面',
          pageCode: matched.pageCode,
          headings: Array.isArray(matched.headings) ? matched.headings : [],
          keyValues: Array.isArray(matched.keyValues) ? matched.keyValues : [],
          tables: Array.isArray(matched.tables) ? matched.tables : [],
          visualElements: Array.isArray(matched.visualElements)
            ? matched.visualElements
            : [],
          paragraphs: Array.isArray(matched.paragraphs) ? matched.paragraphs : [],
          fullText: matched.fullText || '',
          ocrNote: `由国产视觉大模型 [${providerUsed} / ${modelUsed}] 批量识别`,
          providerUsed,
          modelUsed,
          fallbackTrace,
        };
        setCachedPageResult(reqItem.cacheKey, normalized);
        resultsByPage.set(reqItem.pageNumber, normalized);
      }
    }
  }

  const orderedResults = inputs
    .map((inp) => resultsByPage.get(inp.pageNumber))
    .filter((r): r is VisionPageRecognitionResult => Boolean(r));

  return {
    results: orderedResults,
    cachedCount,
    providerUsed,
    modelUsed,
    fallbackTrace,
  };
}

/**
 * Generates an AI semantic audit summary for a page's comparison between Old & New PDFs
 * using the Chinese Domestic Multimodal/Text Failover Chain.
 */
export async function auditPageDiffsWithAi(
  pageNumber: number,
  oldEl?: PageComparableElements,
  newEl?: PageComparableElements,
  xmlSummary?: Record<string, string>
): Promise<PageSemanticAuditResult> {
  const payload = {
    pageNumber,
    xmlSummary: xmlSummary || {},
    oldPage: oldEl
      ? {
          sectionName: oldEl.sectionName,
          pageCode: oldEl.pageCode,
          keyValues: oldEl.keyValues.slice(0, 40),
          tablesCount: oldEl.tables.length,
          visualElements: oldEl.visualElements,
          excerpt: oldEl.fullText.slice(0, 1500),
        }
      : null,
    newPage: newEl
      ? {
          sectionName: newEl.sectionName,
          pageCode: newEl.pageCode,
          keyValues: newEl.keyValues.slice(0, 40),
          tablesCount: newEl.tables.length,
          visualElements: newEl.visualElements,
          excerpt: newEl.fullText.slice(0, 1500),
        }
      : null,
  };

  const prompt = `请对第 ${pageNumber} 页电子保单的新旧平台元素识别结果与XML承保数据进行单页语义核对分析，并严格输出纯 JSON 对象：
{
  "pageNumber": ${pageNumber},
  "verdict": "CONSISTENT | MINOR_DIFF | CRITICAL_DIFF",
  "summary": "简明核对结论",
  "keyFindings": ["关键发现1", "关键发现2"],
  "templateFixSuggestion": "给打印平台模板工程师的修复建议"
}
输入数据：
${JSON.stringify(payload, null, 2)}`;

  const systemInstruction =
    '你是保险打印平台质量审查专家。基于输入的双版页面识别要素严格返回 JSON 审核结论。';

  const { data, providerUsed, modelUsed, fallbackTrace } =
    await executeWithDomesticFailover(
      systemInstruction,
      [{ type: 'text', text: prompt }],
      (raw) => safeJsonParse<PageSemanticAuditResult>(raw, '{}')
    );

  return {
    pageNumber: data.pageNumber || pageNumber,
    verdict: data.verdict || 'MINOR_DIFF',
    summary: data.summary || '',
    keyFindings: Array.isArray(data.keyFindings) ? data.keyFindings : [],
    templateFixSuggestion: data.templateFixSuggestion || '',
    providerUsed,
    modelUsed,
    fallbackTrace,
  };
}
