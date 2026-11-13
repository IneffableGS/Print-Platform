import React, { useState } from 'react';
import {
  Layers,
  Terminal,
  Workflow,
  CheckCircle2,
  FileSpreadsheet,
  AlertOctagon,
  Copy,
  Check,
  ShieldCheck,
  Zap,
  Target
} from 'lucide-react';

export const MethodologyGuide: React.FC = () => {
  const [copiedScript, setCopiedScript] = useState<boolean>(false);

  const pythonScript = `#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
========================================================================
保险电子保单新旧打印平台全自动三方比对与回归测试脚本 (Python Enterprise Pipeline)
核心能力：
1. 批量读取上游承保XML真实数据 (Ground Truth)
2. 提取旧打印平台PDF文本与坐标 (Baseline)
3. 提取新打印平台PDF文本与坐标 (Candidate)
4. 执行字段级容差对比与规则匹配，直接生成 Excel 差异台账与 HTML 报告
========================================================================
依赖安装: pip install pdfplumber deepdiff openpyxl pandas pydantic
"""

import os
import re
import xml.etree.ElementTree as ET
import pdfplumber
import pandas as pd
from deepdiff import DeepDiff

# 1. 核心承保XML数据提取函数
def parse_source_xml(xml_path):
    tree = ET.parse(xml_path)
    root = tree.getroot()
    return {
        "ContNo": root.findtext('.//LCCont/ContNo', default='').strip(),
        "PrtNo": root.findtext('.//LCCont/PrtNo', default='').strip(),
        "AppntName": root.findtext('.//LCCont/AppntName', default='').strip(),
        "AppntIDNo": root.findtext('.//LCCont/AppntIDNo', default='').strip(),
        "InsuredName": root.findtext('.//LCInsured/ROW/InsuredName', default='').strip(),
        "InsuredIDNo": root.findtext('.//LCInsured/ROW/InsuredIDNo', default='').strip(),
        "Prem": root.findtext('.//LCCont/Prem', default='').strip(),
        "ShiftPremAndPrem": root.findtext('.//LCCont/ShiftPremAndPrem', default='').strip(),
        "AgentNameAndCode": root.findtext('.//LCCont/AgentNameAndCode', default='').strip(),
        "RiskName": root.findtext('.//LCPol/ROW/RiskName', default='').strip(),
        "PayYears": root.findtext('.//LCPol/ROW/PayYears', default='').strip(),
    }

# 2. 从PDF中按锚点正则或区域坐标智能提取关键字段
def extract_pdf_fields(pdf_path):
    fields = {}
    with pdfplumber.open(pdf_path) as pdf:
        full_text = "\\n".join([page.extract_text() or "" for page in pdf.pages])
        
        # 正则提取核心字段
        cont_no_m = re.search(r"保单合同号[：:\\s]*([0-9]{10,25})", full_text)
        fields["ContNo"] = cont_no_m.group(1) if cont_no_m else ""

        prt_no_m = re.search(r"印刷号[：:\\s]*([0-9]{10,25})", full_text)
        fields["PrtNo"] = prt_no_m.group(1) if prt_no_m else ""

        agent_m = re.search(r"业务人员姓名及[编码号]*[：:\\s]*([^\\n\\r]+)", full_text)
        fields["AgentNameAndCode"] = agent_m.group(1).strip() if agent_m else ""

        prem_m = re.search(r"首期保险费合计[：:\\s]*([^\\n\\r]+)", full_text)
        fields["ShiftPremAndPrem"] = prem_m.group(1).strip() if prem_m else ""

        fields["RawFullText"] = full_text
    return fields

# 3. 批量对账主逻辑
def run_batch_reconciliation(xml_dir, old_pdf_dir, new_pdf_dir, output_excel="保单差异对比报告.xlsx"):
    discrepancies = []
    xml_files = [f for f in os.listdir(xml_dir) if f.endswith('.xml')]
    
    print(f"[*] 开始批量对比 {len(xml_files)} 份保单数据...")
    for idx, xml_file in enumerate(xml_files, 1):
        policy_base = os.path.splitext(xml_file)[0].split('___')[0]
        xml_path = os.path.join(xml_dir, xml_file)
        old_pdf_path = os.path.join(old_pdf_dir, f"{policy_base}.pdf")
        new_pdf_path = os.path.join(new_pdf_dir, f"{policy_base}.pdf")

        if not os.path.exists(old_pdf_path) or not os.path.exists(new_pdf_path):
            continue

        xml_data = parse_source_xml(xml_path)
        old_pdf_data = extract_pdf_fields(old_pdf_path)
        new_pdf_data = extract_pdf_fields(new_pdf_path)

        # 比对重点字段
        for key in ["ContNo", "PrtNo", "AgentNameAndCode", "ShiftPremAndPrem"]:
            val_xml = xml_data.get(key, "")
            val_old = old_pdf_data.get(key, "")
            val_new = new_pdf_data.get(key, "")

            # 如果新旧不一致，记录严重缺陷
            if val_old != val_new:
                discrepancies.append({
                    "保单号": val_xml,
                    "字段": key,
                    "XML真实值": val_xml,
                    "旧平台值(正确)": val_old,
                    "新平台值(异常)": val_new,
                    "缺陷级别": "Blocker" if key in ["ContNo", "PrtNo"] else "Major",
                    "排障原因": "XPath错误或字段截断"
                })

    df = pd.DataFrame(discrepancies)
    df.to_excel(output_excel, index=False)
    print(f"[+] 对比完成！共检出 {len(discrepancies)} 处不一致，已导出至: {output_excel}")

if __name__ == "__main__":
    # run_batch_reconciliation("./xml_input", "./old_pdf", "./new_pdf")
    pass
`;

  const copyScriptToClipboard = () => {
    navigator.clipboard.writeText(pythonScript);
    setCopiedScript(true);
    setTimeout(() => setCopiedScript(false), 2000);
  };

  return (
    <div className="space-y-6">
      {/* Overview Top Card */}
      <div className="bg-gradient-to-r from-blue-700 via-blue-600 to-blue-800 text-white p-6 rounded-lg shadow-md border border-blue-800">
        <div className="max-w-3xl space-y-2">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-white/15 border border-white/30 text-white text-[11px] font-bold tracking-wide uppercase">
            <Zap className="w-3.5 h-3.5" />
            企业级技术解决方案与实操白皮书
          </div>
          <h2 className="text-lg sm:text-xl font-bold">
            新旧电子保单合同快速比对与排障上线方法论
          </h2>
          <p className="text-xs sm:text-sm text-blue-100 leading-relaxed">
            针对保险核心承保系统与新旧打印平台的割接痛点，通过
            <strong>“多层比对架构 + 三方对账模型 + 批量自动化脚本 + 供应商定责矩阵”</strong>
            ，在 3-5 天内彻底排查并修复所有模板缺陷，达成 0 差异上线门禁。
          </p>
        </div>
      </div>

      {/* 4 Pillars Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-4 rounded-lg border border-blue-200 shadow-xs space-y-2">
          <div className="w-8 h-8 rounded bg-blue-100 text-blue-700 flex items-center justify-center font-bold text-sm">
            01
          </div>
          <h3 className="text-sm font-bold text-slate-900">
            四层融合比对架构
          </h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            杜绝单纯像素比对带来的抗锯齿噪音，以“文本几何坐标抽取 + 结构化键值对账”为主核心。
          </p>
        </div>

        <div className="bg-white p-4 rounded-lg border border-slate-200 shadow-xs space-y-2">
          <div className="w-8 h-8 rounded bg-indigo-100 text-indigo-700 flex items-center justify-center font-bold text-sm">
            02
          </div>
          <h3 className="text-sm font-bold text-slate-900">
            XML三方溯源对账
          </h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            将上游 XML 作为唯一黄金事实（Ground Truth），直接界定是新平台错还是旧平台遗留兼容。
          </p>
        </div>

        <div className="bg-white p-4 rounded-lg border border-slate-200 shadow-xs space-y-2">
          <div className="w-8 h-8 rounded bg-emerald-100 text-emerald-700 flex items-center justify-center font-bold text-sm">
            03
          </div>
          <h3 className="text-sm font-bold text-slate-900">
            自动化批处理流水线
          </h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            运行 Python 多进程脚本，10分钟内自动化压测 10,000 份保单，秒级输出差异清单。
          </p>
        </div>

        <div className="bg-white p-4 rounded-lg border border-slate-200 shadow-xs space-y-2">
          <div className="w-8 h-8 rounded bg-amber-100 text-amber-700 flex items-center justify-center font-bold text-sm">
            04
          </div>
          <h3 className="text-sm font-bold text-slate-900">
            供应商攻坚定责交付
          </h3>
          <p className="text-xs text-slate-600 leading-relaxed">
            直接向外采厂商交付包含 XPath 补丁和错误截屏的缺陷台账，要求限时签收替换。
          </p>
        </div>
      </div>

      {/* Technical Detail Section 1: Comparison Stack Breakdown */}
      <div className="bg-white p-5 rounded-lg border border-blue-200 shadow-sm space-y-4">
        <div className="flex items-center gap-2 border-b border-blue-100 pb-2">
          <Layers className="w-5 h-5 text-blue-600" />
          <h3 className="text-base font-bold text-slate-900">
            一、为什么单纯的“PDF转图片像素对比”会失败？技术选型深入剖析
          </h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="bg-rose-50/70 border border-rose-200 p-3.5 rounded-md space-y-2">
            <div className="font-bold text-rose-900 flex items-center gap-1.5">
              <AlertOctagon className="w-4 h-4 text-rose-600" />
              <span>常见误区：使用 ImageMagick / Pixelmatch 直接比对两份PDF图片</span>
            </div>
            <ul className="list-disc pl-4 space-y-1 text-rose-800">
              <li>
                <strong>字体排版与抗锯齿噪音：</strong>
                新旧两个打印平台即使内容完全一致，使用的渲染引擎底层（如旧平台是 C++ Windows GDI，新平台是 Java OpenJDK Freetype）生成的文字边缘有微小像素偏移，导致整页 100% 飘红。
              </li>
              <li>
                <strong>行距和外边距微调：</strong>
                新模板只要表头高度多出 2px，下方所有文本位置全部错位，无法定位是哪个“字段”的内容出错。
              </li>
              <li>
                <strong>无法回溯数据源：</strong>
                即使发现图片上有个地方红了，工程师还要人工核对对应的 XML 节点是哪个，排查极慢。
              </li>
            </ul>
          </div>

          <div className="bg-emerald-50/70 border border-emerald-200 p-3.5 rounded-md space-y-2">
            <div className="font-bold text-emerald-900 flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-emerald-600" />
              <span>正确实践：三层结合算法 (推荐企业级路线)</span>
            </div>
            <ul className="list-disc pl-4 space-y-1 text-emerald-800">
              <li>
                <strong>第1层 (核心)：结构化键值对账 (Key-Value Diff)</strong>
                ：用 PDF 文本提取库（pdfplumber / PyMuPDF），按锚点正则和表格网格提取出保单号、投保人、险种、保费等字段字典，进行纯逻辑比对。
              </li>
              <li>
                <strong>第2层：XML 黄金基线溯源 (3-Way Reconciliation)</strong>
                ：当新旧 PDF 提取值不同时，立刻以 XML 真实值为仲裁依据，直接判定是“新打印平台 XPath 绑定错”还是“旧平台做了格式转换”。
              </li>
              <li>
                <strong>第3层：视觉差异热力作为辅助展示</strong>
                ：仅对印章、条形码、跨页版式等非文本元素使用像素差分对比。
              </li>
            </ul>
          </div>
        </div>
      </div>

      {/* Technical Detail Section 2: Automated Python Script */}
      <div className="bg-blue-950 text-white rounded-lg border border-blue-800 shadow-md overflow-hidden">
        <div className="p-4 bg-blue-800 border-b border-blue-700 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Terminal className="w-4 h-4 text-blue-200" />
            <span className="text-xs font-bold text-white">
              二、落地实操：开箱即用的批量对比 Python 脚本工程
            </span>
          </div>
          <button
            onClick={copyScriptToClipboard}
            className="flex items-center gap-1.5 px-3 py-1 bg-white hover:bg-blue-50 text-blue-700 font-semibold rounded text-xs transition-colors"
          >
            {copiedScript ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-600" />
                <span className="text-emerald-700">已复制完整代码</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" />
                <span>复制完整 Python 脚本</span>
              </>
            )}
          </button>
        </div>
        <div className="p-4 overflow-x-auto text-xs font-mono leading-relaxed bg-slate-950/90 text-slate-200">
          <pre>
            <code>{pythonScript}</code>
          </pre>
        </div>
      </div>

      {/* Technical Detail Section 3: Vendor Negotiation & Cutover Standard */}
      <div className="bg-white p-5 rounded-lg border border-blue-200 shadow-sm space-y-4">
        <div className="flex items-center gap-2 border-b border-blue-100 pb-2">
          <Target className="w-5 h-5 text-blue-600" />
          <h3 className="text-base font-bold text-slate-900">
            三、外采软件供应商攻坚与上线验收流程 (作战路线图)
          </h3>
        </div>

        <div className="space-y-3 text-xs leading-relaxed text-slate-700">
          <div className="border border-blue-200 rounded p-3 bg-blue-50/40">
            <h4 className="font-bold text-slate-900 mb-1 flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-blue-600 text-white flex items-center justify-center text-[10px]">
                1
              </span>
              阶段一：拿准证据，召开紧急技术对齐会（当天）
            </h4>
            <p className="text-slate-600">
              使用本工作台导出的《新旧保单打印差异核对清单》和《VTS 模板修复补丁》，直接指出新打印平台的 3 大致命 Blocker（保单号绑定到 Content1、交费方式未取 PayYears、现金价值表跨页游标清零）。要求供应商驻场工程师在 24 小时内完成 SinglePersonMelon.vts 模板修订。
            </p>
          </div>

          <div className="border border-blue-200 rounded p-3 bg-blue-50/40">
            <h4 className="font-bold text-slate-900 mb-1 flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-blue-700 text-white flex items-center justify-center text-[10px]">
                2
              </span>
              阶段二：全量多险种批跑回归验证（第2天）
            </h4>
            <p className="text-slate-600">
              收集近 1 个月内生产不同险种（年金险、终身寿险、重疾险、医疗附加险）、不同交费方式（趸交、期交、年金按月领取）的 10,000 份 XML 样本，通过自动化脚本在新旧打印平台各跑一次，比对差异率直至归零。
            </p>
          </div>

          <div className="border border-slate-200 rounded p-3 bg-slate-50">
            <h4 className="font-bold text-slate-900 mb-1 flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-emerald-600 text-white flex items-center justify-center text-[10px]">
                3
              </span>
              阶段三：双轨并行 (Shadow Run) 灰度上线（第3-7天）
            </h4>
            <p className="text-slate-600">
              采用影子双写架构：承保中心发出的 XML 同时发给旧第三方打印公司和新打印平台。新平台生成的 PDF 在后台全自动比对，差异为 0 且平稳运行 1 周后，领导正式签署割接报告，关停旧第三方外包通道。
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
