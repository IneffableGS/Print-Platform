import React, { useEffect, useState } from 'react';
import { Bell, ChevronDown, History, Loader2, Plus, ShieldCheck } from 'lucide-react';
import { IgnoreRule, IgnoreRuleType } from '../types/contract';
import { apiJson } from '../utils/api';
import { CORE_FIELD_OPTIONS, defaultCoreFieldKeys } from '../utils/coreFields';
import { AuditLogsModal } from './AuditLogsModal';
import { GlassIconBadge } from './DirectoryPrimitives';
import { GlassRadioGroup } from './GlassRadioGroup';
import { CtaArrowButton } from './CtaArrowButton';

export interface AlertEvents {
  batchJobErrors: boolean;
  batchBlocker: boolean;
  scheduleTriggerFailed: boolean;
}

export interface AlertLastResult {
  ok: boolean;
  message: string;
  event: string;
  at: string;
  level?: string;
  category?: string;
  jobId?: string;
  subject?: string;
}

export interface AlertSettings {
  enabled: boolean;
  smtpHost: string;
  smtpPort: number;
  smtpUseTls: boolean;
  smtpUsername: string;
  smtpPasswordSet: boolean;
  recipients: string[];
  pairingWaitingThreshold: number;
  events: AlertEvents;
  lastResult: AlertLastResult | null;
}

export interface WorkbenchSettings {
  focusFields: string[];
  scheduleEnabled: boolean;
  scheduleTime: string;
  scheduleCron: string;
  scanPrefix: string;
  oldSourceMode?: 'LOCAL_DIR' | 'S3_PREFIX';
  oldScanPrefix?: string;
  alerts: AlertSettings;
  updatedAt: string;
}

interface WorkbenchSettingsPanelProps {
  onSaved?: (settings: WorkbenchSettings) => void;
  onAdminTokenStatus?: (required: boolean) => void;
  onOpenAuditLogs?: () => void;
  onIgnoreRulesChanged?: () => void;
}

const DEFAULT_ALERTS: AlertSettings = {
  enabled: false,
  smtpHost: '',
  smtpPort: 465,
  smtpUseTls: true,
  smtpUsername: '',
  smtpPasswordSet: false,
  recipients: [],
  pairingWaitingThreshold: 10,
  events: {
    batchJobErrors: true,
    batchBlocker: true,
    scheduleTriggerFailed: true,
  },
  lastResult: null,
};

const AUTO_ALERT_HINTS = [
  'P1：批量失败/中断、扫描失败、服务重启中断、致命（严禁上线）合同、定时未能启动',
  'P2：待配对合同积压达到阈值（可配置，默认 10）',
  'P3：上述风险解除后发送恢复通知（含定时恢复、任务恢复、积压缓解）',
];

export function WorkbenchSettingsPanel({
  onSaved,
  onAdminTokenStatus,
  onOpenAuditLogs,
  onIgnoreRulesChanged,
}: WorkbenchSettingsPanelProps) {
  const [focusFields, setFocusFields] = useState<string[]>(() => defaultCoreFieldKeys());
  const [scheduleEnabled, setScheduleEnabled] = useState(false);
  const [scheduleTime, setScheduleTime] = useState('08:00');
  const [scanPrefix, setScanPrefix] = useState('');
  const [oldSourceMode, setOldSourceMode] = useState<'LOCAL_DIR' | 'S3_PREFIX'>('LOCAL_DIR');
  const [oldScanPrefix, setOldScanPrefix] = useState('');
  const [alerts, setAlerts] = useState<AlertSettings>(DEFAULT_ALERTS);
  const [smtpPassword, setSmtpPassword] = useState('');
  const [recipientDraft, setRecipientDraft] = useState('');
  const [ignoreRules, setIgnoreRules] = useState<IgnoreRule[]>([]);
  const [ruleType, setRuleType] = useState<IgnoreRuleType>('field');
  const [ruleName, setRuleName] = useState('');
  const [rulePrefix, setRulePrefix] = useState('');
  const [ruleFieldKey, setRuleFieldKey] = useState('');
  const [rulePage, setRulePage] = useState('1');
  const [ruleX1, setRuleX1] = useState('0.05');
  const [ruleY1, setRuleY1] = useState('0.05');
  const [ruleX2, setRuleX2] = useState('0.95');
  const [ruleY2, setRuleY2] = useState('0.18');
  const [ruleTol, setRuleTol] = useState('1.0');
  const [ruleReason, setRuleReason] = useState('');
  const [ruleSaving, setRuleSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [localAuditOpen, setLocalAuditOpen] = useState(false);
  const [alertsExpanded, setAlertsExpanded] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savedNote, setSavedNote] = useState('');

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { response, data } = await apiJson<{
          data?: { settings?: WorkbenchSettings; adminTokenRequired?: boolean };
          error?: { message?: string };
        }>('/api/v1/workbench-settings');
        if (cancelled) return;
        if (typeof data?.data?.adminTokenRequired === 'boolean') {
          onAdminTokenStatus?.(data.data.adminTokenRequired);
        }
        if (!response.ok || !data?.data?.settings) {
          setError(data?.error?.message || '读取设置失败，已展示默认表单');
          return;
        }
        const settings = data.data.settings;
        setFocusFields(settings.focusFields);
        setScheduleEnabled(settings.scheduleEnabled);
        setScheduleTime(settings.scheduleTime || '08:00');
        setScanPrefix(settings.scanPrefix || '');
        setOldSourceMode(settings.oldSourceMode === 'S3_PREFIX' ? 'S3_PREFIX' : 'LOCAL_DIR');
        setOldScanPrefix(settings.oldScanPrefix || '');
        setAlerts({ ...DEFAULT_ALERTS, ...settings.alerts, events: { ...DEFAULT_ALERTS.events, ...settings.alerts?.events } });
        const rulesRes = await apiJson<{ data?: { items?: IgnoreRule[] } }>('/api/v1/ignore-rules');
        if (!cancelled && rulesRes.response.ok && rulesRes.data?.data?.items) {
          setIgnoreRules(rulesRes.data.data.items);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '读取设置失败，请确认后端服务已启动');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [onAdminTokenStatus]);

  const toggle = (key: string) => {
    setFocusFields((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key]
    );
  };

  const addRecipient = () => {
    const value = recipientDraft.trim();
    if (!value) return;
    setAlerts((prev) => ({
      ...prev,
      recipients: prev.recipients.includes(value) ? prev.recipients : [...prev.recipients, value],
    }));
    setRecipientDraft('');
  };

  const removeRecipient = (email: string) => {
    setAlerts((prev) => ({
      ...prev,
      recipients: prev.recipients.filter((item) => item !== email),
    }));
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    setSavedNote('');
    try {
      const alertsPayload: Record<string, unknown> = {
        enabled: alerts.enabled,
        smtpHost: alerts.smtpHost,
        smtpPort: alerts.smtpPort,
        smtpUseTls: alerts.smtpUseTls,
        smtpUsername: alerts.smtpUsername,
        recipients: alerts.recipients,
        pairingWaitingThreshold: alerts.pairingWaitingThreshold,
      };
      if (smtpPassword.trim()) {
        alertsPayload.smtpPassword = smtpPassword;
      }
      const { response, data } = await apiJson<{
        data?: { settings?: WorkbenchSettings };
        error?: { message?: string };
      }>('/api/v1/workbench-settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          focusFields,
          scheduleEnabled,
          scheduleTime,
          scanPrefix,
          oldSourceMode,
          oldScanPrefix,
          alerts: alertsPayload,
        }),
      });
      if (!response.ok || !data?.data?.settings) {
        setError(data?.error?.message || '保存设置失败');
        return;
      }
      const settings = data.data.settings;
      setAlerts({ ...DEFAULT_ALERTS, ...settings.alerts, events: { ...DEFAULT_ALERTS.events, ...settings.alerts?.events } });
      setSmtpPassword('');
      onSaved?.(settings);
      setSavedNote('已保存。定时与告警对后续任务生效，不改已经跑完的任务。');
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存设置失败');
    } finally {
      setSaving(false);
    }
  };

  const sendTestEmail = async () => {
    setTesting(true);
    setError(null);
    setSavedNote('');
    try {
      const { response, data } = await apiJson<{
        data?: { ok?: boolean; alerts?: AlertSettings };
        error?: { message?: string };
      }>('/api/v1/workbench-settings/email-tests', {
        method: 'POST',
      });
      if (!response.ok || !data?.data?.ok) {
        if (data?.data?.alerts) {
          setAlerts({ ...DEFAULT_ALERTS, ...data.data.alerts, events: { ...DEFAULT_ALERTS.events, ...data.data.alerts.events } });
        }
        setError(data?.error?.message || '测试邮件发送失败');
        return;
      }
      if (data.data.alerts) {
        setAlerts({ ...DEFAULT_ALERTS, ...data.data.alerts, events: { ...DEFAULT_ALERTS.events, ...data.data.alerts.events } });
      }
      setSavedNote('测试邮件已发送，请检查收件箱。');
    } catch (err) {
      setError(err instanceof Error ? err.message : '测试邮件发送失败');
    } finally {
      setTesting(false);
    }
  };

  const reloadRules = async () => {
    const res = await apiJson<{ data?: { items?: IgnoreRule[] } }>('/api/v1/ignore-rules');
    if (res.response.ok && res.data?.data?.items) {
      setIgnoreRules(res.data.data.items);
      onIgnoreRulesChanged?.();
    }
  };

  const handleAddIgnoreRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setRuleSaving(true);
    setError(null);
    try {
      const payload =
        ruleType === 'field'
          ? {
              ruleType: 'field',
              name: ruleName.trim() || `字段豁免 · ${ruleFieldKey.trim()}`,
              templatePrefix: rulePrefix.trim(),
              fieldKey: ruleFieldKey.trim(),
              reason: ruleReason.trim() || '预期合理字段变化',
            }
          : {
              ruleType: 'region',
              name: ruleName.trim() || `区域豁免 · P.${rulePage || 'ALL'}`,
              templatePrefix: rulePrefix.trim(),
              page: rulePage.trim() ? Number(rulePage) : null,
              x1: Number(ruleX1),
              y1: Number(ruleY1),
              x2: Number(ruleX2),
              y2: Number(ruleY2),
              tolerance: Number(ruleTol),
              reason: ruleReason.trim() || '坐标区域容差豁免',
            };
      const { response, data } = await apiJson<{ error?: { message?: string } }>(
        '/api/v1/ignore-rules',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }
      );
      if (!response.ok) {
        throw new Error(data?.error?.message || '新增白名单规则失败');
      }
      setRuleName('');
      setRuleFieldKey('');
      setRuleReason('');
      await reloadRules();
    } catch (err) {
      setError(err instanceof Error ? err.message : '新增白名单规则失败');
    } finally {
      setRuleSaving(false);
    }
  };

  const handleToggleRule = async (rule: IgnoreRule) => {
    setError(null);
    const { response, data } = await apiJson<{ error?: { message?: string } }>(
      `/api/v1/ignore-rules/${rule.id}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !rule.enabled }),
      }
    );
    if (!response.ok) {
      setError(data?.error?.message || '切换规则状态失败');
      return;
    }
    await reloadRules();
  };

  const handleDeleteRule = async (id: string) => {
    setError(null);
    const { response, data } = await apiJson<{ error?: { message?: string } }>(
      `/api/v1/ignore-rules/${id}`,
      { method: 'DELETE' }
    );
    if (!response.ok) {
      setError(data?.error?.message || '删除白名单规则失败');
      return;
    }
    await reloadRules();
  };

  if (loading) {
    return <p className="wb-meta">正在读取设置…</p>;
  }

  return (
    <div className="space-y-8 sm:space-y-9">
      <header className="flex flex-wrap items-end justify-between gap-4 pt-1">
        <div className="space-y-2">
          <h2 className="wb-title">系统设置</h2>
          <p className="wb-body text-ink-600">
            关注字段是手工归档的默认勾选，也是批量终验使用的字段。告警邮件可通知值班收件人。密钥类比对凭证仍不在这里修改。
          </p>
        </div>
        <button
          type="button"
          onClick={() => (onOpenAuditLogs ? onOpenAuditLogs() : setLocalAuditOpen(true))}
          className="wb-btn-secondary"
        >
          <History className="w-4 h-4" />
          <span>查看操作审计日志</span>
        </button>
      </header>

      <section className="glass-panel wb-sheet-pad space-y-4" aria-label="默认关注字段">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="wb-subtitle">默认关注字段</h3>
          <span className="wb-badge wb-badge-brand wb-num">
            已选 {focusFields.length} 项
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          {CORE_FIELD_OPTIONS.map((option) => {
            const on = focusFields.includes(option.fieldKey);
            return (
              <button
                key={option.fieldKey}
                type="button"
                onClick={() => toggle(option.fieldKey)}
                className={on ? 'wb-chip wb-chip-active' : 'wb-chip'}
                title={option.fieldKey}
              >
                {option.fieldLabel}
              </button>
            );
          })}
        </div>
        <p className="wb-meta">单次归档仍可临时改勾选。</p>
      </section>

      <section className="glass-panel wb-sheet-pad space-y-5" aria-label="批量任务">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="wb-subtitle">批量任务</h3>
          <span className={`wb-badge ${scheduleEnabled ? 'wb-badge-brand' : ''}`}>
            {scheduleEnabled ? '定时已开启' : '定时已关闭'}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3.5">
          <GlassRadioGroup
            ariaLabel="定时调度开关"
            value={scheduleEnabled ? 'ON' : 'OFF'}
            onChange={(val) => setScheduleEnabled(val === 'ON')}
            options={[
              { value: 'ON', label: '定时已开启' },
              { value: 'OFF', label: '定时已关闭' },
            ]}
          />
          <label className="wb-meta flex items-center gap-2.5">
            每天
            <input
              type="time"
              value={scheduleTime}
              onChange={(event) => setScheduleTime(event.target.value)}
              className="wb-input wb-num px-3"
            />
          </label>
        </div>
        <label className="block space-y-2">
          <span className="wb-meta text-ink-900 font-medium">新合同对象存储扫描前缀</span>
          <input
            type="text"
            value={scanPrefix}
            onChange={(event) => setScanPrefix(event.target.value)}
            placeholder="留空则按当天日期扫描青云新合同，并与旧合同配对"
            className="wb-input w-full"
          />
        </label>

        <div className="space-y-3 pt-2 border-t border-border-subtle/70">
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <span className="wb-meta text-ink-900 font-medium">旧合同来源模式</span>
            <GlassRadioGroup
              ariaLabel="旧合同来源模式"
              value={oldSourceMode}
              onChange={(val) => setOldSourceMode(val)}
              options={[
                { value: 'LOCAL_DIR', label: '本地目录 (/tmp/pdf)' },
                { value: 'S3_PREFIX', label: '青云对象存储前缀（双端）' },
              ]}
            />
          </div>

          {oldSourceMode === 'S3_PREFIX' && (
            <label className="block space-y-2">
              <span className="wb-meta text-ink-900 font-medium">旧合同对象存储扫描前缀</span>
              <input
                type="text"
                value={oldScanPrefix}
                onChange={(event) => setOldScanPrefix(event.target.value)}
                placeholder="如 ppf/old/（留空则读取环境变量 OLD_S3_PREFIX）"
                className="wb-input w-full"
              />
            </label>
          )}
        </div>
        <p className="wb-meta">对象存储访问密钥仍只从 API 环境变量读取，绝不在设置页存储或暴露。</p>
      </section>

      <section className="glass-panel wb-sheet-pad space-y-5" aria-label="容差与忽略白名单">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1.5">
            <h3 className="wb-subtitle flex items-center gap-2.5">
              <GlassIconBadge tone="brand" size="sm">
                <ShieldCheck className="w-4 h-4" />
              </GlassIconBadge>
              <span>容差与忽略白名单</span>
            </h3>
            <p className="wb-meta">
              命中的字段差异或归一化坐标区变化将降级标为「已豁免」，不计入阻断/严禁上线判定，并保留审计追溯。
            </p>
          </div>
          <span className="wb-badge wb-badge-brand wb-num">
            {ignoreRules.filter((r) => r.enabled).length} / {ignoreRules.length} 条启用
          </span>
        </div>

        <form onSubmit={handleAddIgnoreRule} className="wb-glass-card p-4 sm:p-5 space-y-4 text-[14px]">
          <div className="flex flex-wrap items-center gap-2.5">
            <GlassRadioGroup
              ariaLabel="忽略规则类型"
              value={ruleType}
              onChange={(val) => setRuleType(val)}
              options={[
                { value: 'field', label: '字段级忽略' },
                { value: 'region', label: '坐标区域容差' },
              ]}
            />
            <input
              type="text"
              value={ruleName}
              onChange={(e) => setRuleName(e.target.value)}
              placeholder="规则名称（可选）"
              className="wb-input flex-1 min-w-[160px]"
            />
            <input
              type="text"
              value={rulePrefix}
              onChange={(e) => setRulePrefix(e.target.value)}
              placeholder="模板/险种前缀（留空=全局）"
              className="wb-input flex-1 min-w-[170px]"
            />
          </div>

          {ruleType === 'field' ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <input
                type="text"
                required
                value={ruleFieldKey}
                onChange={(e) => setRuleFieldKey(e.target.value)}
                placeholder="字段名 / 文本关键字（如 PrintTime、流水号）"
                className="wb-input"
              />
              <input
                type="text"
                value={ruleReason}
                onChange={(e) => setRuleReason(e.target.value)}
                placeholder="豁免理由说明"
                className="wb-input"
              />
            </div>
          ) : (
            <div className="space-y-2">
              <div className="grid grid-cols-2 sm:grid-cols-6 gap-2">
                <input
                  type="number"
                  min={0}
                  value={rulePage}
                  onChange={(e) => setRulePage(e.target.value)}
                  placeholder="页码(0=全)"
                  className="wb-input wb-num"
                  title="适用页码，0 或留空为全部页面"
                />
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  max={1}
                  value={ruleX1}
                  onChange={(e) => setRuleX1(e.target.value)}
                  placeholder="x1"
                  className="wb-input wb-num"
                  title="归一化左边界 x1 (0..1)"
                />
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  max={1}
                  value={ruleY1}
                  onChange={(e) => setRuleY1(e.target.value)}
                  placeholder="y1"
                  className="wb-input wb-num"
                  title="归一化上边界 y1 (0..1)"
                />
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  max={1}
                  value={ruleX2}
                  onChange={(e) => setRuleX2(e.target.value)}
                  placeholder="x2"
                  className="wb-input wb-num"
                  title="归一化右边界 x2 (0..1)"
                />
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  max={1}
                  value={ruleY2}
                  onChange={(e) => setRuleY2(e.target.value)}
                  placeholder="y2"
                  className="wb-input wb-num"
                  title="归一化下边界 y2 (0..1)"
                />
                <input
                  type="number"
                  step="0.05"
                  min={0}
                  max={1}
                  value={ruleTol}
                  onChange={(e) => setRuleTol(e.target.value)}
                  placeholder="容差(0~1)"
                  className="wb-input wb-num"
                  title="区域内相似度偏差阈值 (1.0=完全忽略)"
                />
              </div>
              <input
                type="text"
                value={ruleReason}
                onChange={(e) => setRuleReason(e.target.value)}
                placeholder="区域豁免理由（如：电子签章动态生成时间戳区块）"
                className="wb-input w-full"
              />
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={ruleSaving || (ruleType === 'field' && !ruleFieldKey.trim())}
              className="wb-btn-secondary"
            >
              {ruleSaving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
              <span>新增白名单规则</span>
            </button>
          </div>
        </form>

        {ignoreRules.length === 0 ? (
          <p className="wb-meta">暂无容差或白名单规则，可在上方新增或在对比列表一键加入。</p>
        ) : (
          <div className="space-y-1.5 max-h-64 overflow-y-auto">
            {ignoreRules.map((rule) => (
              <div
                key={rule.id}
                className="wb-row flex flex-wrap items-center justify-between gap-2 bg-surface-0/32 backdrop-blur-sm"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="wb-badge wb-badge-brand">
                      {rule.ruleType === 'field' ? '字段' : '区域'}
                    </span>
                    <span className="wb-card-title text-[13px] text-ink-900">{rule.name}</span>
                    {rule.templatePrefix && (
                      <span className="wb-badge wb-num">前缀：{rule.templatePrefix}</span>
                    )}
                    <span className="wb-meta wb-num">
                      {rule.ruleType === 'field'
                        ? `关键字：${rule.fieldKey}`
                        : `P.${rule.page || '全'} (${rule.x1?.toFixed(2)},${rule.y1?.toFixed(2)})~(${rule.x2?.toFixed(2)},${rule.y2?.toFixed(2)}) · 容差 ${rule.tolerance}`}
                    </span>
                  </div>
                  {rule.reason && <p className="wb-meta truncate">{rule.reason}</p>}
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => void handleToggleRule(rule)}
                    className={rule.enabled ? 'wb-chip wb-chip-active' : 'wb-chip'}
                  >
                    {rule.enabled ? '已启用' : '已停用'}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteRule(rule.id)}
                    className="wb-btn-danger-ghost h-7 px-2 text-[12px]"
                    title="删除规则"
                  >
                    删除
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="glass-panel wb-sheet-pad" aria-label="告警与推送">
        <button
          type="button"
          onClick={() => setAlertsExpanded((prev) => !prev)}
          aria-expanded={alertsExpanded}
          aria-controls="settings-alerts-panel"
          className="w-full flex flex-wrap items-start justify-between gap-3 text-left rounded-none p-1 -m-1 transition-colors hover:bg-surface-0/24 outline-none focus-visible:shadow-[var(--wb-focus)]"
        >
          <div className="flex items-start gap-3 min-w-0 flex-1">
            <GlassIconBadge tone={alerts.enabled ? 'brand' : 'neutral'} size="sm">
              <Bell className="w-4 h-4" />
            </GlassIconBadge>
            <div className="space-y-1 min-w-0">
              <h3 className="wb-subtitle">告警与推送</h3>
              <p className="wb-meta leading-[1.68]">
                开启后，系统按 P1/P2/P3 级别自动推送值班邮件。发件人使用 SMTP 账号，无需单独填写。投递记录写入操作审计。
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0 pt-0.5">
            <span className={`wb-badge ${alerts.enabled ? 'wb-badge-brand' : ''}`}>
              {alerts.enabled ? '自动告警已开启' : '自动告警已关闭'}
            </span>
            <span className="wb-badge wb-num">
              收件人 {alerts.recipients.length} 人
            </span>
            {alerts.lastResult && (
              <span className={`wb-badge ${alerts.lastResult.ok ? 'wb-badge-success' : 'wb-badge-danger'}`}>
                最近发送：{alerts.lastResult.ok ? '成功' : '失败'}
              </span>
            )}
            <span className="wb-btn-secondary h-8 px-2.5 text-[12px] inline-flex items-center gap-1 pointer-events-none">
              <span>{alertsExpanded ? '收起' : '展开配置'}</span>
              <ChevronDown
                className={`w-3.5 h-3.5 transition-transform duration-200 ${alertsExpanded ? 'rotate-180' : ''}`}
              />
            </span>
          </div>
        </button>

        <div
          id="settings-alerts-panel"
          className={`wb-collapse-panel ${alertsExpanded ? 'is-open' : ''}`}
          aria-hidden={!alertsExpanded}
        >
          <div className="wb-collapse-inner space-y-5 pt-5">
            <div className="flex flex-wrap items-center gap-3">
              <GlassRadioGroup
                ariaLabel="自动邮件告警开关"
                value={alerts.enabled ? 'ON' : 'OFF'}
                onChange={(val) => setAlerts((prev) => ({ ...prev, enabled: val === 'ON' }))}
                options={[
                  { value: 'ON', label: '自动告警：开启' },
                  { value: 'OFF', label: '自动告警：关闭' },
                ]}
              />
              <GlassRadioGroup
                ariaLabel="SMTP STARTTLS 开关"
                value={alerts.smtpUseTls ? 'ON' : 'OFF'}
                onChange={(val) => setAlerts((prev) => ({ ...prev, smtpUseTls: val === 'ON' }))}
                options={[
                  { value: 'ON', label: 'STARTTLS 开' },
                  { value: 'OFF', label: 'STARTTLS 关' },
                ]}
              />
              <span className="wb-meta">端口 <span className="wb-num">465</span> 时走 SSL，不依赖 STARTTLS。</span>
            </div>

        <div className="grid gap-4 md:grid-cols-2">
          <label className="block space-y-2">
            <span className="wb-meta text-ink-900 font-medium">SMTP 主机</span>
            <input
              type="text"
              value={alerts.smtpHost}
              onChange={(event) => setAlerts((prev) => ({ ...prev, smtpHost: event.target.value }))}
              placeholder="smtp.example.com"
              className="wb-input w-full px-3 py-1.5"
            />
          </label>
          <label className="block space-y-2">
            <span className="wb-meta text-ink-900 font-medium">端口</span>
            <input
              type="number"
              value={alerts.smtpPort}
              onChange={(event) =>
                setAlerts((prev) => ({ ...prev, smtpPort: Number(event.target.value) || 465 }))
              }
              className="wb-input wb-num w-full px-3 py-1.5"
            />
          </label>
          <label className="block space-y-2">
            <span className="wb-meta text-ink-900 font-medium">SMTP 账号（兼发件邮箱）</span>
            <input
              type="email"
              value={alerts.smtpUsername}
              onChange={(event) => setAlerts((prev) => ({ ...prev, smtpUsername: event.target.value }))}
              placeholder="notify@example.com"
              className="wb-input w-full px-3 py-1.5"
              autoComplete="off"
            />
          </label>
          <label className="block space-y-2">
            <span className="wb-meta text-ink-900 font-medium">SMTP 密码</span>
            <input
              type="password"
              value={smtpPassword}
              onChange={(event) => setSmtpPassword(event.target.value)}
              placeholder={alerts.smtpPasswordSet ? '已保存，留空则不修改' : '输入 SMTP 密码'}
              className="wb-input w-full px-3 py-1.5"
              autoComplete="new-password"
            />
          </label>
        </div>

        <label className="block space-y-2 max-w-xs">
          <span className="wb-meta text-ink-900 font-medium">待配对积压阈值</span>
          <input
            type="number"
            min={1}
            max={1000}
            value={alerts.pairingWaitingThreshold}
            onChange={(event) =>
              setAlerts((prev) => ({
                ...prev,
                pairingWaitingThreshold: Math.max(
                  1,
                  Math.min(1000, Number(event.target.value) || 10)
                ),
              }))
            }
            className="wb-input wb-num w-full px-3 py-1.5"
          />
          <span className="wb-meta">全局 WAITING_PAIR 达到该数量时发 P2 关注邮件。</span>
        </label>

        <div className="space-y-2">
          <span className="wb-meta text-ink-900 font-medium">值班收件人</span>
          <div className="flex flex-wrap gap-2">
            <input
              type="email"
              value={recipientDraft}
              onChange={(event) => setRecipientDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  addRecipient();
                }
              }}
              placeholder="name@example.com"
              className="wb-input min-w-[220px] flex-1 px-3 py-1.5"
            />
            <button type="button" className="wb-btn-secondary" onClick={addRecipient}>
              添加
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {alerts.recipients.length === 0 ? (
              <p className="wb-meta">还没有收件人。</p>
            ) : (
              alerts.recipients.map((email) => (
                <button
                  key={email}
                  type="button"
                  className="wb-chip wb-chip-active wb-data"
                  onClick={() => removeRecipient(email)}
                  title="点击移除"
                >
                  {email} ×
                </button>
              ))
            )}
          </div>
        </div>

        <div className="wb-glass-card p-3.5 space-y-1.5">
          <span className="wb-meta text-ink-900 font-semibold">系统自动识别并推送</span>
          <ul className="wb-meta list-disc space-y-1 pl-5">
            {AUTO_ALERT_HINTS.map((hint) => (
              <li key={hint}>{hint}</li>
            ))}
          </ul>
        </div>

        {alerts.lastResult && (
          <p className={`wb-data text-[13px] font-medium ${alerts.lastResult.ok ? 'text-ink-700' : 'text-danger'}`}>
            最近发送：{alerts.lastResult.ok ? '成功' : '失败'}
            {alerts.lastResult.level ? ` · ${alerts.lastResult.level}` : ''}
            {alerts.lastResult.category ? ` · ${alerts.lastResult.category}` : ''}
            {' · '}
            {alerts.lastResult.message}
            {alerts.lastResult.jobId ? ` · ${alerts.lastResult.jobId}` : ''}
            {alerts.lastResult.at ? ` · ${alerts.lastResult.at}` : ''}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <button
            type="button"
            className="wb-btn-secondary"
            onClick={() => void sendTestEmail()}
            disabled={testing || saving}
          >
            {testing ? '发送中…' : '发送测试邮件'}
          </button>
          <CtaArrowButton
            label="查看投递审计"
            onClick={() => (onOpenAuditLogs ? onOpenAuditLogs() : setLocalAuditOpen(true))}
          />
        </div>
          </div>
        </div>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="min-w-0">
          {error && <p className="text-[13px] font-medium text-danger">{error}</p>}
          {savedNote && <p className="wb-meta text-success font-medium">{savedNote}</p>}
        </div>
        <button type="button" className="wb-btn-primary" onClick={() => void save()} disabled={saving || focusFields.length === 0}>
          {saving ? '保存中…' : '保存设置'}
        </button>
      </div>

      {!onOpenAuditLogs && (
        <AuditLogsModal open={localAuditOpen} onClose={() => setLocalAuditOpen(false)} />
      )}
    </div>
  );
}
