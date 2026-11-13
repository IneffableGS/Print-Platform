import React from 'react';
import { ParsedXmlDataset, ContractFieldDiff } from '../types/contract';
import { AlertCircle, CheckCircle2, ShieldCheck, QrCode } from 'lucide-react';

interface ContractPageCanvasProps {
  pageNumber: number;
  isNewPlatform: boolean; // false = Old (Baseline), true = New (Defect)
  data: ParsedXmlDataset;
  diffs: ContractFieldDiff[];
  selectedDiffId: string | null;
  onSelectDiff: (diffId: string) => void;
  showDiffHighlights: boolean;
}

export const ContractPageCanvas: React.FC<ContractPageCanvasProps> = ({
  pageNumber,
  isNewPlatform,
  data,
  diffs,
  selectedDiffId,
  onSelectDiff,
  showDiffHighlights,
}) => {
  const currentDiffs = diffs.filter((d) => d.page === pageNumber);

  // Helper to check if a specific diff applies to this element
  const getDiffForField = (fieldKey: string) => {
    return currentDiffs.find((d) => d.fieldKey === fieldKey);
  };

  const renderHighlightWrap = (
    fieldKey: string,
    content: React.ReactNode,
    className = ''
  ) => {
    const diff = getDiffForField(fieldKey);
    if (!diff) {
      return <span className={className}>{content}</span>;
    }

    const isSelected = selectedDiffId === diff.id;
    const highlightClass = isNewPlatform
      ? isSelected
        ? 'ring-2 ring-rose-500 bg-rose-100/90 text-rose-950 font-semibold px-1 rounded transition-all cursor-pointer shadow-sm'
        : showDiffHighlights
        ? 'bg-rose-100/80 text-rose-900 border border-rose-300 px-1 rounded transition-all cursor-pointer hover:bg-rose-200'
        : ''
      : isSelected
      ? 'ring-2 ring-emerald-500 bg-emerald-100/90 text-emerald-950 font-semibold px-1 rounded transition-all cursor-pointer shadow-sm'
      : showDiffHighlights
      ? 'bg-emerald-50 text-emerald-900 border border-emerald-300 px-1 rounded transition-all cursor-pointer hover:bg-emerald-100'
      : '';

    return (
      <span
        onClick={() => onSelectDiff(diff.id)}
        title={`[${diff.id}] ${diff.fieldLabel}: 点击在右侧查看诊断与修复代码`}
        className={`inline-block relative group ${highlightClass} ${className}`}
      >
        {content}
        {showDiffHighlights && (
          <span
            className={`absolute -top-2.5 -right-2 text-[9px] px-1 py-0.2 rounded font-mono font-bold leading-none shadow-xs ${
              isNewPlatform
                ? 'bg-rose-600 text-white'
                : 'bg-emerald-600 text-white'
            }`}
          >
            {isNewPlatform ? 'ERR' : 'OK'}
          </span>
        )}
      </span>
    );
  };

  return (
    <div className="w-full bg-white text-slate-900 shadow-xl rounded-md border border-slate-200 min-h-[750px] p-6 sm:p-8 font-sans text-xs sm:text-[13px] leading-relaxed relative flex flex-col justify-between select-none">
      {/* Top watermark background */}
      <div className="absolute inset-0 flex items-center justify-center opacity-[0.03] pointer-events-none select-none">
        <span className="text-7xl font-black rotate-[-25deg] tracking-widest text-slate-900">
          保单正本 · 华夏人寿
        </span>
      </div>

      {/* Top Header */}
      <div>
        <div className="flex justify-between items-start border-b-2 border-blue-800 pb-3 mb-4">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded bg-blue-700 flex items-center justify-center text-white font-bold text-sm tracking-wider shadow-xs">
              HX
            </div>
            <div>
              <h1 className="text-base sm:text-lg font-bold tracking-tight text-slate-900">
                华夏人寿保险股份有限公司
              </h1>
              <p className="text-[10px] text-slate-500 uppercase tracking-widest font-mono">
                HUAXIA LIFE INSURANCE COMPANY LTD.
              </p>
            </div>
          </div>
          <div className="text-right">
            <div className="text-[11px] text-slate-600 flex items-center justify-end gap-1 font-mono">
              <span>保单合同号:</span>
              {renderHighlightWrap(
                'ContNo',
                <span className="font-bold text-slate-900 text-xs">
                  {isNewPlatform ? '2026155082668000' : data.lcCont.contNo}
                </span>
              )}
            </div>
            <div className="text-[10px] text-slate-400 font-mono">
              模板引擎: {data.control.template} | 打印批次:{' '}
              {isNewPlatform ? 'NEW_PLATFORM_V2' : 'OLD_VENDOR_V1'}
            </div>
          </div>
        </div>

        {/* Page Content based on pageNumber */}
        {pageNumber === 1 && (
          <div className="space-y-4">
            <div className="text-center my-3">
              <span className="inline-block px-3 py-1 bg-blue-50 text-blue-800 text-sm font-bold border border-blue-200 rounded tracking-widest">
                人身保险合同正本凭证
              </span>
              <p className="text-[11px] text-slate-500 mt-1">
                合同成立日: {data.lcCont.contFoundDate} | 生效日:{' '}
                {data.lcCont.cValiDate}
              </p>
            </div>

            {/* Summary Cards */}
            <div className="border border-slate-300 rounded p-3 bg-slate-50/50 space-y-2">
              <div className="font-semibold text-slate-800 border-b border-slate-200 pb-1 flex justify-between">
                <span>【基本投保信息摘要】</span>
                <span className="text-[11px] text-slate-500">
                  币种: {data.lcCont.currency}
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                <div>
                  <span className="text-slate-500">投保人姓名: </span>
                  <span className="font-medium text-slate-800">
                    {data.lcCont.appntName}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">被保险人姓名: </span>
                  <span className="font-medium text-slate-800">
                    {data.lcInsured.insuredName}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">交费方式: </span>
                  <span className="font-medium text-slate-800">
                    {data.lcCont.payIntv}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">首期总保费: </span>
                  <span className="font-bold text-blue-700">
                    ¥{data.lcCont.prem} 元
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">管理机构: </span>
                  <span className="text-slate-700">
                    {data.lcCont.manageName}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">主险产品: </span>
                  <span className="font-medium text-slate-800">
                    {data.lcPol.riskName}
                  </span>
                </div>
              </div>
            </div>

            {/* Contract statement */}
            <div className="border border-slate-200 rounded p-3 text-[11px] text-slate-600 bg-white space-y-1 leading-relaxed">
              <p className="font-bold text-slate-800">尊敬的投保人：</p>
              <p className="indent-4">
                感谢您选择华夏人寿保险股份有限公司。本保险合同由保险单及所附保险条款、投保单、有关声明及其他书面协议共同构成。请您认真阅读并妥善保管本保险凭据。若对保单信息有疑问，可随时拨打公司统一客户服务电话
                <span className="font-bold text-slate-800">
                  {' '}
                  {data.lcCont.servicePhone}{' '}
                </span>
                或登录官方系统核实保单效力。
              </p>
            </div>

            {/* Electronic Verification Stamp and Barcode */}
            <div className="flex justify-between items-end border-t border-slate-200 pt-4 mt-6">
              <div className="space-y-1">
                <div className="flex items-center gap-1.5 text-slate-700 font-medium">
                  <ShieldCheck className="w-4 h-4 text-emerald-600" />
                  <span>电子保单防伪验证二维码</span>
                </div>
                <div className="flex items-center gap-3">
                  <div className="w-16 h-16 border border-slate-300 rounded p-1 flex items-center justify-center bg-slate-50">
                    <QrCode className="w-14 h-14 text-slate-700" />
                  </div>
                  <div className="text-[10px] text-slate-500 space-y-0.5 font-mono">
                    <p>验证码: 1117202609184462000</p>
                    <p>保单核验地址: sales.com/individual</p>
                    <p>签署日期: {data.lcCont.signDate}</p>
                  </div>
                </div>
              </div>

              {/* Company Red Stamp */}
              <div className="relative w-28 h-28 border-2 border-red-600/80 rounded-full flex flex-col items-center justify-center text-red-600/90 font-bold rotate-[-12deg] p-1 text-center shadow-xs">
                <div className="text-[9px] tracking-widest">
                  华夏人寿保险股份有限公司
                </div>
                <div className="text-[10px] tracking-wider my-0.5 border-y border-red-400/60 py-0.5">
                  ★ 电子保单专用章 ★
                </div>
                <div className="text-[8px] font-mono">
                  {data.lcCont.contFoundDate}
                </div>
              </div>
            </div>
          </div>
        )}

        {pageNumber === 2 && (
          <div className="space-y-4">
            <div className="text-center mb-2">
              <h2 className="text-sm font-bold text-slate-900 tracking-wide">
                人身保险合同凭证（客户信息及险种明细）
              </h2>
            </div>

            {/* Applicant & Insured Tables */}
            <div className="border border-slate-300 rounded overflow-hidden">
              <div className="bg-slate-100 px-3 py-1 text-xs font-bold text-slate-800 border-b border-slate-300">
                一、投保人与被保险人基本资料
              </div>
              <table className="w-full text-left text-[11px] border-collapse">
                <tbody>
                  <tr className="border-b border-slate-200">
                    <td className="w-24 bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      投保人姓名
                    </td>
                    <td className="p-1.5 font-medium">{data.lcCont.appntName}</td>
                    <td className="w-24 bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      证件类型及号码
                    </td>
                    <td className="p-1.5 font-mono">
                      {data.lcCont.appntIDType} {data.lcCont.appntIDNo}
                    </td>
                  </tr>
                  <tr className="border-b border-slate-200">
                    <td className="bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      通讯地址
                    </td>
                    <td className="p-1.5">{data.lcCont.appntPostalAddress}</td>
                    <td className="bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      邮政编码
                    </td>
                    <td className="p-1.5 font-mono">
                      {renderHighlightWrap(
                        'AppntZipCode',
                        isNewPlatform ? (
                          <span className="text-rose-600 italic">
                            [空白未映射]
                          </span>
                        ) : (
                          data.lcCont.appntZipCode
                        )
                      )}
                    </td>
                  </tr>
                  <tr className="border-b border-slate-200">
                    <td className="bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      被保险人姓名
                    </td>
                    <td className="p-1.5 font-medium">
                      {data.lcInsured.insuredName} (与投保人关系:{' '}
                      {data.lcInsured.relationToAppnt})
                    </td>
                    <td className="bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      被保险人证件
                    </td>
                    <td className="p-1.5 font-mono">
                      {data.lcInsured.insuredIDNo}
                    </td>
                  </tr>
                  <tr>
                    <td className="bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      证件有效期
                    </td>
                    <td className="p-1.5 font-mono">
                      {renderHighlightWrap(
                        'InsuredIdTypeValidDate',
                        isNewPlatform ? '3000-01-01' : '长期'
                      )}
                    </td>
                    <td className="bg-slate-50/70 p-1.5 text-slate-500 font-medium">
                      身故受益人
                    </td>
                    <td className="p-1.5 font-medium text-emerald-800">
                      {data.lcBnfAlive.beneficiaryText}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            {/* Insurance Plan Details Table */}
            <div className="border border-slate-300 rounded overflow-hidden">
              <div className="bg-slate-100 px-3 py-1 text-xs font-bold text-slate-800 border-b border-slate-300 flex justify-between">
                <span>二、保险责任与保险费明细表</span>
                <span className="text-[10px] text-slate-500 font-normal">
                  险种代码: {data.lcPol.riskCode}
                </span>
              </div>
              <table className="w-full text-left text-[11px] border-collapse">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <th className="p-1.5">险种名称</th>
                    <th className="p-1.5">基本保险金额</th>
                    <th className="p-1.5">交费方式</th>
                    <th className="p-1.5">交费期间</th>
                    <th className="p-1.5">保险期间</th>
                    <th className="p-1.5 text-right">首期保险费</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-slate-200">
                    <td className="p-1.5 font-medium text-slate-800">
                      {data.lcPol.riskName} (主险)
                    </td>
                    <td className="p-1.5 font-mono">{data.lcPol.amnt}</td>
                    <td className="p-1.5">{data.lcPol.payIntv}</td>
                    <td className="p-1.5">
                      {renderHighlightWrap(
                        'PayYears',
                        isNewPlatform ? (
                          <span className="text-rose-600 font-bold">
                            —————————
                          </span>
                        ) : (
                          '一次交清'
                        )
                      )}
                    </td>
                    <td className="p-1.5">{data.lcPol.cValiDateToEnd}</td>
                    <td className="p-1.5 text-right font-mono font-bold text-blue-700">
                      {data.lcPol.prem}
                    </td>
                  </tr>
                  <tr className="bg-slate-50/50 font-bold">
                    <td colSpan={2} className="p-2 text-slate-700">
                      首期保险费合计（含大写及阿拉伯数字）
                    </td>
                    <td colSpan={4} className="p-2 text-right">
                      {renderHighlightWrap(
                        'ShiftPremAndPrem',
                        isNewPlatform ? (
                          <span className="text-rose-700 font-bold">
                            100000.00
                          </span>
                        ) : (
                          <span className="text-slate-900">
                            壹拾万元整（100000.00）
                          </span>
                        )
                      )}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            {/* Service & Agent Section */}
            <div className="border border-slate-300 rounded p-2.5 bg-slate-50/40 text-[11px] grid grid-cols-2 gap-2">
              <div>
                <span className="text-slate-500">兼业代理机构: </span>
                <span className="text-slate-800">{data.lcCont.bankAgentName}</span>
              </div>
              <div>
                <span className="text-slate-500">营业部名称: </span>
                <span className="text-slate-800">
                  {data.lcCont.agentGroupName}
                </span>
              </div>
              <div className="col-span-2">
                <span className="text-slate-500">业务人员姓名及编码: </span>
                {renderHighlightWrap(
                  'AgentNameAndCode',
                  <span className="font-mono font-medium text-slate-900">
                    {isNewPlatform ? '李晗 158010' : data.lcCont.agentNameAndCode}
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {pageNumber === 3 && (
          <div className="space-y-4">
            <div className="text-center mb-2">
              <h2 className="text-sm font-bold text-slate-900 tracking-wide">
                现金价值及身故给付利益表
              </h2>
              <p className="text-[10px] text-slate-500">
                单位：人民币（元） | 险种：{data.lcPol.riskName} | 被保险人：
                {data.lcInsured.insuredName}
              </p>
            </div>

            <div className="border border-slate-300 rounded overflow-hidden">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead>
                  <tr className="bg-slate-100 border-b border-slate-300 text-slate-700">
                    <th className="p-1.5 w-16 text-center">保单年度</th>
                    <th className="p-1.5 w-24">被保人年龄</th>
                    <th className="p-1.5">当年末累计保费</th>
                    <th className="p-1.5 font-bold text-slate-900">
                      保单年度末现金价值
                    </th>
                    <th className="p-1.5 text-right">身故给付金</th>
                  </tr>
                </thead>
                <tbody>
                  {data.cashValues.slice(0, 10).map((row) => {
                    const isRow6 = row.years === 6;
                    return (
                      <tr
                        key={row.years}
                        className={`border-b border-slate-200 ${
                          row.years % 2 === 0 ? 'bg-slate-50/50' : 'bg-white'
                        }`}
                      >
                        <td className="p-1.5 text-center font-mono font-medium">
                          第 {row.years} 年
                        </td>
                        <td className="p-1.5 font-mono text-slate-600">
                          {71 + row.years - 1} 周岁
                        </td>
                        <td className="p-1.5 font-mono text-slate-600">
                          100000.00
                        </td>
                        <td className="p-1.5 font-mono font-semibold">
                          {isRow6 ? (
                            renderHighlightWrap(
                              'CashValueRow6',
                              isNewPlatform ? (
                                <span className="text-rose-700 font-bold">
                                  0.00
                                </span>
                              ) : (
                                row.cashValue
                              )
                            )
                          ) : (
                            <span>{row.cashValue}</span>
                          )}
                        </td>
                        <td className="p-1.5 text-right font-mono text-slate-600">
                          100000.00
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="p-2 bg-amber-50 border border-amber-200 rounded text-[10px] text-amber-800 leading-normal">
              <strong>提示：</strong>
              现金价值指投保人退保或减保时公司退还的金额。前述现金价值利益演示为保证利益，与合同条款具同等法律约束力。
            </div>
          </div>
        )}

        {pageNumber === 4 && (
          <div className="space-y-4">
            <div className="text-center mb-2">
              <h2 className="text-sm font-bold text-slate-900 tracking-wide">
                保险合同签收回执（公司留存联）
              </h2>
              <p className="text-[10px] text-slate-500">
                请投保人亲笔签收并将本回执交回公司以确保合同生效与权益维护
              </p>
            </div>

            {/* Receipt Top Info */}
            <div className="border border-slate-300 rounded p-2.5 bg-slate-50/60 text-[11px] grid grid-cols-2 gap-2">
              <div>
                <span className="text-slate-500">投保人姓名: </span>
                <span className="font-semibold text-slate-800">
                  {data.lcCont.appntName}
                </span>
              </div>
              <div>
                <span className="text-slate-500">投保单印刷号: </span>
                {renderHighlightWrap(
                  'ReceiptPrtNo',
                  <span className="font-mono font-semibold text-slate-800">
                    {isNewPlatform ? '10058682568200' : data.lcCont.prtNo}
                  </span>
                )}
              </div>
              <div className="col-span-2">
                <span className="text-slate-500">保险合同编码: </span>
                {renderHighlightWrap(
                  'ContNo',
                  <span className="font-mono font-bold text-slate-900">
                    {isNewPlatform ? '2026155082668000' : data.lcCont.contNo}
                  </span>
                )}
              </div>
            </div>

            {/* Statement text from XML Content1-4 */}
            <div className="border border-slate-200 rounded p-3 text-[11px] text-slate-700 bg-white space-y-2 leading-relaxed">
              <p className="font-bold text-slate-900">投保人声明与签署确认：</p>
              <p>
                1.
                本人已收到保险合同正本，经审核，保险合同构件完整且各项内容无误，投保单上健康告知、转账授权等所有内容属实并经本人亲笔签名同意。
              </p>
              <p>
                2.
                本人已阅读并理解保险合同内容，理解保险责任、责任免除和现金价值自动垫交保险费功能（若已选择），并已知晓本保险合同犹豫期规定及退保损失提示。
              </p>
            </div>

            {/* Signature Box */}
            <div className="border border-slate-300 rounded p-4 bg-slate-50 flex justify-between items-center mt-6">
              <div className="space-y-3">
                <div className="text-slate-700 font-medium">
                  投保人（亲笔签名）：
                  <span className="inline-block w-40 border-b border-slate-400"></span>
                </div>
                <div className="text-[11px] text-slate-500">
                  签署日期： 2026 年 ____ 月 ____ 日
                </div>
              </div>
              <div className="text-right text-[10px] text-slate-400 font-mono space-y-0.5">
                <p>营业部名称及代码：赤峰张龙部 861504810202000008</p>
                <p>业务人员姓名及编码：李晗 158010084</p>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Footer Page Number */}
      <div className="border-t border-slate-200 pt-2 mt-4 flex justify-between items-center text-[10px] text-slate-400 font-mono">
        <span>
          电子保单版本: {isNewPlatform ? 'NEW_RELEASE_RC1' : 'LEGACY_PROD_V1'}
        </span>
        <span className="font-bold text-slate-600">
          第 {pageNumber} 页 / 共 4 页
        </span>
        <span>保密等级: 核心保险凭据</span>
      </div>
    </div>
  );
};
