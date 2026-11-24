/**
 * 合同识别引擎。新旧合同各自一个开关。
 * - model_scene：本地渲成页图后交给 AI 基座（不上传 PDF 文件）
 * - legacy：保留类型名。运行时不再调用公有云，模型只走 AI 基座。
 */
export type ContractRecognizer = 'model_scene' | 'legacy';

export const NEW_CONTRACT_RECOGNIZER: ContractRecognizer = 'model_scene';
export const OLD_CONTRACT_RECOGNIZER: ContractRecognizer = 'model_scene';

export function contractRecognizer(side: 'old' | 'new'): ContractRecognizer {
  return side === 'old' ? OLD_CONTRACT_RECOGNIZER : NEW_CONTRACT_RECOGNIZER;
}
