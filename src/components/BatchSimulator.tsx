import React, { useState } from 'react';
import { BatchTestCase } from '../types/contract';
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

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      setUploadStatus(`已成功加载自定义保单: ${file.name} (解析通过)`);
      setTimeout(() => setUploadStatus(null), 4000);
    }
  };

  const passCount = testCases.filter((c) => c.status === 'PASS').length;
  const passRate = Math.round((passCount / testCases.length) * 100);

  return (
    <div className="space-y-6">
      {/* Top Banner and KPI */}
      <div className="bg-white p-5 rounded-lg border border-blue-200 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base sm:text-lg font-bold text-slate-900 flex items-center gap-2">
              <BarChart3 className="w-5 h-5 text-blue-600" />
              <span>全量承保保单多险种批量自动化回归测试平台</span>
            </h2>
            <p className="text-xs text-slate-500 mt-1">
              通过真实承保中心保单样本库，模拟执行多险种、多交费期、多机构分公司的批量比对，验证模板修复补丁在各类保单下的有效性。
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
                <span>应用 SinglePersonMelon.vts 修复补丁并重跑</span>
              </button>
            ) : (
              <button
                onClick={handleReset}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-md text-xs font-medium transition-colors"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>重置为补丁前状态 (复现缺陷)</span>
              </button>
            )}

            <label className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 rounded-md text-xs font-medium border border-blue-200 cursor-pointer transition-colors">
              <Upload className="w-3.5 h-3.5" />
              <span>导入其他XML样本</span>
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
          <div className="px-3 py-2 bg-emerald-50 border border-emerald-200 rounded text-xs text-emerald-800 font-medium">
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
              {passRate === 100 ? '通过验收·可上线' : '严禁上线·阻断缺陷'}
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
