import 'dotenv/config';
import express from 'express';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer as createViteServer } from 'vite';
import {
  auditPageDiffsWithAi,
  getDomesticVisionHealth,
  recognizeContractPagesBatchWithVision,
  recognizeContractPageWithVision,
  VisionServiceError,
  type RecognizePageInput,
} from './server/domesticVisionOcr.ts';
import {
  createVerificationRecord,
  deleteVerificationRecord,
  getVerificationRecordById,
  listVerificationRecords,
  updateVerificationRecord,
  type CreateVerificationRecordInput,
} from './server/verificationRecordsStore.ts';
import { comparePageElements } from './src/utils/pageElements.ts';
import type {
  PageComparableElements,
  ParsedXmlDataset,
  VerificationVerdict,
} from './src/types/contract.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 3000);
const IS_PROD = process.env.NODE_ENV === 'production';

async function startServer() {
  const app = express();

  // Support up to 25MB payloads for batch rendered PDF page images
  app.use(express.json({ limit: '25mb' }));

  // Health & backend capabilities check (Domestic Vision Failover Chain)
  app.get('/api/health', (_req, res) => {
    const visionHealth = getDomesticVisionHealth();
    res.json({
      ok: true,
      visionConfigured: visionHealth.visionConfigured,
      configuredCount: visionHealth.configuredCount,
      providers: visionHealth.providers,
      batchSupported: true,
      maxBatchPages: 4,
      samplePdfAvailable: fs.existsSync(
        path.join(
          __dirname,
          'public/assets/aistudio/202611120000654091_dc4c682b.pdf'
        )
      ),
    });
  });

  // Built-in real 46-page contract & XML sample metadata
  app.get('/api/sample-contracts', (_req, res) => {
    const pdfPath = path.join(
      __dirname,
      'public/assets/aistudio/202611120000654091_dc4c682b.pdf'
    );
    const xmlPath = path.join(
      __dirname,
      'public/assets/aistudio/2026155082668088___faker_-____2fc388cc.xml'
    );

    res.json({
      realContractPdf: {
        available: fs.existsSync(pdfPath),
        url: '/assets/aistudio/202611120000654091_dc4c682b.pdf',
        fileName: '202611120000654091.pdf',
        fileSize: fs.existsSync(pdfPath) ? fs.statSync(pdfPath).size : 0,
        description:
          '瑞众人寿《瑞众聚宝盆（鑫瑞版）终身寿险》46页真实电子保单合同（含封面/公司简介/扉页印章/保险单/现金价值表/投保单/条款/客服指南图片页/批注栏/须知/封底）',
      },
      sampleXml: {
        available: fs.existsSync(xmlPath),
        url: '/assets/aistudio/2026155082668088___faker_-____2fc388cc.xml',
        fileName: '2026155082668088银保_faker.xml',
        fileSize: fs.existsSync(xmlPath) ? fs.statSync(xmlPath).size : 0,
      },
    });
  });

  // Recognize all text, tables, KV pairs, seals, QR, barcodes, checkboxes on a single PDF page
  app.post('/api/pdf/recognize-page', async (req, res) => {
    try {
      const {
        pageNumber,
        imageBase64,
        mimeType,
        vectorTextHint,
        sectionHint,
      } = req.body as Partial<RecognizePageInput>;

      if (!pageNumber || !imageBase64) {
        res.status(400).json({
          success: false,
          error: '缺少必要参数 pageNumber 或 imageBase64',
        });
        return;
      }

      const result = await recognizeContractPageWithVision({
        pageNumber,
        imageBase64,
        mimeType,
        vectorTextHint,
        sectionHint,
      });

      res.json({
        success: true,
        result,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : '页面视觉识别失败';
      const status = err instanceof VisionServiceError ? err.statusCode : 500;
      res.status(status).json({
        success: false,
        error: msg,
        isQuotaExhausted:
          err instanceof VisionServiceError ? err.isQuotaExhausted : false,
        attempts: err instanceof VisionServiceError ? err.attempts : [],
      });
    }
  });

  // Batch recognize up to 4 PDF pages per Domestic Vision multimodal request with failover
  app.post('/api/pdf/recognize-batch', async (req, res) => {
    try {
      const { pages } = req.body as { pages?: RecognizePageInput[] };
      if (!Array.isArray(pages) || pages.length === 0) {
        res.status(400).json({
          success: false,
          error: '缺少必要参数 pages 列表',
        });
        return;
      }

      const validPages = pages
        .filter((p) => p && p.pageNumber && p.imageBase64)
        .slice(0, 4);
      if (validPages.length === 0) {
        res.status(400).json({
          success: false,
          error: 'pages 列表中无有效页面图像数据',
        });
        return;
      }

      const { results, cachedCount, providerUsed, modelUsed, fallbackTrace } =
        await recognizeContractPagesBatchWithVision(validPages);

      res.json({
        success: true,
        results,
        cachedCount,
        providerUsed,
        modelUsed,
        fallbackTrace,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : '批量页面视觉识别失败';
      const status = err instanceof VisionServiceError ? err.statusCode : 500;
      res.status(status).json({
        success: false,
        error: msg,
        isQuotaExhausted:
          err instanceof VisionServiceError ? err.isQuotaExhausted : false,
        attempts: err instanceof VisionServiceError ? err.attempts : [],
      });
    }
  });

  // Per-page element comparison & optional Domestic AI semantic audit
  app.post('/api/pdf/compare-page', async (req, res) => {
    try {
      const {
        pageNumber,
        oldElements,
        newElements,
        parsedXml,
        xmlSummary,
        useAiAudit,
      } = req.body as {
        pageNumber?: number;
        oldElements?: PageComparableElements;
        newElements?: PageComparableElements;
        parsedXml?: ParsedXmlDataset;
        xmlSummary?: Record<string, string>;
        useAiAudit?: boolean;
      };

      if (!pageNumber) {
        res.status(400).json({
          success: false,
          error: '缺少参数 pageNumber',
        });
        return;
      }

      const comparison = comparePageElements(
        pageNumber,
        oldElements,
        newElements,
        parsedXml
      );

      let aiAudit = null;
      if (useAiAudit && getDomesticVisionHealth().visionConfigured) {
        aiAudit = await auditPageDiffsWithAi(
          pageNumber,
          oldElements,
          newElements,
          xmlSummary
        );
      }

      res.json({
        success: true,
        comparison,
        aiAudit,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : '逐页比对失败';
      const status = err instanceof VisionServiceError ? err.statusCode : 500;
      res.status(status).json({
        success: false,
        error: msg,
      });
    }
  });

  // Verification Records CRUD API (persisted in .data/verification-records.json)
  app.get('/api/verification-records', async (req, res) => {
    try {
      const verdict =
        typeof req.query.verdict === 'string' ? req.query.verdict : undefined;
      const q = typeof req.query.q === 'string' ? req.query.q : undefined;
      const records = await listVerificationRecords({ verdict, q });
      res.json({ success: true, records });
    } catch (err) {
      res.status(500).json({
        success: false,
        error: err instanceof Error ? err.message : '获取对比验证记录失败',
      });
    }
  });

  app.get('/api/verification-records/:id', async (req, res) => {
    try {
      const record = await getVerificationRecordById(req.params.id);
      if (!record) {
        res.status(404).json({ success: false, error: '未找到指定验证记录' });
        return;
      }
      res.json({ success: true, record });
    } catch (err) {
      res.status(500).json({
        success: false,
        error: err instanceof Error ? err.message : '查询验证记录失败',
      });
    }
  });

  app.post('/api/verification-records', async (req, res) => {
    try {
      const payload = req.body as Partial<CreateVerificationRecordInput>;
      if (!payload || !payload.policyNo || !payload.verdict || !payload.mode) {
        res.status(400).json({
          success: false,
          error: '缺少必要字段 policyNo、verdict 或 mode',
        });
        return;
      }

      const record = await createVerificationRecord({
        policyNo: String(payload.policyNo),
        prtNo: String(payload.prtNo || ''),
        productName: String(payload.productName || ''),
        applicantName: String(payload.applicantName || ''),
        mode: payload.mode,
        xmlFileName: String(payload.xmlFileName || ''),
        oldPdfFileName: String(payload.oldPdfFileName || ''),
        oldPdfPageCount: Number(payload.oldPdfPageCount || 0),
        newPdfFileName: String(payload.newPdfFileName || ''),
        newPdfPageCount: Number(payload.newPdfPageCount || 0),
        verdict: payload.verdict,
        reviewer: String(payload.reviewer || '质检工程师'),
        notes: String(payload.notes || ''),
        stats: payload.stats || {
          totalChecks: 0,
          matchedCount: 0,
          diffCount: 0,
          blockerCount: 0,
          majorCount: 0,
          minorCount: 0,
          recognizedPages: 0,
          totalPages: 0,
        },
        visionModelsUsed: Array.isArray(payload.visionModelsUsed)
          ? payload.visionModelsUsed
          : [],
        checksSnapshot: Array.isArray(payload.checksSnapshot)
          ? payload.checksSnapshot
          : [],
        topDiffsSummary: Array.isArray(payload.topDiffsSummary)
          ? payload.topDiffsSummary
          : [],
      });

      res.status(201).json({ success: true, record });
    } catch (err) {
      res.status(500).json({
        success: false,
        error: err instanceof Error ? err.message : '保存对比验证记录失败',
      });
    }
  });

  app.patch('/api/verification-records/:id', async (req, res) => {
    try {
      const { verdict, reviewer, notes } = req.body as {
        verdict?: VerificationVerdict;
        reviewer?: string;
        notes?: string;
      };
      const updated = await updateVerificationRecord(req.params.id, {
        verdict,
        reviewer,
        notes,
      });
      if (!updated) {
        res.status(404).json({ success: false, error: '未找到指定验证记录' });
        return;
      }
      res.json({ success: true, record: updated });
    } catch (err) {
      res.status(500).json({
        success: false,
        error: err instanceof Error ? err.message : '更新验证记录失败',
      });
    }
  });

  app.delete('/api/verification-records/:id', async (req, res) => {
    try {
      const ok = await deleteVerificationRecord(req.params.id);
      if (!ok) {
        res.status(404).json({ success: false, error: '未找到指定验证记录' });
        return;
      }
      res.json({ success: true });
    } catch (err) {
      res.status(500).json({
        success: false,
        error: err instanceof Error ? err.message : '删除验证记录失败',
      });
    }
  });

  if (!IS_PROD) {
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        allowedHosts: true,
      },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.join(__dirname, 'dist');
    app.use(express.static(distDir));
    app.use('/pdfjs', express.static(path.join(__dirname, 'public/pdfjs')));
    app.use('/assets', express.static(path.join(__dirname, 'public/assets')));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(
      `[Insurance Contract Diff Server] running at http://0.0.0.0:${PORT} (${
        IS_PROD ? 'production' : 'development'
      })`
    );
  });
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
