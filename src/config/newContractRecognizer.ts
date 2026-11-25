/**
 * 合同识别引擎。新旧合同各自一个开关。
 * - auto：可靠矢量文字页直接走确定性矢量层，仅无原生文本/乱码页走远程 AI 基座或本地 OCR（推荐默认）
 * - model_scene：强制本地渲成页图后交给 AI 基座（不上传 PDF 文件）
 * - legacy：保留类型名。运行时不再调用公有云，模型只走 AI 基座。
 */
export type ContractRecognizer = 'auto' | 'model_scene' | 'legacy';

export const NEW_CONTRACT_RECOGNIZER: ContractRecognizer = 'auto';
export const OLD_CONTRACT_RECOGNIZER: ContractRecognizer = 'auto';

export function contractRecognizer(side: 'old' | 'new'): ContractRecognizer {
  return side === 'old' ? OLD_CONTRACT_RECOGNIZER : NEW_CONTRACT_RECOGNIZER;
}
