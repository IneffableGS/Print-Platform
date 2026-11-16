import React, { useState } from 'react';
import { BatchTestCase } from '../types/contract';
import { parseInsuranceXml } from '../utils/diffEngine';
import {
  FileCheck,
  AlertTriangle,
  Play,
  CheckCircle,
  XCircle,
  RefreshCw,
  Download,
  Upload,
  BarChart3,
  SlidersHorizontal,
  Sparkles
} from 'lucide-react';

const INITIAL_BATCH_CASES: BatchTestCase[] = [
  {
    id: 'CASE-001',
    policyNo: '2026155082668088',
    productName: '喜临门养老年金保险 (趸交)',
    branchName: '赤峰中心支公司',
    applicant: '付付',
    insured: '付付',
    premium: '100,000.00',
    channel: '银行代理',
    status: 'FAIL',
    blockerCount: 3,
    majorCount: 3,
    minorCount: 2,
    topDiffs: ['保单号尾数错为000', '交费期间显示为破折号', '现金价值第6年归零'],
  },
  {
    id: 'CASE-002',
    policyNo: '2026155082668102',
    productName: '金管家终身寿险 (5年交)',
    branchName: '呼和浩特分公司',
    applicant: '张强',
    insured: '张子豪',
    premium: '20,000.00',
    channel: '个人营销',
    status: 'FAIL',
    blockerCount: 2,
    majorCount: 2,
    minorCount: 1,
    topDiffs: ['保单号末尾截断', '业务员编码缺失'],
  },
  {
    id: 'CASE-003',
    policyNo: '2026155082668155',
    productName: '华夏福多倍版重疾险 (20年交)',
    branchName: '包头中心支公司',
    applicant: '刘芳',
    insured: '刘芳',
    premium: '8,500.00',
    channel: '互联网中心',
    status: 'FAIL',
    blockerCount: 3,
    majorCount: 2,
    minorCount: 2,
    topDiffs: ['保单号不一致', '首期保费无大写', '身份证有效期未转长期'],
  },
  {
    id: 'CASE-004',
    policyNo: '2026155082668201',
    productName: '传家宝终身年金保险 (趸交)',
    branchName: '通辽中心支公司',
    applicant: '王海',
    insured: '王天',
    premium: '500,000.00',
    channel: '高净值财富中心',
    status: 'FAIL',
    blockerCount: 3,
    majorCount: 3,
    minorCount: 1,
    topDiffs: ['保单号不一致', '现金价值分页清零', '回执单印刷号错误'],
  },
  {
    id: 'CASE-005',
    policyNo: '2026155082668288',
    productName: '守护神意外伤害综合险',
    branchName: '鄂尔多斯支公司',
    applicant: '赵敏',
    insured: '赵敏',
    premium: '650.00',
    channel: '经代渠道',
    status: 'FAIL',
    blockerCount: 1,
    majorCount: 2,
    minorCount: 0,
    topDiffs: ['保单号末位错误', '工号截断'],
  },
  {
    id: 'CASE-006',
    policyNo: '2026155082668310',
    productName: '喜临门养老年金保险 (10年交)',
    branchName: '呼伦贝尔支公司',
    applicant: '陈建国',
    insured: '陈建国',
    premium: '30,000.00',
    channel: '银行代理',
    status: 'FAIL',
    blockerCount: 3,
    majorCount: 3,
    minorCount: 2,
    topDiffs: ['交费期间错误', '保单号不符', '现金价值第6年断层'],
  },
];

export const BatchSimulator: React.FC = () => {
  const [testCases, setTestCases] = useState<BatchTestCase[]>(INITIAL_BATCH_CASES);
  const [isPatchApplied, setIsPatchApplied] = useState<boolean>(false);
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);

  const handleApplyPatch = () => {
    setIsRunning(true);
    setTimeout(() => {
      setIsPatchApplied(true);
      setTestCases((prev) =>
        prev.map((item) => ({
          ...item,
          status: 'PASS',
          blockerCount: 0,
          majorCount: 0,
          minorCount: 0,
          topDiffs: ['全部字段比对完全一致 (0 差异)'],
        }))
      );
      setIsRunning(false);
    }, 800);
  };

  const handleReset = () => {
    setIsPatchApplied(false);
    setTestCases(INITIAL_BATCH_CASES);
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const text = await file.text();
    if (!/<\s*(DATASET|LCCont|CONTROL)\b/i.test(text)) {
      setUploadStatus(
        `「${file.name}」不像承保 XML（未找到 DATASET / LCCont）。它不会进入本页场景，也不会进入三方比对。`
      );
      return;
    }
    const parsed = parseInsuranceXml(text);
    setUploadStatus(
      `已识别「${file.name}」：保单号 ${parsed.lcCont.contNo}，险种 ${parsed.lcPol.riskName}。这只确认文件能被规则引擎读取。下方表格仍是预置演练，请回到「视觉双屏」做真实比对。`
    );
  };

  const passCount = testCases.filter((c) => c.status === 'PASS').length;
  const passRate = Math.round((passCount / testCases.length) * 100);

  return (
    <div className="space-y-6">
      <div
        role="note"
        className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950"
      >
        <p className="font-bold">这是历史缺陷场景演练，不是正在执行的回归任务。</p>
        <p className="mt-1 text-amber-900">
          表格里的 6 份保单是预置的典型缺陷，用来向业务和厂商说明「补丁前 / 补丁后」的预期变化。它不读取当前工作台里的 XML 或 PDF，也不连接打印平台。真实比对请使用「视觉双屏」并保存验证记录。
        </p>
      </div>
      <div className="bg-white p-5 rounded-lg border border-blue-200 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base sm:text-lg font-bold text-slate-900 flex items-center gap-2">
              <BarChart3 className="w-5 h-5 text-blue-600" />
              <span>多险种缺陷场景演练</span>
            </h2>
            <p className="text-xs text-slate-500 mt-1">
              覆盖年金、终身寿、重疾、意外，以及银保、个险、互联网渠道上反复出现的保单号、交费期间和现金价值问题。
            </p>
          </div>

          {/* Action buttons */}
          <div className="flex items-center gap-2">
            {!isPatchApplied ? (
              <button
                onClick={handleApplyPatch}
                disabled={isRunning}
                className="flex items-center gap-1.5 px-3.5 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-md text-xs font-bold shadow-sm transition-colors"
              >
                {isRunning ? (
                  <RefreshCw className="w-4 h-4 animate-spin" />
                ) : (
                  <Sparkles className="w-4 h-4" />
                )}
                <span>演练：查看补丁生效后的预期结果</span>
              </button>
            ) : (
              <button
                onClick={handleReset}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-md text-xs font-medium transition-colors"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>回到补丁前的缺陷场景</span>
              </button>
            )}

            <label className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 rounded-md text-xs font-medium border border-blue-200 cursor-pointer transition-colors">
              <Upload className="w-3.5 h-3.5" />
              <span>试解析一份承保 XML</span>
              <input
                type="file"
                accept=".xml"
                onChange={handleFileUpload}
                className="hidden"
              />
            </label>
          </div>
        </div>

        {uploadStatus && (
          <div className="px-3 py-2 bg-slate-50 border border-slate-200 rounded text-xs text-slate-800">
            {uploadStatus}
          </div>
        )}

        {/* KPI Stats */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2">
          <div className="bg-blue-50/60 p-3 rounded-lg border border-blue-200 text-center">
            <span className="text-[11px] text-slate-500 block">测试样本保单总数</span>
            <span className="text-xl font-black text-blue-900 block mt-1">
              {testCases.length} 份
            </span>
          </div>

          <div className="bg-blue-50/60 p-3 rounded-lg border border-blue-200 text-center">
            <span className="text-[11px] text-slate-500 block">新旧内容一致率</span>
            <span
              className={`text-xl font-black block mt-1 ${
                passRate === 100 ? 'text-emerald-600' : 'text-rose-600'
              }`}
            >
              {passRate}%
            </span>
          </div>

          <div className="bg-blue-50/60 p-3 rounded-lg border border-blue-200 text-center">
            <span className="text-[11px] text-slate-500 block">当前状态判定</span>
            <span
              className={`text-xs font-bold inline-block px-2 py-0.5 rounded mt-2 uppercase ${
                passRate === 100
                  ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                  : 'bg-rose-100 text-rose-800 border border-rose-300'
              }`}
            >
              {passRate === 100 ? '演练通过' : '演练中仍有阻断'}
            </span>
          </div>

          <div className="bg-blue-50/60 p-3 rounded-lg border border-blue-200 text-center">
            <span className="text-[11px] text-slate-500 block">模板补丁状态</span>
            <span className="text-xs font-bold text-blue-900 block mt-2">
              {isPatchApplied ? '✅ 已注入 VTS 补丁' : '⚠️ 原生未修复版 (V2)'}
            </span>
          </div>
        </div>
      </div>

      {/* Batch Test Case Table */}
      <div className="bg-white rounded-lg border border-blue-200 shadow-sm overflow-hidden">
        <div className="px-4 py-3 bg-blue-700 text-white flex items-center justify-between text-xs font-bold">
          <span>批量保单对账样本列表</span>
          <span className="text-blue-100 font-normal">
            涵盖：年金险、寿险、重疾险、意外险 | 银行代理、个人营销、互联网
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-slate-100 border-b border-slate-200 text-slate-600 text-[11px]">
                <th className="py-2.5 px-3">用例编号</th>
                <th className="py-2.5 px-3">保单号</th>
                <th className="py-2.5 px-3">险种及交费期</th>
                <th className="py-2.5 px-3">投保人 / 被保人</th>
                <th className="py-2.5 px-3">所属机构 / 渠道</th>
                <th className="py-2.5 px-3 text-right">保费 (元)</th>
                <th className="py-2.5 px-3 text-center">比对结论</th>
                <th className="py-2.5 px-3">主要差异项</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {testCases.map((tc) => (
                <tr key={tc.id} className="hover:bg-slate-50">
                  <td className="py-2.5 px-3 font-mono text-slate-600 font-medium">
                    {tc.id}
                  </td>
                  <td className="py-2.5 px-3 font-mono font-bold text-slate-900">
                    {tc.policyNo}
                  </td>
                  <td className="py-2.5 px-3 font-medium text-slate-800">
                    {tc.productName}
                  </td>
                  <td className="py-2.5 px-3 text-slate-700">
                    {tc.applicant} / {tc.insured}
                  </td>
                  <td className="py-2.5 px-3 text-slate-600">
                    {tc.branchName} · {tc.channel}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono font-bold text-slate-900">
                    {tc.premium}
                  </td>
                  <td className="py-2.5 px-3 text-center">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold ${
                        tc.status === 'PASS'
                          ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                          : 'bg-rose-100 text-rose-800 border border-rose-300'
                      }`}
                    >
                      {tc.status === 'PASS' ? (
                        <>
                          <CheckCircle className="w-3 h-3 text-emerald-600" />
                          <span>PASS (0差异)</span>
                        </>
                      ) : (
                        <>
                          <XCircle className="w-3 h-3 text-rose-600" />
                          <span>FAIL ({tc.blockerCount}阻断)</span>
                        </>
                      )}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-[11px] text-slate-600">
                    <div className="flex flex-wrap gap-1">
                      {tc.topDiffs.map((diffStr, i) => (
                        <span
                          key={i}
                          className={`px-1.5 py-0.2 rounded text-[10px] ${
                            tc.status === 'PASS'
                              ? 'bg-emerald-50 text-emerald-700'
                              : 'bg-rose-50 text-rose-700 border border-rose-200'
                          }`}
                        >
                          {diffStr}
                        </span>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
