import React, { useMemo, useState } from 'react';
import { Check, Copy, Download, X } from 'lucide-react';
import type { PdfAiCallTrace, PdfLlmAssistResult } from '../types/pdfCompare';
import {
  AiTraceViewModel,
  LLM_ASSIST_STATUS_LABEL,
  serializeAiTraceForExport,
} from '../utils/pdfCompareHelpers';
import { GlassRadioGroup } from './GlassRadioGroup';

const PURPOSE_LABELS: Record<string, string> = {
  llm_triage: 'AI 辅助分诊',
  final_verify: 'AI 基座终验',
  extract_fallback: '缺失字段回退抽取',
  audit: '文本裁定',
  recognize: '页图识别',
};

function formatElapsed(ms: number | undefined | null): string {
  if (ms == null || !Number.isFinite(ms)) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function CopyTextButton({ text, label = '复制' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      disabled={!text}
      className="wb-btn-secondary h-7 px-2.5 text-[12px]"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1600);
        }).catch(() => setCopied(false));
      }}
    >
      {copied ? <Check className="w-3.5 h-3.5 text-success" /> : <Copy className="w-3.5 h-3.5" />}
      <span>{copied ? '已复制' : label}</span>
    </button>
  );
}

function statusLabel(llm: PdfLlmAssistResult | null): string {
  if (!llm) return '未触发';
  return LLM_ASSIST_STATUS_LABEL[llm.status] || llm.status || '未触发';
}

export function AiTraceViewer({
  view,
  loading = false,
  error = '',
}: {
  view: AiTraceViewModel | null;
  loading?: boolean;
  error?: string;
}) {
  const [tab, setTab] = useState<'structured' | 'raw'>('structured');
  const calls = view?.aiTrace || [];
  const llm = view?.llmAssist || null;
  const fv = view?.finalVerify || null;
  const exportText = useMemo(() => (view ? serializeAiTraceForExport(view) : ''), [view]);

  const downloadJson = () => {
    if (!exportText) return;
    const blob = new Blob([exportText], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `ai-trace-${view?.taskId || 'task'}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  if (loading && !view) {
    return <div className="wb-glass-well p-6 text-center wb-meta">正在读取已保存的 AI 轨迹…</div>;
  }
  if (error) {
    return (
      <div className="border border-danger-border bg-danger-soft px-4 py-3 text-[13.5px] text-danger">
        {error}
      </div>
    );
  }
  if (!view) {
    return <div className="wb-glass-well p-6 text-center wb-meta">没有可展示的 AI 轨迹。</div>;
  }

  const diffNotes = Object.entries(llm?.diffNotes || {});
  const findings = fv?.fieldFindings || [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <GlassRadioGroup
          ariaLabel="AI 返回视图切换"
          value={tab}
          onChange={setTab}
          options={[
            { value: 'structured', label: '结构化结果' },
            { value: 'raw', label: `基座原始报文 (${calls.length})` },
          ]}
        />
        <div className="flex flex-wrap items-center gap-2">
          <CopyTextButton text={exportText} label="复制 JSON" />
          <button type="button" className="wb-btn-secondary h-7 px-2.5 text-[12px]" onClick={downloadJson}>
            <Download className="w-3.5 h-3.5" />
            <span>导出 JSON</span>
          </button>
        </div>
      </div>
      <p className="wb-meta m-0 text-[12.5px]">
        只读查阅。导出内容沿用服务端已脱敏报文，并再次抹去残留的 Bearer 令牌。此处不修改裁定「{view.verdict || '—'}」。
      </p>

      {tab === 'structured' ? (
        <div className="space-y-4">
          <div className="wb-hairline-grid grid-cols-2 lg:grid-cols-4 border border-border-subtle">
            <div className="wb-hairline-cell py-3 px-4">
              <div className="wb-meta text-[12px]">分诊状态</div>
              <div className="mt-1.5 text-[14px] font-medium text-ink-900">{statusLabel(llm)}</div>
            </div>
            <div className="wb-hairline-cell py-3 px-4">
              <div className="wb-meta text-[12px]">终验方式</div>
              <div className="mt-1.5 text-[14px] font-medium text-ink-900">
                {fv ? (fv.aiUsed ? 'AI 基座终验' : '规则确定性终验') : '未执行终验'}
              </div>
            </div>
            <div className="wb-hairline-cell py-3 px-4">
              <div className="wb-meta text-[12px]">调用次数</div>
              <div className="wb-num mt-1.5 text-[17px] font-semibold text-ink-900">{calls.length}</div>
            </div>
            <div className="wb-hairline-cell py-3 px-4">
              <div className="wb-meta text-[12px]">累计耗时</div>
              <div className="wb-num mt-1.5 text-[17px] font-semibold text-ink-900">
                {formatElapsed(calls.reduce((sum, call) => sum + (Number(call.elapsedMs) || 0), 0))}
              </div>
            </div>
          </div>

          <div className="wb-glass-well p-4 space-y-3">
            <div className="text-[14px] font-medium text-ink-900">AI 辅助分析（只读建议，不改裁定）</div>
            {llm?.fallbackReason && <p className="m-0 text-[13px] text-ink-700">{llm.fallbackReason}</p>}
            {llm?.summary ? (
              <p className="m-0 whitespace-pre-wrap text-[13.5px] text-ink-800">{llm.summary}</p>
            ) : (
              <p className="m-0 wb-meta">本次没有分诊摘要。</p>
            )}
            {(llm?.clusters || []).map((cluster, index) => (
              <div key={cluster.clusterId || index} className="border border-border-subtle bg-surface-0/75 p-3 text-[13px]">
                <div className="font-medium text-ink-900">{cluster.theme || cluster.clusterId || `聚类 ${index + 1}`}</div>
                {cluster.explanation && <p className="m-0 mt-1 text-ink-700">{cluster.explanation}</p>}
                <div className="wb-mono mt-1 text-[12px] text-ink-500">
                  {(cluster.diffIds || []).join(', ') || '—'}
                </div>
              </div>
            ))}
            {diffNotes.length > 0 && (
              <div className="space-y-1">
                {diffNotes.map(([id, note]) => (
                  <div key={id} className="text-[13px] text-ink-800">
                    <span className="wb-mono text-ink-500 mr-2">{id}</span>
                    {note}
                  </div>
                ))}
              </div>
            )}
            {(llm?.conflicts || []).length > 0 && (
              <div className="border border-danger-border bg-danger-soft px-3 py-2 text-[12.5px] text-danger">
                {(llm?.conflicts || []).length} 条建议与确定性规则不一致，系统仍采信确定性裁定。
              </div>
            )}
          </div>

          {fv && (
            <div className="wb-glass-well p-4 space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[14px] font-medium text-ink-900">终验核对</span>
                <span className="wb-badge wb-badge-neutral">{fv.verdict || '—'}</span>
                <span className="wb-badge">{fv.aiUsed ? 'AI 基座终验' : '规则兜底'}</span>
              </div>
              {fv.aiError && <p className="m-0 text-[13px] text-danger">{fv.aiError}</p>}
              {fv.summary && <p className="m-0 whitespace-pre-wrap text-[13.5px] text-ink-800">{fv.summary}</p>}
              {findings.length > 0 && (
                <div className="overflow-x-auto border border-border-subtle">
                  <table className="w-full border-collapse text-left text-[13px]">
                    <thead>
                      <tr className="bg-surface-2/80 text-[12px] text-ink-600">
                        <th className="py-2 px-3 font-semibold">字段</th>
                        <th className="py-2 px-3 font-semibold">状态</th>
                        <th className="py-2 px-3 font-semibold">说明</th>
                      </tr>
                    </thead>
                    <tbody>
                      {findings.map((row, index) => (
                        <tr key={`${row.fieldKey || index}`} className="border-t border-border-subtle">
                          <td className="py-2 px-3">{row.fieldLabel || row.fieldKey || '—'}</td>
                          <td className="py-2 px-3 wb-mono">{row.status || '—'}</td>
                          <td className="py-2 px-3">{row.note || row.reason || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {calls.length === 0 ? (
            <div className="wb-glass-well p-6 text-center wb-meta">本次任务没有保存基座调用报文。</div>
          ) : (
            calls.map((call, index) => (
              <TraceCallCard key={call.callId || index} call={call} index={index} />
            ))
          )}
        </div>
      )}
    </div>
  );
}

function TraceCallCard({ call, index }: { call: PdfAiCallTrace; index: number }) {
  const purpose = PURPOSE_LABELS[call.purpose || ''] || call.purpose || call.task || '调用';
  return (
    <div className="wb-glass-well p-4 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-ink-900">#{index + 1} · {purpose}</span>
          <span className={`wb-badge ${call.ok === false ? 'wb-badge-danger' : 'wb-badge-success'}`}>
            {call.ok === false ? '调用异常' : '已记录'}
          </span>
        </div>
        <span className="wb-mono text-[12px] text-ink-500">{formatElapsed(call.elapsedMs)}</span>
      </div>
      {call.error && <p className="m-0 text-[12.5px] text-danger break-all">{call.error}</p>}
      <div className="flex items-center justify-between">
        <span className="text-[12.5px] font-medium text-ink-800">脱敏返回原文</span>
        <CopyTextButton text={call.rawResponse || ''} label="复制返回" />
      </div>
      <pre className="wb-mono m-0 max-h-64 overflow-auto whitespace-pre-wrap break-all border border-border-subtle bg-surface-2 p-3 text-[12.5px] text-ink-900">
        {call.rawResponse || '（无返回内容）'}
      </pre>
      <details className="border border-border-subtle bg-surface-0/70">
        <summary className="cursor-pointer px-3 py-2 text-[12.5px] text-ink-700">展开脱敏请求</summary>
        <pre className="wb-mono m-3 mt-0 max-h-48 overflow-auto whitespace-pre-wrap break-all border border-border-subtle bg-surface-2 p-3 text-[12.5px]">
          {call.requestPreview || '（无请求正文）'}
        </pre>
      </details>
    </div>
  );
}

export function AiTraceModal({
  open,
  title,
  view,
  loading,
  error,
  onClose,
}: {
  open: boolean;
  title: string;
  view: AiTraceViewModel | null;
  loading?: boolean;
  error?: string;
  onClose: () => void;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 wb-glass-backdrop flex items-center justify-center p-4">
      <div className="wb-glass-modal flex max-h-[86vh] w-full max-w-4xl flex-col" role="dialog" aria-modal="true" aria-label={title}>
        <div className="flex items-center justify-between gap-3 border-b border-border-subtle px-6 py-4">
          <h3 className="wb-subtitle m-0">{title}</h3>
          <button type="button" className="wb-btn-secondary h-8 w-8 p-0" aria-label="关闭 AI 返回" onClick={onClose}>
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-6">
          <AiTraceViewer view={view} loading={loading} error={error} />
        </div>
      </div>
    </div>
  );
}
