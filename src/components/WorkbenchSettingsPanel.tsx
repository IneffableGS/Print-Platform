import React, { useEffect, useState } from 'react';
import { apiJson } from '../utils/api';
import { CORE_FIELD_OPTIONS } from '../utils/coreFields';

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
}

export interface AlertSettings {
  enabled: boolean;
  smtpHost: string;
  smtpPort: number;
  smtpUseTls: boolean;
  smtpUsername: string;
  smtpPasswordSet: boolean;
  recipients: string[];
  events: AlertEvents;
  lastResult: AlertLastResult | null;
}

export interface WorkbenchSettings {
  focusFields: string[];
  scheduleEnabled: boolean;
  scheduleTime: string;
  scheduleCron: string;
  scanPrefix: string;
  alerts: AlertSettings;
  updatedAt: string;
}

interface WorkbenchSettingsPanelProps {
  onSaved?: (settings: WorkbenchSettings) => void;
}

const DEFAULT_ALERTS: AlertSettings = {
  enabled: false,
  smtpHost: '',
  smtpPort: 465,
  smtpUseTls: true,
  smtpUsername: '',
  smtpPasswordSet: false,
  recipients: [],
  events: {
    batchJobErrors: true,
    batchBlocker: true,
    scheduleTriggerFailed: true,
  },
  lastResult: null,
};

const AUTO_ALERT_HINTS = [
  '批量任务结束且有失败或中断',
  '批量出现致命（严禁上线）合同',
  '定时调度触发但未能启动',
];

export function WorkbenchSettingsPanel({ onSaved }: WorkbenchSettingsPanelProps) {
  const [focusFields, setFocusFields] = useState<string[]>([]);
  const [scheduleEnabled, setScheduleEnabled] = useState(false);
  const [scheduleTime, setScheduleTime] = useState('08:00');
  const [scanPrefix, setScanPrefix] = useState('');
  const [alerts, setAlerts] = useState<AlertSettings>(DEFAULT_ALERTS);
  const [smtpPassword, setSmtpPassword] = useState('');
  const [recipientDraft, setRecipientDraft] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNote, setSavedNote] = useState('');

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const { response, data } = await apiJson<{
        data?: { settings?: WorkbenchSettings };
        error?: { message?: string };
      }>('/api/v1/workbench-settings');
      if (cancelled) return;
      if (!response.ok || !data?.data?.settings) {
        setError(data?.error?.message || '读取设置失败');
        setLoading(false);
        return;
      }
      const settings = data.data.settings;
      setFocusFields(settings.focusFields);
      setScheduleEnabled(settings.scheduleEnabled);
      setScheduleTime(settings.scheduleTime || '08:00');
      setScanPrefix(settings.scanPrefix || '');
      setAlerts({ ...DEFAULT_ALERTS, ...settings.alerts, events: { ...DEFAULT_ALERTS.events, ...settings.alerts?.events } });
      setLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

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
    const alertsPayload: Record<string, unknown> = {
      enabled: alerts.enabled,
      smtpHost: alerts.smtpHost,
      smtpPort: alerts.smtpPort,
      smtpUseTls: alerts.smtpUseTls,
      smtpUsername: alerts.smtpUsername,
      recipients: alerts.recipients,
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
        alerts: alertsPayload,
      }),
    });
    setSaving(false);
    if (!response.ok || !data?.data?.settings) {
      setError(data?.error?.message || '保存设置失败');
      return;
    }
    const settings = data.data.settings;
    setAlerts({ ...DEFAULT_ALERTS, ...settings.alerts, events: { ...DEFAULT_ALERTS.events, ...settings.alerts?.events } });
    setSmtpPassword('');
    onSaved?.(settings);
    setSavedNote('已保存。定时与告警对后续任务生效，不改已经跑完的任务。');
  };

  const sendTestEmail = async () => {
    setTesting(true);
    setError(null);
    setSavedNote('');
    const { response, data } = await apiJson<{
      data?: { ok?: boolean; alerts?: AlertSettings };
      error?: { message?: string };
    }>('/api/v1/workbench-settings/test-email', {
      method: 'POST',
    });
    setTesting(false);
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
  };

  if (loading) {
    return <p className="wb-meta">正在读取设置…</p>;
  }

  return (
    <div className="space-y-8">
      <header className="space-y-1">
        <h2 className="wb-title">设置</h2>
        <p className="wb-meta">
          关注字段是手工归档的默认勾选，也是批量终验使用的字段。告警邮件可通知值班收件人。密钥类比对凭证仍不在这里修改。
        </p>
      </header>

      <section className="space-y-3" aria-label="默认关注字段">
        <h3 className="wb-meta text-ink-900">默认关注字段</h3>
        <div className="flex flex-wrap gap-1.5">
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
        <p className="wb-meta">已选 {focusFields.length} 项。单次归档仍可临时改勾选。</p>
      </section>

      <section className="space-y-3" aria-label="批量任务">
        <h3 className="wb-meta text-ink-900">批量任务</h3>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            className={scheduleEnabled ? 'wb-chip wb-chip-active' : 'wb-chip'}
            onClick={() => setScheduleEnabled((value) => !value)}
          >
            {scheduleEnabled ? '定时已开启' : '定时已关闭'}
          </button>
          <label className="wb-meta flex items-center gap-2">
            每天
            <input
              type="time"
              value={scheduleTime}
              onChange={(event) => setScheduleTime(event.target.value)}
              className="wb-input px-2 py-1"
            />
          </label>
        </div>
        <label className="block space-y-1">
          <span className="wb-meta text-ink-900">扫描前缀</span>
          <input
            type="text"
            value={scanPrefix}
            onChange={(event) => setScanPrefix(event.target.value)}
            placeholder="留空则按当天日期扫描青云新合同，并与本地旧合同配对"
            className="wb-input w-full px-2.5 py-1.5"
          />
        </label>
        <p className="wb-meta">S3 密钥仍只放在 API 环境变量里。这里的前缀只给之后的定时任务使用。</p>
      </section>

      <section className="space-y-4" aria-label="告警与推送">
        <div className="space-y-1">
          <h3 className="wb-meta text-ink-900">告警与推送</h3>
          <p className="wb-meta">
            开启后，系统自动识别重要情况并邮件推送给值班收件人。发件人使用 SMTP 账号，无需单独填写。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className={alerts.enabled ? 'wb-chip wb-chip-active' : 'wb-chip'}
            onClick={() => setAlerts((prev) => ({ ...prev, enabled: !prev.enabled }))}
          >
            {alerts.enabled ? '自动告警已开启' : '自动告警已关闭'}
          </button>
          <button
            type="button"
            className={alerts.smtpUseTls ? 'wb-chip wb-chip-active' : 'wb-chip'}
            onClick={() => setAlerts((prev) => ({ ...prev, smtpUseTls: !prev.smtpUseTls }))}
          >
            {alerts.smtpUseTls ? 'STARTTLS 开' : 'STARTTLS 关'}
          </button>
          <span className="wb-meta">端口 465 时走 SSL，不依赖 STARTTLS。</span>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <label className="block space-y-1">
            <span className="wb-meta text-ink-900">SMTP 主机</span>
            <input
              type="text"
              value={alerts.smtpHost}
              onChange={(event) => setAlerts((prev) => ({ ...prev, smtpHost: event.target.value }))}
              placeholder="smtp.example.com"
              className="wb-input w-full px-2.5 py-1.5"
            />
          </label>
          <label className="block space-y-1">
            <span className="wb-meta text-ink-900">端口</span>
            <input
              type="number"
              value={alerts.smtpPort}
              onChange={(event) =>
                setAlerts((prev) => ({ ...prev, smtpPort: Number(event.target.value) || 465 }))
              }
              className="wb-input w-full px-2.5 py-1.5"
            />
          </label>
          <label className="block space-y-1">
            <span className="wb-meta text-ink-900">SMTP 账号（兼发件邮箱）</span>
            <input
              type="email"
              value={alerts.smtpUsername}
              onChange={(event) => setAlerts((prev) => ({ ...prev, smtpUsername: event.target.value }))}
              placeholder="notify@example.com"
              className="wb-input w-full px-2.5 py-1.5"
              autoComplete="off"
            />
          </label>
          <label className="block space-y-1">
            <span className="wb-meta text-ink-900">SMTP 密码</span>
            <input
              type="password"
              value={smtpPassword}
              onChange={(event) => setSmtpPassword(event.target.value)}
              placeholder={alerts.smtpPasswordSet ? '已保存，留空则不修改' : '输入 SMTP 密码'}
              className="wb-input w-full px-2.5 py-1.5"
              autoComplete="new-password"
            />
          </label>
        </div>

        <div className="space-y-2">
          <span className="wb-meta text-ink-900">值班收件人</span>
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
              className="wb-input min-w-[220px] flex-1 px-2.5 py-1.5"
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
                  className="wb-chip wb-chip-active"
                  onClick={() => removeRecipient(email)}
                  title="点击移除"
                >
                  {email} ×
                </button>
              ))
            )}
          </div>
        </div>

        <div className="space-y-1">
          <span className="wb-meta text-ink-900">系统自动识别并推送</span>
          <ul className="wb-meta list-disc space-y-0.5 pl-5">
            {AUTO_ALERT_HINTS.map((hint) => (
              <li key={hint}>{hint}</li>
            ))}
          </ul>
        </div>

        {alerts.lastResult && (
          <p className={`text-[13px] font-medium ${alerts.lastResult.ok ? 'text-ink-700' : 'text-danger'}`}>
            最近发送：{alerts.lastResult.ok ? '成功' : '失败'} · {alerts.lastResult.message}
            {alerts.lastResult.at ? ` · ${alerts.lastResult.at}` : ''}
          </p>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="wb-btn-secondary"
            onClick={() => void sendTestEmail()}
            disabled={testing || saving}
          >
            {testing ? '发送中…' : '发送测试邮件'}
          </button>
        </div>
      </section>

      {error && <p className="text-[13px] font-medium text-danger">{error}</p>}
      {savedNote && <p className="wb-meta text-ink-900">{savedNote}</p>}
      <button type="button" className="wb-btn-primary" onClick={() => void save()} disabled={saving || focusFields.length === 0}>
        {saving ? '保存中…' : '保存设置'}
      </button>
    </div>
  );
}
