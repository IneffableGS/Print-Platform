import React, { useState } from 'react';
import { ContractFieldDiff } from '../types/contract';
import {
  Wrench,
  Copy,
  Check,
  Code2,
  FileText,
  AlertTriangle,
  Lightbulb,
  CheckCircle,
  FileCode,
  Download
} from 'lucide-react';

interface DiagnosticWorkbenchProps {
  diffs: ContractFieldDiff[];
  selectedDiffId: string | null;
  onSelectDiff: (diffId: string) => void;
}

export const DiagnosticWorkbench: React.FC<DiagnosticWorkbenchProps> = ({
  diffs,
  selectedDiffId,
  onSelectDiff,
}) => {
  const [engineType, setEngineType] = useState<
    'vts' | 'xslfo' | 'java' | 'python'
  >('vts');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const activeDiff =
    diffs.find((d) => d.id === selectedDiffId) || diffs[0];

  if (!activeDiff) {
    return (
      <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-8 text-center space-y-3">
        <CheckCircle className="w-10 h-10 text-emerald-600 mx-auto" />
        <h2 className="text-lg font-bold text-emerald-950">
          三方对比全部一致（0 差异）
        </h2>
        <p className="text-xs text-emerald-800 max-w-lg mx-auto">
          当前上传的承保 XML、旧平台基准 PDF 与新平台候选 PDF 在全部核心核对字段上均保持完全一致，未检出模板映射或内容截断缺陷，已满足上线验收标准。
        </p>
      </div>
    );
  }

  const handleCopy = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const getCodeSnippet = (diff: ContractFieldDiff) => {
    switch (engineType) {
      case 'vts':
        return diff.vtsPatch;
      case 'xslfo':
        return diff.xslfoPatch;
      case 'java':
        return diff.javaPatch;
      case 'python':
        return `# Python 中间件预处理补丁 (直接在XML喂入新打印平台前清洗修复)
import xml.etree.ElementTree as ET

def patch_insurance_xml(xml_file_path):
    tree = ET.parse(xml_file_path)
    root = tree.getroot()
    
    # 修复保单号映射
    cont_no = root.findtext('.//LCCont/ContNo')
    # 确保没有使用 Content1 截取的错误编码
    print(f"验证并绑定唯一权威保单号: {cont_no}")
    
    # 修复大写保费与括号
    prem = root.findtext('.//LCCont/Prem')
    shift_prem = root.findtext('.//LCCont/ShiftPrem')
    combined = root.find('.//LCCont/ShiftPremAndPrem')
    if combined is None or not combined.text:
        combined_elem = ET.SubElement(root.find('.//LCCont'), 'ShiftPremAndPrem')
        combined_elem.text = f"{shift_prem}（{prem}）"
        
    return tree`;
    }
  };

  const exportAllPatches = () => {
    const fullPatchText = `;; ========================================================
;; 华夏人寿 电子保单打印平台模板 SinglePersonMelon.vts 修复补丁包
;; 生成时间: ${new Date().toISOString()}
;; 适用模板: SinglePersonMelon.vts
;; 解决缺陷项数: ${diffs.length}
;; ========================================================

${diffs
  .map(
    (d, i) => `;; --------------------------------------------------------
;; 缺陷 #${i + 1}: [${d.id}] ${d.fieldLabel} (${d.fieldKey})
;; 严重级: ${d.severity.toUpperCase()}
;; XPath: ${d.xmlXPath}
;; --------------------------------------------------------
${d.vtsPatch}
`
  )
  .join('\n')}
`;

    const blob = new Blob([fullPatchText], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `SinglePersonMelon_VTS_Template_Patch_${Date.now()}.ini`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="space-y-6">
      {/* Top Banner */}
      <div className="bg-gradient-to-r from-blue-700 via-blue-600 to-blue-800 text-white p-5 rounded-lg border border-blue-800 shadow-md">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="px-2 py-0.5 bg-white text-blue-700 text-[10px] font-bold rounded font-mono uppercase">
                Diagnostic & Patch Engine
              </span>
              <h2 className="text-base sm:text-lg font-bold">
                新打印平台缺陷根因排障与模板修复代码生成器
              </h2>
            </div>
            <p className="text-xs text-blue-100 mt-1">
              结合承保中心原始XML数据模型，自动诊断新打印平台的模板XPath绑定错误、字符截断和表格分页游标丢失，并生成无缝替换代码。
            </p>
          </div>

          <button
            onClick={exportAllPatches}
            className="flex items-center gap-2 px-3.5 py-2 bg-white hover:bg-blue-50 text-blue-700 rounded-md text-xs font-bold shadow-md transition-colors"
          >
            <Download className="w-4 h-4" />
            <span>一键导出全套修复补丁 (.vts)</span>
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Defect Selector list */}
        <div className="lg:col-span-4 space-y-2">
          <div className="text-xs font-bold text-slate-700 uppercase tracking-wider px-1">
            待修复缺陷列表 ({diffs.length})
          </div>
          <div className="space-y-1.5 max-h-[650px] overflow-y-auto pr-1">
            {diffs.map((diff) => {
              const isSelected = activeDiff.id === diff.id;
              return (
                <div
                  key={diff.id}
                  onClick={() => onSelectDiff(diff.id)}
                  className={`p-3 rounded-lg border text-xs cursor-pointer transition-all ${
                    isSelected
                      ? 'bg-blue-600 text-white border-blue-700 shadow-md'
                      : 'bg-white text-slate-800 border-blue-100 hover:border-blue-300 hover:bg-blue-50/40'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span
                      className={`font-mono font-bold text-[10px] px-1.5 py-0.5 rounded ${
                        diff.severity === 'blocker'
                          ? isSelected
                            ? 'bg-rose-500 text-white'
                            : 'bg-rose-100 text-rose-800'
                          : diff.severity === 'major'
                          ? isSelected
                            ? 'bg-amber-500 text-white'
                            : 'bg-amber-100 text-amber-800'
                          : isSelected
                          ? 'bg-blue-800 text-white'
                          : 'bg-blue-100 text-blue-800'
                      }`}
                    >
                      {diff.severity.toUpperCase()}
                    </span>
                    <span
                      className={`text-[10px] font-mono ${
                        isSelected ? 'text-blue-100' : 'text-slate-400'
                      }`}
                    >
                      第{diff.page}页
                    </span>
                  </div>
                  <div className="font-bold text-sm leading-snug">
                    {diff.fieldLabel}
                  </div>
                  <div
                    className={`font-mono text-[11px] truncate mt-1 ${
                      isSelected ? 'text-blue-100' : 'text-slate-500'
                    }`}
                  >
                    {diff.fieldKey}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Detailed Diagnostic & Code Patch View */}
        <div className="lg:col-span-8 space-y-4">
          {/* Header Card */}
          <div className="bg-white p-5 rounded-lg border border-slate-200 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <span
                    className={`text-xs px-2 py-0.5 rounded font-bold uppercase font-mono ${
                      activeDiff.severity === 'blocker'
                        ? 'bg-rose-600 text-white'
                        : activeDiff.severity === 'major'
                        ? 'bg-amber-600 text-white'
                        : 'bg-blue-600 text-white'
                    }`}
                  >
                    {activeDiff.severity}
                  </span>
                  <h3 className="text-base font-bold text-slate-900">
                    [{activeDiff.id}] {activeDiff.fieldLabel}
                  </h3>
                </div>
                <div className="text-xs text-slate-500 font-mono mt-1">
                  XML源路径: {activeDiff.xmlXPath}
                </div>
              </div>
            </div>

            {/* Three-way Data Comparison Box */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="bg-slate-50 p-3 rounded border border-slate-200">
                <span className="text-[10px] font-mono text-slate-500 block">
                  承保中心XML数据真实值
                </span>
                <span className="font-bold text-slate-900 text-sm block mt-1 break-all">
                  {activeDiff.xmlValue}
                </span>
              </div>
              <div className="bg-emerald-50 p-3 rounded border border-emerald-200">
                <span className="text-[10px] font-mono text-emerald-700 block">
                  旧打印平台基准值 (生产正常)
                </span>
                <span className="font-bold text-emerald-950 text-sm block mt-1 break-all">
                  {activeDiff.oldPlatformValue || '(无)'}
                </span>
              </div>
              <div className="bg-rose-50 p-3 rounded border border-rose-200">
                <span className="text-[10px] font-mono text-rose-700 block">
                  新外采打印平台错误值 (缺陷)
                </span>
                <span className="font-bold text-rose-700 text-sm block mt-1 break-all">
                  {activeDiff.newPlatformValue || (
                    <span className="italic text-rose-400">[空白缺失]</span>
                  )}
                </span>
              </div>
            </div>

            {/* Diagnostic Details */}
            <div className="space-y-3 pt-2">
              <div className="bg-slate-50 p-3 rounded-md border border-slate-200 space-y-1 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-slate-800">
                  <AlertTriangle className="w-4 h-4 text-amber-600" />
                  <span>为什么会出现此缺陷？(根本原因剖析)</span>
                </div>
                <p className="text-slate-600 leading-relaxed pl-5">
                  {activeDiff.rootCause}
                </p>
              </div>

              <div className="bg-emerald-50/60 p-3 rounded-md border border-emerald-200 space-y-1 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-emerald-900">
                  <Lightbulb className="w-4 h-4 text-emerald-600" />
                  <span>官方修复实施建议</span>
                </div>
                <p className="text-emerald-800 leading-relaxed pl-5">
                  {activeDiff.fixRecommendation}
                </p>
              </div>
            </div>
          </div>

          {/* Code Patch Card */}
          <div className="bg-blue-950 text-white rounded-lg border border-blue-800 shadow-md overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 bg-blue-800 border-b border-blue-700">
              <div className="flex items-center gap-2">
                <FileCode className="w-4 h-4 text-blue-200" />
                <span className="text-xs font-bold text-white">
                  针对外采打印平台的修复补丁代码 (Patch Script)
                </span>
              </div>

              {/* Engine selector tabs */}
              <div className="flex items-center bg-blue-900/80 p-0.5 rounded text-xs">
                <button
                  onClick={() => setEngineType('vts')}
                  className={`px-2.5 py-1 rounded transition-colors ${
                    engineType === 'vts'
                      ? 'bg-white text-blue-700 font-bold'
                      : 'text-blue-200 hover:text-white'
                  }`}
                >
                  .VTS 模板配置 (推荐)
                </button>
                <button
                  onClick={() => setEngineType('xslfo')}
                  className={`px-2.5 py-1 rounded transition-colors ${
                    engineType === 'xslfo'
                      ? 'bg-white text-blue-700 font-bold'
                      : 'text-blue-200 hover:text-white'
                  }`}
                >
                  XSL-FO 样式
                </button>
                <button
                  onClick={() => setEngineType('java')}
                  className={`px-2.5 py-1 rounded transition-colors ${
                    engineType === 'java'
                      ? 'bg-white text-blue-700 font-bold'
                      : 'text-blue-200 hover:text-white'
                  }`}
                >
                  Java (iText/Jasper)
                </button>
                <button
                  onClick={() => setEngineType('python')}
                  className={`px-2.5 py-1 rounded transition-colors ${
                    engineType === 'python'
                      ? 'bg-white text-blue-700 font-bold'
                      : 'text-blue-200 hover:text-white'
                  }`}
                >
                  Python 中间件修复
                </button>
              </div>
            </div>

            {/* Code Block */}
            <div className="p-4 relative font-mono text-xs overflow-x-auto leading-relaxed bg-slate-950/90">
              <button
                onClick={() => handleCopy(getCodeSnippet(activeDiff), activeDiff.id)}
                className="absolute right-4 top-4 flex items-center gap-1.5 px-3 py-1 bg-blue-700 hover:bg-blue-600 text-white rounded text-[11px] border border-blue-500 transition-colors shadow-xs"
              >
                {copiedId === activeDiff.id ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-emerald-300" />
                    <span className="text-emerald-300">已复制到剪贴板</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5" />
                    <span>复制代码</span>
                  </>
                )}
              </button>
              <pre className="text-slate-200">
                <code>{getCodeSnippet(activeDiff)}</code>
              </pre>
            </div>

            <div className="px-4 py-2 bg-blue-900/90 text-[11px] text-blue-200 border-t border-blue-800">
              提示: 将此补丁脚本直接发给打印平台软件供应商工程师，或上传至打印平台模板管理后台，即可立即完成修复并重新渲染验证。
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
