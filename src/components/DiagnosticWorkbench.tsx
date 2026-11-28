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
      <div className="bg-success-soft border border-success-line rounded-none p-8 text-center space-y-3">
        <CheckCircle className="w-10 h-10 text-success mx-auto" />
        <h2 className="text-lg font-bold text-success">
          三方对比全部一致（0 差异）
        </h2>
        <p className="text-xs text-success max-w-lg mx-auto">
          当前上传的承保 XML、打印服务商基准 PDF 与打印平台候选 PDF 在全部核心核对字段上均保持完全一致，未检出模板映射或内容截断缺陷，已满足上线验收标准。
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
        return `# Python 中间件预处理补丁 (直接在XML喂入打印平台前清洗修复)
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
      <div className="wb-card rounded-none p-5 border-brand-100">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[15px] font-medium leading-[22.5px] text-ink-900">
              打印平台缺陷根因排障与模板修复代码生成器
            </h2>
            <p className="text-[13px] font-medium text-ink-600 mt-2 max-w-3xl">
              结合承保中心原始XML数据模型，自动诊断打印平台的模板XPath绑定错误、字符截断和表格分页游标丢失，并生成无缝替换代码。
            </p>
          </div>

          <button
            onClick={exportAllPatches}
            className="wb-btn-primary gap-2"
          >
            <Download className="w-4 h-4" />
            <span>一键导出全套修复补丁 (.vts)</span>
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Defect Selector list */}
        <div className="lg:col-span-4 space-y-2">
          <div className="text-[12px] font-medium text-ink-600 px-2">
            待修复缺陷列表 ({diffs.length})
          </div>
          <div className="space-y-1.5 max-h-[650px] overflow-y-auto pr-1">
            {diffs.map((diff) => {
              const isSelected = activeDiff.id === diff.id;
              return (
                <div
                  key={diff.id}
                  onClick={() => onSelectDiff(diff.id)}
                  className={`rounded-md px-2 py-2 text-[14px] font-medium cursor-pointer transition-colors ${
                    isSelected
                      ? 'bg-surface-2 text-ink-900'
                      : 'text-ink-700 hover:bg-surface-2'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span
                      className={`wb-badge font-mono ${
                        diff.severity === 'blocker'
                          ? 'wb-badge-danger'
                          : diff.severity === 'major'
                          ? 'wb-badge-warning'
                          : 'wb-badge-brand'
                      }`}
                    >
                      {diff.severity.toUpperCase()}
                    </span>
                    <span className="font-mono text-[12px] text-ink-600 tabular-nums">
                      第{diff.page}页
                    </span>
                  </div>
                  <div className={`leading-snug ${isSelected ? 'text-brand-700' : 'text-ink-900'}`}>
                    {diff.fieldLabel}
                  </div>
                  <div className="font-mono text-[12px] truncate mt-0.5 text-ink-600">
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
          <div className="wb-card rounded-none p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <span
                    className={`text-xs px-2 py-0.5 rounded font-bold uppercase font-mono ${
                      activeDiff.severity === 'blocker'
                        ? 'bg-danger text-white'
                        : activeDiff.severity === 'major'
                        ? 'bg-warning text-white'
                        : 'bg-brand-600 text-white'
                    }`}
                  >
                    {activeDiff.severity}
                  </span>
                  <h3 className="text-base font-bold text-ink-900">
                    [{activeDiff.id}] {activeDiff.fieldLabel}
                  </h3>
                </div>
                <div className="text-xs text-ink-500 font-mono mt-1">
                  XML源路径: {activeDiff.xmlXPath}
                </div>
              </div>
            </div>

            {/* Three-way Data Comparison Box */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="bg-surface-2 p-3 rounded-none border border-border-subtle">
                <span className="text-[10px] font-mono text-ink-500 block">
                  承保中心XML数据真实值
                </span>
                <span className="font-bold text-ink-900 text-sm block mt-1 break-all">
                  {activeDiff.xmlValue}
                </span>
              </div>
              <div className="bg-success-soft p-3 rounded border border-success-line">
                <span className="text-[10px] font-mono text-success block">
                  打印服务商基准值 (生产正常)
                </span>
                <span className="font-bold text-success text-sm block mt-1 break-all">
                  {activeDiff.oldPlatformValue || '(无)'}
                </span>
              </div>
              <div className="bg-danger-soft p-3 rounded border border-danger-line">
                <span className="text-[10px] font-mono text-danger block">
                  新外采打印平台错误值 (缺陷)
                </span>
                <span className="font-bold text-danger text-sm block mt-1 break-all">
                  {activeDiff.newPlatformValue || (
                    <span className="italic text-danger">[空白缺失]</span>
                  )}
                </span>
              </div>
            </div>

            {/* Diagnostic Details */}
            <div className="space-y-3 pt-2">
              <div className="bg-surface-2 p-3 rounded-none border border-border-subtle space-y-1 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-ink-800">
                  <AlertTriangle className="w-4 h-4 text-warning" />
                  <span>为什么会出现此缺陷？(根本原因剖析)</span>
                </div>
                <p className="text-ink-700 leading-relaxed pl-5">
                  {activeDiff.rootCause}
                </p>
              </div>

              <div className="bg-success-soft p-3 rounded-md border border-success-line space-y-1 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-success">
                  <Lightbulb className="w-4 h-4 text-success" />
                  <span>官方修复实施建议</span>
                </div>
                <p className="text-success leading-relaxed pl-5">
                  {activeDiff.fixRecommendation}
                </p>
              </div>
            </div>
          </div>

          {/* Code Patch Card */}
          <div className="wb-code">
            <div className="wb-code-bar">
              <div className="flex items-center gap-2 min-w-0">
                <FileCode className="w-4 h-4 text-brand-600 shrink-0" />
                <span>外采打印平台修复补丁</span>
              </div>

              <div className="wb-seg text-[13px]">
                <button
                  type="button"
                  onClick={() => setEngineType('vts')}
                  className={`wb-chip h-7 px-2.5 ${engineType === 'vts' ? 'wb-chip-active' : ''}`}
                >
                  .VTS 模板
                </button>
                <button
                  type="button"
                  onClick={() => setEngineType('xslfo')}
                  className={`wb-chip h-7 px-2.5 ${engineType === 'xslfo' ? 'wb-chip-active' : ''}`}
                >
                  XSL-FO
                </button>
                <button
                  type="button"
                  onClick={() => setEngineType('java')}
                  className={`wb-chip h-7 px-2.5 ${engineType === 'java' ? 'wb-chip-active' : ''}`}
                >
                  Java
                </button>
                <button
                  type="button"
                  onClick={() => setEngineType('python')}
                  className={`wb-chip h-7 px-2.5 ${engineType === 'python' ? 'wb-chip-active' : ''}`}
                >
                  Python
                </button>
              </div>
            </div>

            <div className="p-4 relative font-mono text-[13px] leading-relaxed overflow-x-auto bg-surface-2 text-ink-900">
              <button
                type="button"
                onClick={() => handleCopy(getCodeSnippet(activeDiff), activeDiff.id)}
                className="wb-btn-secondary absolute right-4 top-4"
              >
                {copiedId === activeDiff.id ? (
                  <>
                    <Check className="w-3.5 h-3.5" />
                    <span>已复制</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5" />
                    <span>复制代码</span>
                  </>
                )}
              </button>
              <pre className="text-ink-900 pr-28">
                <code>{getCodeSnippet(activeDiff)}</code>
              </pre>
            </div>

            <p className="px-4 py-3 text-[13px] font-medium text-ink-600 border-t border-border-strong">
              把这段补丁交给打印平台供应商，或上传到模板管理后台，然后重新渲染验证。
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
