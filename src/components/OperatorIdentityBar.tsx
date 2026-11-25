import React, { useEffect, useRef, useState } from 'react';
import { Check, KeyRound, LogIn, LogOut, UserCheck, X } from 'lucide-react';
import {
  OperatorIdentity,
  formatOperatorDisplay,
  getStoredAdminToken,
  saveAdminToken,
  saveOperatorIdentity,
} from '../utils/api';

interface OperatorIdentityBarProps {
  identity: OperatorIdentity;
  onChangeIdentity: (next: OperatorIdentity) => void;
  adminTokenRequired: boolean;
  onLogout?: () => void;
  onOpenLogin?: () => void;
  authUsername?: string | null;
}

export const OperatorIdentityBar: React.FC<OperatorIdentityBarProps> = ({
  identity,
  onChangeIdentity,
  adminTokenRequired,
  onLogout,
  onOpenLogin,
  authUsername,
}) => {
  const [open, setOpen] = useState(false);
  const [nameDraft, setNameDraft] = useState(identity.name);
  const [idDraft, setIdDraft] = useState(identity.employeeId);
  const [tokenDraft, setTokenDraft] = useState(() => getStoredAdminToken());
  const [tokenNotice, setTokenNotice] = useState<string | null>(null);
  const [savedToast, setSavedToast] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setNameDraft(identity.name);
    setIdDraft(identity.employeeId);
  }, [identity]);

  useEffect(() => {
    const onRequired = () => {
      setTokenNotice('服务端已启用写操作口令校验，请填写访问口令后重试。');
      setOpen(true);
    };
    window.addEventListener('wb-admin-token-required', onRequired);
    return () => window.removeEventListener('wb-admin-token-required', onRequired);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    const onClickOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    document.addEventListener('mousedown', onClickOutside);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('mousedown', onClickOutside);
    };
  }, [open]);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const saved = saveOperatorIdentity({
      name: nameDraft,
      employeeId: idDraft,
    });
    saveAdminToken(tokenDraft);
    setTokenNotice(null);
    onChangeIdentity(saved);
    setSavedToast(true);
    window.setTimeout(() => {
      setSavedToast(false);
      setOpen(false);
    }, 350);
  };

  const hasAdminToken = Boolean(getStoredAdminToken());
  const displayLabel = formatOperatorDisplay(identity);

  return (
    <div ref={wrapRef} className="relative">
      <div className="wb-glass-well inline-flex items-center gap-1.5 rounded-full px-2.5 py-1">
        <button
          type="button"
          onClick={() => {
            setTokenDraft(getStoredAdminToken());
            setOpen((prev) => !prev);
          }}
          aria-expanded={open}
          aria-label="设置复核人身份"
          className="inline-flex h-7 items-center gap-1.5 rounded-full px-2 text-[13px] font-medium text-ink-900 transition-colors hover:bg-surface-0/75 hover:text-brand-700"
          title="点击设置当前复核人姓名与工号"
        >
          <UserCheck className="w-3.5 h-3.5 text-brand-600 shrink-0" strokeWidth={1.6} />
          <span className="max-w-[160px] truncate">{displayLabel}</span>
          {(adminTokenRequired || hasAdminToken) && (
            <KeyRound
              className={`w-3 h-3 shrink-0 ${
                hasAdminToken ? 'text-brand-600' : 'text-warning'
              }`}
              aria-hidden="true"
            />
          )}
        </button>

        {onLogout && authUsername ? (
          <button
            type="button"
            onClick={onLogout}
            className="wb-btn-ghost h-7 rounded-full px-2.5 text-[13px]"
            title={`退出账号 ${authUsername}`}
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>退出登录</span>
          </button>
        ) : onOpenLogin ? (
          <button
            type="button"
            onClick={onOpenLogin}
            className="wb-btn-ghost h-7 rounded-full px-2.5 text-[13px] text-brand-700"
            title="打开登录页面"
          >
            <LogIn className="w-3.5 h-3.5" />
            <span>登录</span>
          </button>
        ) : null}
      </div>

      {open && (
        <div
          role="dialog"
          aria-label="复核人身份设置"
          className="wb-glass-panel absolute right-0 top-full mt-2 z-40 w-[300px] sm:w-[320px] p-4 space-y-3.5"
        >
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="wb-card-title text-ink-900">当前复核人标识</div>
              <p className="wb-meta text-[12px]">
                保存在本地浏览器，随归档、删除、跑批请求记入操作审计。
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="grid size-7 place-items-center rounded-md text-ink-500 hover:bg-surface-2 hover:text-ink-900 shrink-0"
              aria-label="关闭复核人身份弹窗"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          {tokenNotice && (
            <div
              role="alert"
              className="rounded-lg border border-warning-line bg-warning-soft px-3 py-2 text-[12px] font-medium text-warning"
            >
              {tokenNotice}
            </div>
          )}

          <form onSubmit={handleSave} className="space-y-3">
            <label className="block space-y-1">
              <span className="wb-meta font-medium text-ink-900">复核人姓名</span>
              <input
                type="text"
                value={nameDraft}
                onChange={(e) => setNameDraft(e.target.value)}
                placeholder="例如：王敏"
                maxLength={60}
                className="wb-input w-full"
              />
            </label>

            <label className="block space-y-1">
              <span className="wb-meta font-medium text-ink-900">工号（选填）</span>
              <input
                type="text"
                value={idDraft}
                onChange={(e) => setIdDraft(e.target.value)}
                placeholder="例如：17018690"
                maxLength={40}
                className="wb-input wb-num w-full"
              />
            </label>

            {(adminTokenRequired || tokenNotice || hasAdminToken) && (
              <label className="block space-y-1">
                <span className="wb-meta font-medium text-ink-900 flex items-center justify-between">
                  <span>访问口令 (ADMIN_ACCESS_TOKEN)</span>
                  {hasAdminToken && (
                    <span className="text-[11px] text-brand-700 font-medium">已填写</span>
                  )}
                </span>
                <input
                  type="password"
                  value={tokenDraft}
                  onChange={(e) => setTokenDraft(e.target.value)}
                  placeholder="请输入服务端配置的访问口令"
                  autoComplete="off"
                  className="wb-input w-full"
                />
              </label>
            )}

            <div className="flex items-center justify-between gap-2 pt-1">
              {!adminTokenRequired && !tokenNotice && !hasAdminToken ? (
                <button
                  type="button"
                  onClick={() => setTokenNotice('若后端配置了 ADMIN_ACCESS_TOKEN，可在此输入访问口令。')}
                  className="wb-meta text-[12px] text-ink-500 hover:text-brand-600 underline underline-offset-2"
                >
                  配置访问口令
                </button>
              ) : (
                <span className="wb-meta text-[12px] text-ink-500">
                  {adminTokenRequired ? '口令校验已开启' : '口令为可选项'}
                </span>
              )}

              <button type="submit" className="wb-btn-primary h-8 px-3.5 text-[13px]">
                {savedToast ? (
                  <>
                    <Check className="w-3.5 h-3.5" />
                    <span>已更新</span>
                  </>
                ) : (
                  <span>保存身份</span>
                )}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
