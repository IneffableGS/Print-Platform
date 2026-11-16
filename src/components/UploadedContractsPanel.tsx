import React from 'react';
import { UploadedPdfDoc, VerificationRecord } from '../types/contract';
import { FileCode2, FileText, FolderOpen } from 'lucide-react';

interface UploadedContractsPanelProps {
  xmlFileName: string;
  xmlSize: number;
  isCustomXml: boolean;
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
  xmlFileName,
  xmlSize,
  isCustomXml,
  oldPdf,
  newPdf,
  records,
  loading,
  error,
  onRefresh,
}) => {
  const hasCurrent =
    isCustomXml || Boolean(oldPdf) || Boolean(newPdf) || Boolean(xmlFileName);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-[15px] font-medium leading-[22.5px] text-ink-900">
            上传合同
          </h2>
          <p className="mt-2 text-[13px] font-medium text-ink-600">
            查看当前工作台文件，以及已归档验证记录中的 XML / 旧平台 PDF / 新平台 PDF。
          </p>
        </div>
        <button type="button" onClick={onRefresh} className="wb-btn-secondary">
          刷新列表
        </button>
      </div>

      <section className="wb-card p-4 sm:p-5 space-y-3">
        <h3 className="text-[14px] font-medium text-ink-900">当前工作台</h3>
        {hasCurrent ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="rounded-lg bg-surface-2 p-3 space-y-1">
              <div className="flex items-center gap-2 text-[14px] font-medium text-ink-900">
                <FileCode2 className="w-4 h-4 text-brand-600" />
                承保 XML
              </div>
              <p className="text-[12px] font-medium text-ink-600 break-all">
                {xmlFileName || '未命名'} · {formatSize(xmlSize)}
              </p>
              <span className="wb-badge wb-badge-brand">
                {isCustomXml ? '已上传' : '当前载入'}
              </span>
            </div>
            <div className="rounded-lg bg-surface-2 p-3 space-y-1">
              <div className="flex items-center gap-2 text-[14px] font-medium text-ink-900">
                <FileText className="w-4 h-4 text-success" />
                旧平台 PDF
              </div>
              {oldPdf ? (
                <>
                  <p className="text-[12px] font-medium text-ink-600 break-all">
                    {oldPdf.fileName} · {oldPdf.pageCount} 页 · {formatSize(oldPdf.fileSize)}
                  </p>
                  <span className="wb-badge wb-badge-success">已上传</span>
                </>
              ) : (
                <>
                  <p className="text-[12px] font-medium text-ink-600">尚未上传</p>
                  <span className="wb-badge">待上传</span>
                </>
              )}
            </div>
            <div className="rounded-lg bg-surface-2 p-3 space-y-1">
              <div className="flex items-center gap-2 text-[14px] font-medium text-ink-900">
                <FileText className="w-4 h-4 text-danger" />
                新平台 PDF
              </div>
              {newPdf ? (
                <>
                  <p className="text-[12px] font-medium text-ink-600 break-all">
                    {newPdf.fileName} · {newPdf.pageCount} 页 · {formatSize(newPdf.fileSize)}
                  </p>
                  <span className="wb-badge wb-badge-danger">已上传</span>
                </>
              ) : (
                <>
                  <p className="text-[12px] font-medium text-ink-600">尚未上传</p>
                  <span className="wb-badge">待上传</span>
                </>
              )}
            </div>
          </div>
        ) : (
          <p className="text-[13px] font-medium text-ink-600">
            当前还没有载入合同。请到「视觉双屏」上传 XML 与 PDF。
          </p>
        )}
      </section>

      <section className="wb-card overflow-hidden">
        <div className="px-4 sm:px-5 py-4 border-b border-border-strong flex items-center gap-2">
          <FolderOpen className="w-4 h-4 text-brand-600" />
          <h3 className="text-[14px] font-medium text-ink-900">
            已归档合同文件
          </h3>
          <span className="wb-count">{records.length}</span>
        </div>

        {error ? (
          <p className="px-4 py-3 text-[13px] font-medium text-danger">{error}</p>
        ) : null}

        {loading ? (
          <p className="px-4 py-8 text-[13px] font-medium text-ink-600">加载中…</p>
        ) : records.length === 0 ? (
          <p className="px-4 py-8 text-[13px] font-medium text-ink-600">
            还没有归档记录。完成比对后点击「保存验证记录」。
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="wb-table">
              <thead>
                <tr>
                  <th>保单号</th>
                  <th>承保 XML</th>
                  <th>旧平台 PDF</th>
                  <th>新平台 PDF</th>
                  <th>归档时间</th>
                </tr>
              </thead>
              <tbody>
                {records.map((record) => (
                  <tr key={record.id}>
                    <td className="font-mono text-[12px] tabular-nums">
                      {record.policyNo}
                    </td>
                    <td className="break-all">{record.xmlFileName || '—'}</td>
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
                    <td className="font-mono text-[12px] text-ink-600 tabular-nums whitespace-nowrap">
                      {new Date(record.createdAt).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
