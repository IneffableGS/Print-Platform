import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createVerificationRecord,
  deleteVerificationRecord,
  getVerificationRecordById,
  listVerificationRecords,
  updateVerificationRecord,
} from './verificationRecordsStore.ts';

test('verificationRecordsStore supports full CRUD lifecycle and filters', async () => {
  const created = await createVerificationRecord({
    policyNo: 'UNITTEST_POL_20261112',
    prtNo: 'PRT_UNIT_001',
    productName: '瑞众聚宝盆（鑫瑞版）终身寿险',
    applicantName: '测试投保人',
    mode: 'OLD_PDF_ONLY',
    xmlFileName: 'sample.xml',
    oldPdfFileName: 'old.pdf',
    oldPdfPageCount: 46,
    newPdfFileName: '',
    newPdfPageCount: 0,
    verdict: 'PENDING_RETEST',
    reviewer: '单元测试员',
    notes: '单边预核对测试记录',
    stats: {
      totalChecks: 13,
      matchedCount: 13,
      diffCount: 0,
      blockerCount: 0,
      majorCount: 0,
      minorCount: 0,
      recognizedPages: 30,
      totalPages: 46,
    },
    visionModelsUsed: ['智谱 AI · GLM-4V-Plus (glm-4v-plus)'],
    checksSnapshot: [
      {
        fieldKey: 'PayYears',
        fieldLabel: '交费期间',
        xmlValue: '5年',
        oldPdfValue: '5年',
        newPdfValue: '',
        status: 'OLD_MATCH_XML_ONLY',
        note: '旧平台PDF与承保XML核对一致（新平台PDF未上传，尚不能判定三方一致）',
      },
    ],
    topDiffsSummary: [],
  });

  try {
    assert.ok(created.id.startsWith('VR-'));

    const fetched = await getVerificationRecordById(created.id);
    assert.equal(fetched?.policyNo, 'UNITTEST_POL_20261112');
    assert.equal(fetched?.checksSnapshot[0]?.status, 'OLD_MATCH_XML_ONLY');

    const queried = await listVerificationRecords({
      verdict: 'PENDING_RETEST',
      q: 'UNITTEST_POL_20261112',
    });
    assert.ok(queried.some((r) => r.id === created.id));

    const updated = await updateVerificationRecord(created.id, {
      verdict: 'PASS',
      notes: '双侧复测通过',
    });
    assert.equal(updated?.verdict, 'PASS');
    assert.equal(updated?.notes, '双侧复测通过');
  } finally {
    const deleted = await deleteVerificationRecord(created.id);
    assert.equal(deleted, true);
    const afterDelete = await getVerificationRecordById(created.id);
    assert.equal(afterDelete, null);
  }
});
