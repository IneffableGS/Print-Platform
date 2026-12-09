import React, { useMemo, useState } from 'react';
import { Check, Copy, Download, RefreshCw, X } from 'lucide-react';
import type { AiCallTraceItem, AiTraceBundle } from '../types';
import type { AiTraceViewModel } from '../utils/pdfCompareHelpers';
import { GlassRadioGroup } from './DesignPrimitives';

const LLM_STATUS_META: Record<string, { label: string; cls: string }> = {
  completed: { label: '已完成', cls: 'wb-badge-success' },
  skipped_no_complex_diffs: { label: '无需语义分诊', cls: 'wb-badge-neutral' },
  disabled_by_task: { label: '本次任务已关闭', cls: 'wb-badge-neutral' },
  disabled_by_setting: { label: '系统设置已关闭', cls: 'wb-badge-neutral' },
  degraded_unconfigured: { label: '未配置降级', cls: 'wb-badge-neutral' },
  degraded_timeout: { label: '超时降级', cls: 'wb-badge-danger' },
  degraded_error: { label: '异常降级', cls: 'wb-badge-danger' },
};

const PURPOSE_LABELS: Record<string, string> = {
  llm_triage: 'AI 辅助分诊（llm_triage）',
  extract_fallback: '缺失字段回退抽取（extract_fallback）',
  final_verify: 'AI 基座终验（final_verify）',
  semantic_verify: '语义措辞复核（semantic_verify）',
  audit: '文本裁定场景（audit）',
  recognize: '页图识别场景（recognize）',
};

function formatElapsed(ms: number | undefined | null): string {
  if (ms == null || !Number.isFinite(ms)) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function CopyTextButton({ text, label = '复制' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      disabled={!text}
      className="wb-btn-secondary h-7 px-2.5 text-[12px]"
    >
      {copied ? <Check className="w-3.5 h-3.5 text-success" /> : <Copy className="w-3.5 h-3.5" />}
      <span>{copied ? '已复制' : label}</span>
    </button>
  );
}

function collectNormalizedCalls(bundle: AiTraceBundle | null): AiCallTraceItem[] {
  if (!bundle) return [];
  const calls: AiCallTraceItem[] = [];
  const seen = new Set<string>();

  const pushUnique = (item: AiCallTraceItem) => {
    const key = item.callId || `${item.purpose}:${item.calledAt}:${calls.length}`;
    if (seen.has(key)) return;
    seen.add(key);
    calls.push(item);
  };

  for (const c of bundle.aiTrace || []) {
    if (c && typeof c === 'object') pushUnique(c);
  }
  for (const c of bundle.llmAssist?.aiCalls || []) {
    if (c && typeof c === 'object') pushUnique(c);
  }
  if (bundle.finalVerify?.aiTrace) {
    pushUnique(bundle.finalVerify.aiTrace);
  }

  // Fallback synthesis if older payload only carries rawRequest/rawResponse directly
  if (calls.length === 0) {
    if (bundle.llmAssist && (bundle.llmAssist.rawRequest || bundle.llmAssist.rawResponse)) {
      pushUnique({
        callId: 'llm_assist_primary',
        purpose: 'llm_triage',
        task: 'audit',
        sceneDomain: '',
        sceneVersion: bundle.llmAssist.modelVersion || '1.0',
        model: bundle.llmAssist.model || '',
        title: 'AI 辅助分诊',
        calledAt: bundle.llmAssist.calledAt || '',
        elapsedMs: bundle.llmAssist.elapsedMs || 0,
        ok: bundle.llmAssist.status === 'completed',
        error: bundle.llmAssist.fallbackReason || '',
        promptChars: (bundle.llmAssist.rawRequest || '').length,
        requestPreview: bundle.llmAssist.rawRequest || '',
        responseChars: (bundle.llmAssist.rawResponse || '').length,
        rawResponse: bundle.llmAssist.rawResponse || '',
      });
    }
    if (bundle.finalVerify && (bundle.finalVerify.rawRequest || bundle.finalVerify.rawResponse)) {
      pushUnique({
        callId: 'final_verify_primary',
        purpose: 'final_verify',
        task: 'audit',
        sceneDomain: '',
        sceneVersion: '1.0',
        model: bundle.finalVerify.model || '',
        title: 'AI 基座终验',
        calledAt: bundle.finalVerify.calledAt || '',
        elapsedMs: bundle.finalVerify.elapsedMs || 0,
        ok: Boolean(bundle.finalVerify.aiUsed),
        error: bundle.finalVerify.aiError || '',
        promptChars: (bundle.finalVerify.rawRequest || '').length,
        requestPreview: bundle.finalVerify.rawRequest || '',
        responseChars: (bundle.finalVerify.rawResponse || '').length,
        rawResponse: bundle.finalVerify.rawResponse || '',
      });
    }
  }

  return calls;
}

function viewToBundle(view: AiTraceViewModel | null | undefined): AiTraceBundle | null {
  if (!view) return null;
  return {
    taskId: view.taskId,
    documentType: view.documentType,
    verdict: view.verdict,
    llmAssist: (view.llmAssist as AiTraceBundle['llmAssist']) || null,
    finalVerify: (view.finalVerify as AiTraceBundle['finalVerify']) || null,
    aiTrace: (view.aiTrace || []) as AiTraceBundle['aiTrace'],
  };
}

export function AiTraceViewer({
  bundle = null,
  view = null,
  loading = false,
  error = '',
  onRefresh,
  statementFallback,
}: {
  bundle?: AiTraceBundle | null;
  view?: AiTraceViewModel | null;
  loading?: boolean;
  error?: string;
  onRefresh?: () => void;
  statementFallback?: string;
}) {
  const resolved = bundle ?? viewToBundle(view);
  const [tab, setTab] = useState<'structured' | 'raw'>('structured');

  const calls = useMemo(() => collectNormalizedCalls(resolved), [resolved]);
  const llm = resolved?.llmAssist || null;
  const fv = resolved?.finalVerify || null;

  const llmStatusMeta = llm
    ? LLM_STATUS_META[llm.status] || { label: llm.status, cls: 'wb-badge-neutral' }
    : { label: '未触发', cls: 'wb-badge-neutral' };

  const totalElapsedMs = useMemo(() => {
    if (calls.length > 0) {
      return calls.reduce((acc, c) => acc + (Number(c.elapsedMs) || 0), 0);
    }
    return (Number(llm?.elapsedMs) || 0) + (Number(fv?.elapsedMs) || 0);
  }, [calls, llm, fv]);

  const exportFullJson = () => {
    if (!resolved) return;
    const blob = new Blob([JSON.stringify(resolved, null, 2)], {
      type: 'application/json;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const idPart = resolved.taskId || resolved.itemId || resolved.recordId || 'ai-trace';
    a.download = `ai-trace-${idPart}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && !resolved) {
    return (
      <div className="wb-glass-well p-6 text-center text-[13.5px] text-ink-600">
        正在加载 AI 基座返回结果与原始调用报文…
      </div>
    );
  }

  if (error) {
    return (
      <div className="border border-danger-border bg-danger-soft px-4 py-3 text-[13.5px] text-danger flex items-center justify-between gap-3">
        <span>加载 AI 返回结果失败：{error}</span>
        {onRefresh && (
          <button type="button" onClick={onRefresh} className="wb-btn-secondary h-8 px-3 text-[12.5px]">
            重试
          </button>
        )}
      </div>
    );
  }

  const diffNoteEntries = Object.entries(llm?.diffNotes || {});
  const clusters = llm?.clusters || [];
  const suggestions = llm?.suggestions || [];
  const conflicts = llm?.conflicts || [];
  const candidates = llm?.extractedCheckCandidates || [];
  const fieldFindings = fv?.fieldFindings || [];

  return (
    <div className="space-y-4">
      {/* Top Toolbar */}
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
          {resolved && (
            <CopyTextButton text={JSON.stringify(resolved, null, 2)} label="复制全部 JSON" />
          )}
          {resolved && (
            <button
              type="button"
              onClick={exportFullJson}
              className="wb-btn-secondary h-7 px-2.5 text-[12px]"
            >
              <Download className="w-3.5 h-3.5" />
              <span>导出 JSON</span>
            </button>
          )}
          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="wb-btn-secondary h-7 px-2.5 text-[12px]"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>刷新</span>
            </button>
          )}
        </div>
      </div>

      {/* 4-cell Summary Hairline Band */}
      <div className="wb-hairline-grid grid-cols-2 lg:grid-cols-4 border border-border-subtle bg-surface-0/70">
        <div className="wb-hairline-cell py-3 px-4">
          <div className="wb-meta text-[12px]">AI 辅助分诊状态</div>
          <div className="mt-1.5 flex items-center gap-2">
            <span className={`wb-badge ${llmStatusMeta.cls}`}>{llmStatusMeta.label}</span>
          </div>
        </div>
        <div className="wb-hairline-cell py-3 px-4">
          <div className="wb-meta text-[12px]">终验执行方式</div>
          <div className="mt-1.5 flex items-center gap-2">
            <span className={`wb-badge ${fv?.aiUsed ? 'wb-badge-brand' : 'wb-badge-neutral'}`}>
              {fv ? (fv.aiUsed ? 'AI 基座终验' : '规则确定性终验') : '未执行终验'}
            </span>
          </div>
        </div>
        <div className="wb-hairline-cell py-3 px-4">
          <div className="wb-meta text-[12px]">基座调用次数</div>
          <div className="wb-num text-[17px] font-semibold text-ink-900 mt-1">{calls.length} 次</div>
        </div>
        <div className="wb-hairline-cell py-3 px-4">
          <div className="wb-meta text-[12px]">AI 累计耗时</div>
          <div className="wb-num text-[17px] font-semibold text-ink-900 mt-1">
            {formatElapsed(totalElapsedMs)}
          </div>
        </div>
      </div>

      {tab === 'structured' ? (
        <div className="space-y-4">
          {/* Block A: Read-only Batch LLM Triage Assist */}
          <div className="wb-glass-well p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="wb-card-title text-[14.5px]">AI 辅助分析（只读建议，不覆盖确定性裁定）</span>
                <span className={`wb-badge ${llmStatusMeta.cls}`}>{llmStatusMeta.label}</span>
                {llm?.model && (
                  <span className="wb-mono text-[12px] text-ink-500">
                    模型：{llm.model}
                    {llm.modelVersion ? ` v${llm.modelVersion}` : ''}
                  </span>
                )}
              </div>
              {llm?.calledAt && (
                <span className="wb-mono text-[12px] text-ink-400">
                  {new Date(llm.calledAt).toLocaleString('zh-CN')}
                </span>
              )}
            </div>

            {llm?.fallbackReason && (
              <div
                className={`px-3.5 py-2.5 border text-[13px] ${
                  llm.status === 'degraded_error' || llm.status === 'degraded_timeout'
                    ? 'border-danger-border bg-danger-soft text-danger'
                    : 'border-border-subtle bg-surface-0/70 text-ink-700'
                }`}
              >
                <span className="font-medium">降级 / 跳过说明：</span>
                {llm.fallbackReason}
              </div>
            )}

            {llm?.summary ? (
              <div className="bg-surface-0/75 border border-border-subtle p-3 text-[13.5px] text-ink-800 space-y-1">
                <div className="wb-meta text-[12px]">AI 语义总结</div>
                <p className="m-0 whitespace-pre-wrap">{llm.summary}</p>
              </div>
            ) : !llm?.fallbackReason && statementFallback ? (
              <p className="m-0 text-[13.5px] text-ink-700">{statementFallback}</p>
            ) : !llm ? (
              <p className="m-0 wb-meta text-[13px]">
                本次比对未产生 AI 辅助分诊记录（可能已关闭 AI 辅助、无复杂差异，或为历史归档任务）。
              </p>
            ) : null}

            {llm?.inputScope && (
              <div className="wb-mono text-[12px] text-ink-500 flex flex-wrap gap-x-4 gap-y-1">
                <span>
                  送检差异：{llm.inputScope.diffCountSent ?? 0} / {llm.inputScope.diffCountTotal ?? 0} 条
                </span>
                {llm.inputScope.policyId && <span>文档策略：{llm.inputScope.policyId}</span>}
                {llm.promptHash && <span>Prompt Hash：{llm.promptHash.slice(0, 12)}</span>}
              </div>
            )}

            {clusters.length > 0 && (
              <div className="space-y-2">
                <div className="text-[13px] font-semibold text-ink-900">差异归类聚类 ({clusters.length})</div>
                <div className="space-y-2">
                  {clusters.map((c) => (
                    <div
                      key={c.clusterId}
                      className="bg-surface-0/75 border border-border-subtle p-3 text-[13px] space-y-1"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-ink-900">
                          [{c.clusterId}] {c.theme || '未命名聚类'}
                        </span>
                        <span className="wb-mono text-[12px] text-ink-500">
                          关联差异：{c.diffIds.join(', ') || '—'}
                        </span>
                      </div>
                      {c.explanation && <p className="m-0 text-ink-700">{c.explanation}</p>}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {diffNoteEntries.length > 0 && (
              <div className="space-y-2">
                <div className="text-[13px] font-semibold text-ink-900">
                  逐条差异语义备注 ({diffNoteEntries.length})
                </div>
                <div className="border border-border-subtle overflow-x-auto bg-surface-0/75">
                  <table className="w-full border-collapse text-left text-[13px]">
                    <thead>
                      <tr className="bg-surface-2/80 border-b border-border-strong text-[12px] text-ink-600">
                        <th className="py-2 px-3 font-semibold w-36">差异 ID</th>
                        <th className="py-2 px-3 font-semibold">AI 语义备注</th>
                      </tr>
                    </thead>
                    <tbody>
                      {diffNoteEntries.map(([diffId, note]) => (
                        <tr key={diffId} className="border-b border-border-subtle">
                          <td className="py-2 px-3 wb-mono text-[12.5px] text-ink-800">{diffId}</td>
                          <td className="py-2 px-3 text-ink-700">{note}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {suggestions.length > 0 && (
              <div className="space-y-2">
                <div className="text-[13px] font-semibold text-ink-900">
                  AI 补充核对建议（非权威，仅供参考 · {suggestions.length}）
                </div>
                <div className="space-y-1.5">
                  {suggestions.map((s, idx) => (
                    <div
                      key={`${s.claim}-${idx}`}
                      className="bg-surface-0/75 border border-border-subtle p-3 text-[13px] space-y-1"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`wb-badge ${s.quoteVerified ? 'wb-badge-success' : 'wb-badge-neutral'}`}>
                          {s.quoteVerified ? '原文引证已校验' : '未匹配原文引证'}
                        </span>
                        <span className="wb-badge wb-badge-neutral">
                          {s.side === 'old' ? '基准文档' : '目标文档'} · 建议风险 {s.suggestedRisk}
                        </span>
                      </div>
                      <div className="text-ink-900">{s.claim}</div>
                      {s.quote && <div className="wb-mono text-[12px] text-ink-500">引文：{s.quote}</div>}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {candidates.length > 0 && (
              <div className="space-y-2">
                <div className="text-[13px] font-semibold text-ink-900">
                  缺失字段回退抽取候选 ({candidates.length})
                </div>
                <div className="space-y-1.5">
                  {candidates.map((cand, idx) => (
                    <div
                      key={`${cand.fieldKey}-${idx}`}
                      className="bg-surface-0/75 border border-border-subtle px-3 py-2 text-[12.5px] flex flex-wrap items-center justify-between gap-2"
                    >
                      <span className="font-medium text-ink-900">
                        {cand.fieldKey}（{cand.side === 'old' ? '基准文档' : '目标文档'}）
                      </span>
                      <span className="wb-mono text-ink-700">{cand.quote}</span>
                      <span
                        className={`wb-badge ${
                          cand.quoteVerified ? 'wb-badge-success' : 'wb-badge-neutral'
                        }`}
                      >
                        {cand.quoteVerified ? '精确引证命中' : 'AI 候选建议'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {conflicts.length > 0 && (
              <div className="space-y-2">
                <div className="text-[13px] font-semibold text-danger">
                  AI 意见与确定性规则冲突记录（已按确定性护栏保留 · {conflicts.length}）
                </div>
                <div className="space-y-1.5">
                  {conflicts.map((cf, idx) => (
                    <div
                      key={`${cf.diffId}-${idx}`}
                      className="border border-danger-border bg-danger-soft px-3 py-2 text-[12.5px] text-danger"
                    >
                      <span className="wb-mono font-medium mr-2">{cf.diffId}</span>
                      <span>AI 认为：{cf.llmClaim}</span>
                      {cf.deterministicRisk && (
                        <span className="ml-2">（确定性风险：{cf.deterministicRisk}，以确定性为准）</span>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Block B: Final Verify (Batch / Archived Record) */}
          {fv && (
            <div className="wb-glass-well p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="wb-card-title text-[14.5px]">终验核对结论（finalVerify）</span>
                  <span
                    className={`wb-badge ${
                      fv.verdict === 'PASS'
                        ? 'wb-badge-success'
                        : fv.verdict === 'FAIL'
                          ? 'wb-badge-danger'
                          : 'wb-badge-neutral'
                    }`}
                  >
                    {fv.verdict || '—'}
                  </span>
                  <span className={`wb-badge ${fv.aiUsed ? 'wb-badge-brand' : 'wb-badge-neutral'}`}>
                    {fv.aiUsed ? 'AI 基座终验' : `规则兜底 (${fv.engine || 'rules'})`}
                  </span>
                </div>
                {fv.calledAt && (
                  <span className="wb-mono text-[12px] text-ink-400">
                    {new Date(fv.calledAt).toLocaleString('zh-CN')} · {formatElapsed(fv.elapsedMs)}
                  </span>
                )}
              </div>

              {fv.aiError && (
                <div className="border border-danger-border bg-danger-soft px-3.5 py-2.5 text-[13px] text-danger break-all">
                  <span className="font-semibold">AI 终验报错（已降级规则兜底）：</span>
                  {fv.aiError}
                </div>
              )}

              {fv.summary && (
                <div className="bg-surface-0/75 border border-border-subtle p-3 text-[13.5px] text-ink-800 whitespace-pre-wrap">
                  {fv.summary}
                </div>
              )}

              {fv.legacySnapshot && (
                <div className="wb-meta text-[12.5px]">
                  提示：该记录为历史批次归档快照，仅保留终验摘要；新执行的批量任务会自动保存完整的 AI 逐字段核验明细与基座原始报文。
                </div>
              )}

              {fieldFindings.length > 0 && (
                <div className="border border-border-subtle overflow-x-auto bg-surface-0/75">
                  <table className="w-full border-collapse text-left text-[13px]">
                    <thead>
                      <tr className="bg-surface-2/80 border-b border-border-strong text-[12px] text-ink-600">
                        <th className="py-2 px-3 font-semibold">字段</th>
                        <th className="py-2 px-3 font-semibold w-36">状态</th>
                        <th className="py-2 px-3 font-semibold">核验说明</th>
                      </tr>
                    </thead>
                    <tbody>
                      {fieldFindings.map((ff, idx) => (
                        <tr key={`${ff.fieldKey || ff.fieldLabel || idx}-${idx}`} className="border-b border-border-subtle">
                          <td className="py-2 px-3 font-medium text-ink-900">
                            {ff.fieldLabel || ff.fieldKey || '—'}
                          </td>
                          <td className="py-2 px-3">
                            <span
                              className={`wb-badge ${
                                ff.status === 'MATCH' || ff.status === 'match' || ff.exempted
                                  ? 'wb-badge-success'
                                  : ff.status === 'DIFF' ||
                                      ff.status === 'NEW_PLATFORM_ERR' ||
                                      ff.status === 'BOTH_DIFF' ||
                                      ff.status === 'diff'
                                    ? 'wb-badge-danger'
                                    : 'wb-badge-neutral'
                              }`}
                            >
                              {ff.status || '—'}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-ink-700">{ff.note || ff.reason || '—'}</td>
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
        /* Raw Request / Response Trace Tab */
        <div className="space-y-4">
          {calls.length === 0 ? (
            <div className="wb-glass-well p-6 text-center space-y-1.5">
              <div className="text-[14px] font-medium text-ink-900">本次任务暂无 AI 基座调用报文</div>
              <p className="wb-meta m-0 text-[13px]">
                {llm?.fallbackReason ||
                  '可能原因：AI 辅助开关未启用、文档无复杂差异已跳过调用、或服务端尚未配置内网 AI 基座环境变量（MODEL_BASE_URL / MODEL_CLIENT_KEY / MODEL_CLIENT_SEC）。'}
              </p>
            </div>
          ) : (
            calls.map((call, idx) => (
              <div key={call.callId || idx} className="wb-glass-well p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink-900 text-[14px]">
                      #{idx + 1} · {PURPOSE_LABELS[call.purpose] || call.purpose || call.task}
                    </span>
                    <span className={`wb-badge ${call.ok ? 'wb-badge-success' : 'wb-badge-danger'}`}>
                      {call.ok ? '调用成功' : '调用异常'}
                    </span>
                    {call.sceneDomain && (
                      <span className="wb-badge wb-badge-neutral wb-mono">
                        domain={call.sceneDomain} v{call.sceneVersion || '1.0'}
                      </span>
                    )}
                    {call.model && (
                      <span className="wb-mono text-[12px] text-ink-500">{call.model}</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="wb-mono text-[12px] text-ink-500">
                      {formatElapsed(call.elapsedMs)} · 请求 {call.promptChars} 字 / 返回 {call.responseChars} 字
                    </span>
                    <CopyTextButton text={JSON.stringify(call, null, 2)} label="复制调用 JSON" />
                  </div>
                </div>

                {call.error && (
                  <div className="border border-danger-border bg-danger-soft px-3 py-2 text-[12.5px] text-danger break-all">
                    异常信息：{call.error}
                  </div>
                )}

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[12.5px] font-semibold text-ink-800">
                      基座原始返回内容（data.content，已脱敏）
                    </span>
                    <CopyTextButton text={call.rawResponse || ''} label="复制返回原文" />
                  </div>
                  <pre className="wb-mono bg-surface-2 border border-border-subtle p-3 max-h-64 overflow-auto text-[12.5px] leading-relaxed text-ink-900 m-0 whitespace-pre-wrap break-all">
                    {call.rawResponse || '（无返回内容）'}
                  </pre>
                </div>

                <details className="border border-border-subtle bg-surface-0/70">
                  <summary className="px-3 py-2 cursor-pointer text-[12.5px] font-medium text-ink-700 select-none flex items-center justify-between">
                    <span>展开查看发送给基座的脱敏请求 Prompt（{call.promptChars} 字符）</span>
                  </summary>
                  <div className="p-3 pt-0 space-y-2">
                    <div className="flex justify-end">
                      <CopyTextButton text={call.requestPreview || ''} label="复制 Prompt" />
                    </div>
                    <pre className="wb-mono bg-surface-2 border border-border-subtle p-3 max-h-64 overflow-auto text-[12.5px] leading-relaxed text-ink-800 m-0 whitespace-pre-wrap break-all">
                      {call.requestPreview || '（无请求正文）'}
                    </pre>
                  </div>
                </details>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

export function AiTraceModal({
  open,
  title,
  subtitle,
  bundle = null,
  view = null,
  loading,
  error,
  onRefresh,
  onClose,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  bundle?: AiTraceBundle | null;
  view?: AiTraceViewModel | null;
  loading?: boolean;
  error?: string;
  onRefresh?: () => void;
  onClose: () => void;
}) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 wb-glass-backdrop flex items-center justify-center p-4">
      <div className="wb-glass-modal w-full max-w-4xl max-h-[86vh] flex flex-col">
        <div className="px-6 py-4 border-b border-border-subtle flex items-center justify-between gap-4">
          <div className="min-w-0">
            <h3 className="wb-subtitle m-0 truncate">{title}</h3>
            {subtitle && <p className="wb-meta m-0 mt-0.5 text-[13px] truncate">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭 AI 返回结果弹窗"
            className="wb-btn-secondary h-8 w-8 p-0 shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6">
          <AiTraceViewer
            bundle={bundle}
            view={view}
            loading={loading}
            error={error}
            onRefresh={onRefresh}
          />
        </div>

        <div className="px-6 py-3.5 border-t border-border-subtle flex items-center justify-between text-[12.5px]">
          <span className="wb-meta">
            敏感凭证已自动脱敏；服务端日志同样以 <span className="wb-mono">[AI_SCENE_TRACE]</span> 持久化记录。
          </span>
          <button type="button" onClick={onClose} className="wb-btn-secondary h-8 px-4 text-[13px]">
            关闭
          </button>
        </div>
      </div>
    </div>
  );
}
