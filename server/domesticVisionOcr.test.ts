import assert from 'node:assert/strict';
import test from 'node:test';
import {
  getDomesticVisionHealth,
  recognizeContractPageWithVision,
  VisionServiceError,
} from './domesticVisionOcr.ts';

test('getDomesticVisionHealth exposes multi-tier Chinese domestic vision failover chain', () => {
  const prevDash = process.env.DASHSCOPE_API_KEY;
  const prevZhipu = process.env.ZHIPU_API_KEY;
  const prevDoubao = process.env.DOUBAO_API_KEY;
  const prevSilicon = process.env.SILICONFLOW_API_KEY;
  const prevCustom = process.env.CUSTOM_VISION_BASE_URL;

  try {
    delete process.env.DASHSCOPE_API_KEY;
    delete process.env.ZHIPU_API_KEY;
    delete process.env.DOUBAO_API_KEY;
    delete process.env.SILICONFLOW_API_KEY;
    delete process.env.CUSTOM_VISION_BASE_URL;

    const none = getDomesticVisionHealth();
    assert.equal(none.visionConfigured, false);
    assert.equal(none.configuredCount, 0);
    assert.ok(none.providers.some((p) => p.model === 'qwen-vl-max'));
    assert.ok(none.providers.some((p) => p.model === 'glm-4v-plus'));
    assert.ok(none.providers.some((p) => p.envKey === 'DOUBAO_API_KEY'));

    process.env.DASHSCOPE_API_KEY = 'test-dashscope-key';
    process.env.ZHIPU_API_KEY = 'test-zhipu-key';
    const armed = getDomesticVisionHealth();
    assert.equal(armed.visionConfigured, true);
    assert.equal(armed.configuredCount, 4); // 2 dashscope tiers + 2 zhipu tiers
  } finally {
    if (prevDash !== undefined) process.env.DASHSCOPE_API_KEY = prevDash;
    else delete process.env.DASHSCOPE_API_KEY;
    if (prevZhipu !== undefined) process.env.ZHIPU_API_KEY = prevZhipu;
    else delete process.env.ZHIPU_API_KEY;
    if (prevDoubao !== undefined) process.env.DOUBAO_API_KEY = prevDoubao;
    else delete process.env.DOUBAO_API_KEY;
    if (prevSilicon !== undefined) process.env.SILICONFLOW_API_KEY = prevSilicon;
    else delete process.env.SILICONFLOW_API_KEY;
    if (prevCustom !== undefined) process.env.CUSTOM_VISION_BASE_URL = prevCustom;
    else delete process.env.CUSTOM_VISION_BASE_URL;
  }
});

test('recognizeContractPageWithVision throws 503 VisionServiceError when no domestic keys exist', async () => {
  const prevDash = process.env.DASHSCOPE_API_KEY;
  const prevZhipu = process.env.ZHIPU_API_KEY;
  const prevDoubao = process.env.DOUBAO_API_KEY;
  const prevSilicon = process.env.SILICONFLOW_API_KEY;
  const prevCustom = process.env.CUSTOM_VISION_BASE_URL;

  try {
    delete process.env.DASHSCOPE_API_KEY;
    delete process.env.ZHIPU_API_KEY;
    delete process.env.DOUBAO_API_KEY;
    delete process.env.SILICONFLOW_API_KEY;
    delete process.env.CUSTOM_VISION_BASE_URL;

    await assert.rejects(
      () =>
        recognizeContractPageWithVision({
          pageNumber: 35,
          imageBase64: 'ZmFrZV9pbWFnZV9ieXRlcw==',
        }),
      (err: unknown) =>
        err instanceof VisionServiceError && err.statusCode === 503
    );
  } finally {
    if (prevDash !== undefined) process.env.DASHSCOPE_API_KEY = prevDash;
    if (prevZhipu !== undefined) process.env.ZHIPU_API_KEY = prevZhipu;
    if (prevDoubao !== undefined) process.env.DOUBAO_API_KEY = prevDoubao;
    if (prevSilicon !== undefined) process.env.SILICONFLOW_API_KEY = prevSilicon;
    if (prevCustom !== undefined) process.env.CUSTOM_VISION_BASE_URL = prevCustom;
  }
});

test('recognizeContractPageWithVision automatically downgrades & fails over across domestic models', async () => {
  const prevDash = process.env.DASHSCOPE_API_KEY;
  const prevZhipu = process.env.ZHIPU_API_KEY;
  const origFetch = globalThis.fetch;

  try {
    process.env.DASHSCOPE_API_KEY = 'mock-dash-key';
    process.env.ZHIPU_API_KEY = 'mock-zhipu-key';

    const calledModels: string[] = [];
    globalThis.fetch = (async (_url: string | URL | Request, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body || '{}')) as { model?: string };
      calledModels.push(body.model || '');

      // Fail Tier 1 (qwen-vl-max) and Tier 2 (qwen2.5-vl-7b-instruct), succeed on Tier 3 (glm-4v-plus)
      if (body.model === 'qwen-vl-max') {
        return new Response('Rate limited', { status: 429 });
      }
      if (body.model === 'qwen2.5-vl-7b-instruct') {
        return new Response('Upstream timeout', { status: 503 });
      }
      return new Response(
        JSON.stringify({
          choices: [
            {
              message: {
                content: JSON.stringify({
                  pageNumber: 35,
                  sectionName: '客户服务指南',
                  pageCode: '35',
                  headings: ['客户服务指南'],
                  keyValues: [
                    {
                      label: '全国统一客服热线',
                      value: '95535',
                      category: 'meta',
                      importance: 'standard',
                    },
                  ],
                  tables: [],
                  visualElements: [],
                  paragraphs: ['24小时客户服务热线：95535'],
                  fullText: '客户服务指南 24小时客户服务热线 95535',
                }),
              },
            },
          ],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      );
    }) as typeof fetch;

    const result = await recognizeContractPageWithVision({
      pageNumber: 35,
      imageBase64: 'dW5pcXVlX2ZhaWxvdmVyX3Rlc3RfaW1hZ2U=',
    });

    assert.deepEqual(calledModels, [
      'qwen-vl-max',
      'qwen2.5-vl-7b-instruct',
      'glm-4v-plus',
    ]);
    assert.equal(result.modelUsed, 'glm-4v-plus');
    assert.equal(result.providerUsed, '智谱 AI · GLM-4V-Plus');
    assert.equal(result.fallbackTrace?.length, 3);
    assert.equal(result.fallbackTrace?.[0].status, 'FAILED');
    assert.equal(result.fallbackTrace?.[1].status, 'FAILED');
    assert.equal(result.fallbackTrace?.[2].status, 'SUCCESS');
    assert.equal(result.keyValues[0]?.value, '95535');
  } finally {
    globalThis.fetch = origFetch;
    if (prevDash !== undefined) process.env.DASHSCOPE_API_KEY = prevDash;
    else delete process.env.DASHSCOPE_API_KEY;
    if (prevZhipu !== undefined) process.env.ZHIPU_API_KEY = prevZhipu;
    else delete process.env.ZHIPU_API_KEY;
  }
});
