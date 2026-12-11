/**
 * 旧版合同识别配置的兼容标识。工作台复用可靠矢量文字，
 * 并对需补识别的图片页或乱码页使用本地 OCR。
 */
export type ContractRecognizer = 'auto' | 'model_scene' | 'legacy';

export const NEW_CONTRACT_RECOGNIZER: ContractRecognizer = 'auto';
export const OLD_CONTRACT_RECOGNIZER: ContractRecognizer = 'auto';

export function contractRecognizer(side: 'old' | 'new'): ContractRecognizer {
  return side === 'old' ? OLD_CONTRACT_RECOGNIZER : NEW_CONTRACT_RECOGNIZER;
}
