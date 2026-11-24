import React from 'react';
import { UploadedPdfDoc, VerificationRecord } from '../types/contract';
import { FileText } from 'lucide-react';

interface UploadedContractsPanelProps {
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  records: VerificationRecord[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const UploadedContractsPanel: React.FC<UploadedContractsPanelProps> = ({
  oldPdf,
  newPdf,
  records,
  loading,
  error,
  onRefresh,
}) => {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1.5">
          <h2 className="wb-title">上传合同</h2>
          <p className="wb-body text-ink-600">
            当前工作台文件，以及已归档记录中的旧平台 PDF 与新平台 PDF。
          </p>
        </div>
        <button type="button" onClick={onRefresh} className="wb-btn-secondary">
          刷新列表
        </button>
      </div>

      <section className="dir-tray">
        <div className="dir-sheet wb-studio-frame wb-sheet-pad space-y-4">
          <h3 className="wb-subtitle">当前工作台</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="wb-glass-kpi wb-feature-card space-y-2.5">
              <div className="wb-eyebrow">01 · Baseline PDF</div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 wb-card-title text-ink-900">
                  <FileText className="w-4 h-4 text-ink-500" strokeWidth={1.4} />
                  旧平台 PDF
                </div>
                {oldPdf ? (
                  <span className="wb-badge wb-badge-brand">已上传</span>
                ) : (
                  <span className="wb-badge">待上传</span>
                )}
              </div>
              {oldPdf ? (
                <p className="wb-data text-[12px] text-ink-700 break-all">
                  {oldPdf.fileName} · {oldPdf.pageCount} 页 · {formatSize(oldPdf.fileSize)}
                </p>
              ) : (
                <p className="wb-meta">尚未上传</p>
              )}
            </div>
            <div className="wb-glass-kpi wb-feature-card space-y-2.5">
              <div className="wb-eyebrow">02 · Candidate PDF</div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 wb-card-title text-ink-900">
                  <FileText className="w-4 h-4 text-ink-500" strokeWidth={1.4} />
                  新平台 PDF
                </div>
                {newPdf ? (
                  <span className="wb-badge wb-badge-brand">已上传</span>
                ) : (
                  <span className="wb-badge">待上传</span>
                )}
              </div>
              {newPdf ? (
                <p className="wb-data text-[12px] text-ink-700 break-all">
                  {newPdf.fileName} · {newPdf.pageCount} 页 · {formatSize(newPdf.fileSize)}
                </p>
              ) : (
                <p className="wb-meta">尚未上传</p>
              )}
            </div>
          </div>
        </div>
      </section>

      <section className="dir-tray">
        <div className="dir-sheet wb-studio-frame overflow-hidden">
          <div className="px-5 py-4 border-b border-border-strong/75 flex items-center justify-between gap-2">
            <h3 className="wb-subtitle">已归档合同文件</h3>
            <span className="wb-badge wb-num">{records.length}</span>
          </div>

          {error ? (
            <p className="px-5 py-3 text-[13px] font-medium text-danger">{error}</p>
          ) : null}

          {loading ? (
            <p className="px-5 py-8 wb-meta">加载中…</p>
          ) : records.length === 0 ? (
            <p className="px-5 py-8 wb-meta">
              还没有归档记录。完成比对后点击「保存验证记录」。
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="wb-table">
                <thead>
                  <tr>
                    <th>保单合同号</th>
                    <th>旧平台 PDF</th>
                    <th>新平台 PDF</th>
                    <th>归档时间</th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((record) => (
                    <tr key={record.id}>
                      <td className="wb-data font-medium text-ink-900">
                        {record.policyNo || '—'}
                      </td>
                      <td className="break-all">
                        {record.oldPdfFileName
                          ? `${record.oldPdfFileName}（${record.oldPdfPageCount} 页）`
                          : '—'}
                      </td>
                      <td className="break-all">
                        {record.newPdfFileName
                          ? `${record.newPdfFileName}（${record.newPdfPageCount} 页）`
                          : '—'}
                      </td>
                      <td className="wb-data text-ink-600 whitespace-nowrap">
                        {new Date(record.createdAt).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
};
