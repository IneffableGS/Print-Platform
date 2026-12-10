import {
  BatchEmailAttachmentStatus,
  BatchEmailAttachmentSummary,
} from '../types/batch';

export function formatAttachmentBytes(sizeBytes: number): string {
  const safe = Number.isFinite(sizeBytes) && sizeBytes > 0 ? sizeBytes : 0;
  if (safe < 1024) return `${Math.round(safe)} B`;
  if (safe < 1024 * 1024) return `${(safe / 1024).toFixed(1)} KB`;
  return `${(safe / (1024 * 1024)).toFixed(2)} MB`;
}

export function shouldShowAttachmentSummary(attachSourceJson: boolean): boolean {
  return Boolean(attachSourceJson);
}

export interface AttachmentStatusMeta {
  label: string;
  badgeClass: string;
  isError: boolean;
}

export function getAttachmentStatusMeta(
  status: BatchEmailAttachmentStatus | string
): AttachmentStatusMeta {
  switch (status) {
    case 'ready':
      return {
        label: '已生成且匹配',
        badgeClass: 'wb-badge-success',
        isError: false,
      };
    case 'missing':
      return {
        label: '源 JSON 缺失',
        badgeClass: 'wb-badge-danger',
        isError: true,
      };
    case 'job_mismatch':
      return {
        label: '任务 ID 不匹配',
        badgeClass: 'wb-badge-danger',
        isError: true,
      };
    default:
      return {
        label: '附件生成失败',
        badgeClass: 'wb-badge-danger',
        isError: true,
      };
  }
}

export interface BatchEmailSendReadiness {
  canSend: boolean;
  verifiedMatch: boolean;
  reason: string;
}

/**
 * Pre-send verification guard:
 * - When attachSourceJson is OFF, email sending does not require a JSON attachment.
 * - When attachSourceJson is ON, sending is permitted ONLY when the backend full source
 *   JSON summary is `ready`, non-empty, and strictly matches the active batch job ID.
 */
export function evaluateBatchEmailSendReadiness(params: {
  attachSourceJson: boolean;
  expectedJobId: string | null;
  summary: BatchEmailAttachmentSummary | null;
  loading?: boolean;
}): BatchEmailSendReadiness {
  const { attachSourceJson, expectedJobId, summary, loading = false } = params;

  if (!attachSourceJson) {
    return {
      canSend: true,
      verifiedMatch: true,
      reason: '未开启源 JSON 附件，将保持原有邮件推送行为。',
    };
  }

  if (loading) {
    return {
      canSend: false,
      verifiedMatch: false,
      reason: '正在核验后端源 JSON 附件完整性，请稍候…',
    };
  }

  if (!expectedJobId) {
    return {
      canSend: false,
      verifiedMatch: false,
      reason: '尚未关联批量任务，暂无法校验源 JSON 附件。',
    };
  }

  if (!summary) {
    return {
      canSend: false,
      verifiedMatch: false,
      reason: `未获取到批量任务 ${expectedJobId} 的源 JSON 附件摘要，已阻止发送。`,
    };
  }

  if (summary.jobId !== expectedJobId || !summary.jobMatched) {
    return {
      canSend: false,
      verifiedMatch: false,
      reason: `附件关联任务（${summary.jobId || '未知'}）与当前批量任务（${expectedJobId}）不匹配，已阻止发送。`,
    };
  }

  if (summary.status !== 'ready') {
    return {
      canSend: false,
      verifiedMatch: false,
      reason:
        summary.errorMessage ||
        `源 JSON 附件状态异常（${getAttachmentStatusMeta(summary.status).label}），已阻止发送。`,
    };
  }

  if (!summary.filename || summary.sizeBytes <= 0) {
    return {
      canSend: false,
      verifiedMatch: false,
      reason: '源 JSON 附件文件名为空或大小为 0 字节，已阻止发送。',
    };
  }

  return {
    canSend: true,
    verifiedMatch: true,
    reason: `已确认附件 ${summary.filename}（${formatAttachmentBytes(summary.sizeBytes)}）与当前批量任务 ${expectedJobId} 一致，可安全附带发送。`,
  };
}
