export interface CoreFieldOption {
  fieldKey: string;
  fieldLabel: string;
  defaultSelected?: boolean;
}

/** 可选重点关注核心字段（与核心字段自动核对矩阵一致） */
export const CORE_FIELD_OPTIONS: CoreFieldOption[] = [
  { fieldKey: 'ContNo', fieldLabel: '保单合同号', defaultSelected: true },
  { fieldKey: 'PrtNo', fieldLabel: '投保单印刷号', defaultSelected: true },
  { fieldKey: 'AppntName', fieldLabel: '投保人姓名', defaultSelected: true },
  { fieldKey: 'AppntIDNo', fieldLabel: '投保人证件号码', defaultSelected: true },
  { fieldKey: 'InsuredName', fieldLabel: '被保险人姓名', defaultSelected: true },
  { fieldKey: 'InsuredIDNo', fieldLabel: '被保险人证件号码', defaultSelected: true },
  { fieldKey: 'InsuredIdTypeValidDate', fieldLabel: '被保险人证件有效期', defaultSelected: false },
  { fieldKey: 'RiskName', fieldLabel: '主险产品名称', defaultSelected: true },
  { fieldKey: 'Amnt', fieldLabel: '基本保险金额', defaultSelected: true },
  { fieldKey: 'PayIntv', fieldLabel: '交费方式', defaultSelected: true },
  { fieldKey: 'PayYears', fieldLabel: '交费期间', defaultSelected: true },
  { fieldKey: 'Years', fieldLabel: '保险期间', defaultSelected: true },
  { fieldKey: 'ShiftPremAndPrem', fieldLabel: '首期保险费合计', defaultSelected: true },
  { fieldKey: 'CValiDate', fieldLabel: '合同生效日期', defaultSelected: true },
  { fieldKey: 'AppntBankAccNo', fieldLabel: '银行账号', defaultSelected: true },
  { fieldKey: 'BnfNames', fieldLabel: '身故受益人', defaultSelected: true },
];

export function defaultCoreFieldKeys(): string[] {
  return CORE_FIELD_OPTIONS.filter((f) => f.defaultSelected).map((f) => f.fieldKey);
}
