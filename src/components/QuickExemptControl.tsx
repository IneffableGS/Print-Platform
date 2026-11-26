import React, { useState } from 'react';
import { ShieldCheck, X } from 'lucide-react';
import { IgnoreRuleType, QuickExemptDraft } from '../types/contract';

interface QuickExemptControlProps {
  draft: QuickExemptDraft;
  onSubmit: (rule: QuickExemptDraft) => Promise<void>;
  compact?: boolean;
}

export const QuickExemptControl: React.FC<QuickExemptControlProps> = ({
  draft,
  onSubmit,
  compact = false,
}) => {
  const [open, setOpen] = useState(false);
  const [ruleType, setRuleType] = useState<IgnoreRuleType>(draft.ruleType);
  const [templatePrefix, setTemplatePrefix] = useState(draft.templatePrefix || '');
  const [fieldKey, setFieldKey] = useState(draft.fieldKey || '');
  const [reason, setReason] = useState(draft.reason || '合理业务变更 / 预期差异');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasCoords =
    draft.x1 != null && draft.y1 != null && draft.x2 != null && draft.y2 != null;

  const handleOpen = (e: React.MouseEvent) => {
    e.stopPropagation();
    setRuleType(draft.ruleType);
    setTemplatePrefix(draft.templatePrefix || '');
    setFieldKey(draft.fieldKey || '');
    setReason(draft.reason || '合理业务变更 / 预期差异');
    setError(null);
    setOpen(true);
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setSaving(true);
    setError(null);
    try {
      await onSubmit({
        ...draft,
        ruleType,
        templatePrefix: templatePrefix.trim(),
        fieldKey: fieldKey.trim(),
        tolerance: ruleType === 'region' ? draft.tolerance ?? 1 : 0,
        reason: reason.trim() || '白名单豁免',
      });
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加入白名单失败');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="inline-flex flex-col items-end gap-2">
      <button
        type="button"
        onClick={handleOpen}
        className={
          compact
            ? 'wb-btn-secondary h-8 px-3 text-[13px]'
            : 'wb-btn-secondary h-8 px-3.5 text-[13px]'
        }
        title="将此差异规则加入忽略白名单（后续不再作为阻断异常）"
      >
        <ShieldCheck className="w-3.5 h-3.5 text-brand-600" />
        <span>加入豁免白名单</span>
      </button>

      {open && (
        <form
          onSubmit={handleConfirm}
          onClick={(e) => e.stopPropagation()}
          className="wb-glass-modal p-4 sm:p-5 w-[340px] max-w-[90vw] text-left space-y-3.5 z-20"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="wb-card-title text-[14.5px] text-ink-900">加入豁免白名单</span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="wb-btn-ghost h-7 w-7 p-0"
              aria-label="取消豁免"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          {hasCoords && (
            <div className="wb-seg w-full">
              <button
                type="button"
                onClick={() => setRuleType('region')}
                className={
                  ruleType === 'region' ? 'wb-chip wb-chip-active flex-1' : 'wb-chip flex-1'
                }
              >
                坐标忽略区
              </button>
              <button
                type="button"
                onClick={() => setRuleType('field')}
                className={
                  ruleType === 'field' ? 'wb-chip wb-chip-active flex-1' : 'wb-chip flex-1'
                }
              >
                字段/关键字
              </button>
            </div>
          )}

          {ruleType === 'region' && hasCoords ? (
            <div className="wb-glass-well px-3 py-2 text-[13px] text-ink-700 wb-num">
              页码 P.{draft.page || 1} · 区域 ({Number(draft.x1).toFixed(2)},{' '}
              {Number(draft.y1).toFixed(2)}) ~ ({Number(draft.x2).toFixed(2)},{' '}
              {Number(draft.y2).toFixed(2)})
            </div>
          ) : (
            <label className="block space-y-1.5">
              <span className="wb-meta font-medium text-ink-800">匹配字段 Key / 关键字</span>
              <input
                type="text"
                required
                value={fieldKey}
                onChange={(e) => setFieldKey(e.target.value)}
                placeholder="如 PrintTime 或打印时间戳文本"
                className="wb-input w-full h-9 text-[13.5px] px-3"
              />
            </label>
          )}

          <label className="block space-y-1.5">
            <span className="wb-meta font-medium text-ink-800">模板/保单前缀（留空 = 全局生效）</span>
            <input
              type="text"
              value={templatePrefix}
              onChange={(e) => setTemplatePrefix(e.target.value)}
              placeholder="例如 险种名 / 保单前缀（可选）"
              className="wb-input w-full h-9 text-[13.5px] px-3"
            />
          </label>

          <label className="block space-y-1.5">
            <span className="wb-meta font-medium text-ink-800">豁免依据说明</span>
            <input
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="说明为何属于预期合理变更"
              className="wb-input w-full h-9 text-[13.5px] px-3"
            />
          </label>

          {error && <p className="text-[13px] text-danger font-medium">{error}</p>}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="wb-btn-ghost h-8 px-3 text-[13px]"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving || (ruleType === 'field' && !fieldKey.trim())}
              className="wb-btn-primary h-8 px-3.5 text-[13px]"
            >
              {saving ? '提交中…' : '确认豁免'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
