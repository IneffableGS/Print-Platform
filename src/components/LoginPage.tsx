import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  Eye,
  EyeOff,
  HelpCircle,
  Loader2,
} from 'lucide-react';
import { AuthSession, apiJson, saveAuthSession } from '../utils/api';

interface LoginPageProps {
  onLoginSuccess: (session: AuthSession) => void;
  onBack?: () => void;
}

/**
 * 统一认证平台（SSO / OIDC / OAuth2）接入预留配置。
 * 若环境变量 VITE_SSO_AUTH_URL 已配置真实统一认证地址，点击快捷认证按钮将跳转至该认证入口；
 * 尚未配置真实服务时，展示明确提示，不伪造登录成功。
 */
const SSO_AUTH_URL =
  (import.meta.env.VITE_SSO_AUTH_URL as string | undefined)?.trim() || '';

export const LoginPage: React.FC<LoginPageProps> = ({
  onLoginSuccess,
  onBack,
}) => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [usernameError, setUsernameError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [ssoNotice, setSsoNotice] = useState<string | null>(null);
  const [supportOpen, setSupportOpen] = useState(false);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSsoRedirecting, setIsSsoRedirecting] = useState(false);

  const isBusy = isSubmitting || isSsoRedirecting;

  const handleBackClick = () => {
    if (isBusy) return;
    if (onBack) {
      onBack();
      return;
    }
    setSubmitError(null);
    setSsoNotice(null);
    setSupportOpen(false);
    if (typeof window !== 'undefined' && window.history.length > 1) {
      window.history.back();
    }
  };

  /**
   * 第三方 / 企业快捷认证入口
   * 与工号密码表单解耦，未配置 VITE_SSO_AUTH_URL 时给出清晰内网认证提示。
   */
  const handleThirdPartyAuthClick = (providerLabel: string) => {
    if (isBusy) return;
    setSubmitError(null);
    setUsernameError(null);
    setPasswordError(null);

    if (SSO_AUTH_URL) {
      setIsSsoRedirecting(true);
      setSsoNotice(null);
      window.location.assign(SSO_AUTH_URL);
      return;
    }

    setSsoNotice(
      `${providerLabel} 尚未绑定企业统一认证网关（待配置 VITE_SSO_AUTH_URL 与单点登录回调），请使用下方工号与密码登录。`
    );
  };

  /**
   * 工号与密码登录
   * 对接后端 POST /api/v1/auth/login，与数据库 users 及 sessions 表保持一致。
   */
  const handleFormSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (isBusy) return;

    setSsoNotice(null);
    setSubmitError(null);

    const trimmedUsername = username.trim();
    let hasValidationError = false;

    if (!trimmedUsername) {
      setUsernameError('请输入工号');
      hasValidationError = true;
    } else {
      setUsernameError(null);
    }

    if (!password) {
      setPasswordError('请输入密码');
      hasValidationError = true;
    } else {
      setPasswordError(null);
    }

    if (hasValidationError) {
      return;
    }

    setIsSubmitting(true);
    try {
      const { response, data } = await apiJson<{
        data?: {
          token?: string;
          username?: string;
          role?: string;
        };
        error?: {
          code?: string;
          message?: string;
        };
      }>('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          username: trimmedUsername,
          password,
        }),
      });

      if (!response.ok || !data?.data?.token) {
        const rawMsg = data?.error?.message || '';
        const friendlyMsg =
          response.status === 401 || rawMsg.includes('用户名或密码不正确')
            ? '工号或密码不正确，请核对后重试'
            : rawMsg || '登录失败，请稍后重试';
        setSubmitError(friendlyMsg);
        return;
      }

      const session: AuthSession = {
        token: data.data.token,
        username: data.data.username || trimmedUsername,
        role: data.data.role || 'reviewer',
      };
      saveAuthSession(session);
      onLoginSuccess(session);
    } catch (err) {
      setSubmitError(
        err instanceof Error
          ? err.message
          : '无法连接认证服务，请确认后端服务已启动'
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="wb-login-stage text-ink-700 font-sans antialiased">
      {/* 1. 顶部通栏悬浮极简玻璃导航栏 */}
      <header
        aria-label="登录页顶部导航"
        className="wb-login-topbar wb-enter-nav fixed inset-x-0 top-0 z-30"
      >
        <div className="relative mx-auto flex h-16 max-w-[1440px] items-center justify-between px-4 sm:px-8">
          {/* 左侧：返回按钮 (← Back) */}
          <button
            type="button"
            onClick={handleBackClick}
            disabled={isBusy}
            className="wb-btn-ghost h-9 px-3 text-[13px] font-medium text-ink-800 hover:text-brand-700"
          >
            <ArrowLeft className="w-4 h-4" strokeWidth={1.75} />
            <span>Back</span>
          </button>

          {/* 居中：品牌 Logo 与名称 */}
          <div className="pointer-events-none absolute left-1/2 -translate-x-1/2 flex items-center gap-2.5">
            <img
              src="/assets/rui-insurance-logo.jpg"
              alt="瑞众保险 RUI INSURANCE"
              className="h-7 w-auto rounded-[5px] object-contain shadow-2xs"
            />
            <span className="wb-display text-[18px] sm:text-[20px] text-ink-900 tracking-wide whitespace-nowrap">
              保险电子保单比对
            </span>
          </div>

          {/* 右侧：联系支持链接 (Contact support) */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setSupportOpen((prev) => !prev)}
              disabled={isBusy}
              aria-expanded={supportOpen}
              className="wb-btn-ghost h-9 px-3 text-[13px] font-medium text-ink-800 hover:text-brand-700"
            >
              <span>Contact support</span>
            </button>

            {supportOpen && (
              <div
                role="dialog"
                aria-label="联系技术支持"
                className="wb-glass-panel absolute right-0 top-full mt-2 z-40 w-[280px] sm:w-[310px] rounded-xl p-3.5 text-left space-y-1.5"
              >
                <div className="flex items-center gap-1.5 text-[13px] font-semibold text-ink-900">
                  <HelpCircle className="w-4 h-4 text-brand-600 shrink-0" />
                  <span>保单质检工作台技术支持</span>
                </div>
                <p className="wb-meta text-[12px] text-ink-600 leading-relaxed">
                  单机默认账号由服务端环境变量 <code className="wb-kbd">BOOTSTRAP_ADMIN_USERNAME</code> 初始化；如需重置口令或配置值班告警，请联系打印平台质检工程组。
                </p>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* 2. 居中核心玻璃拟态登录卡片 */}
      <main className="relative z-10 flex min-h-screen w-full items-center justify-center px-4 pt-20 pb-10">
        <section
          aria-label="登录表单卡片"
          className="wb-studio-frame wb-login-card wb-enter-card w-full max-w-[420px] rounded-2xl p-6 sm:p-8 space-y-5"
        >
          {/* 卡片头部：主标题 + 副标题 */}
          <header className="space-y-1.5 text-left">
            <h1 className="wb-title text-[23px] sm:text-[25px] text-ink-900 tracking-tight">
              Log in to 保险电子保单比对
            </h1>
            <p className="wb-meta text-[13px] text-ink-600">
              新旧打印平台双版本 PDF 比对、缺陷定位与验证归档工作台
            </p>
          </header>

          {/* 第三方 / 快捷登录区：3 个等宽并排的玻璃态图标按钮 */}
          <div className="space-y-2.5">
            <div
              className="grid grid-cols-3 gap-2.5"
              role="group"
              aria-label="第三方与快捷身份认证"
            >
              {/* 按钮 1：X / 企业统一认证 */}
              <button
                type="button"
                onClick={() => handleThirdPartyAuthClick('X / 企业统一认证 (SSO)')}
                disabled={isBusy}
                aria-label="通过 X 或企业统一认证登录"
                title="X / 企业统一认证 (SSO)"
                className="wb-btn-raised h-10 w-full justify-center"
              >
                {isSsoRedirecting ? (
                  <Loader2 className="w-4 h-4 animate-spin text-brand-600" />
                ) : (
                  <svg
                    viewBox="0 0 24 24"
                    className="w-4 h-4 fill-current"
                    aria-hidden="true"
                  >
                    <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
                  </svg>
                )}
              </button>

              {/* 按钮 2：Apple / 内网终端认证 */}
              <button
                type="button"
                onClick={() => handleThirdPartyAuthClick('Apple / 内网终端证书认证')}
                disabled={isBusy}
                aria-label="通过 Apple 或终端证书登录"
                title="Apple / 内网终端证书认证"
                className="wb-btn-raised h-10 w-full justify-center"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="w-4 h-4 fill-current"
                  aria-hidden="true"
                >
                  <path d="M16.365 1.43c0 1.14-.493 2.27-1.177 3.08-.744.9-1.99 1.57-2.987 1.57-.12 0-.23-.02-.3-.03-.01-.06-.04-.22-.04-.39 0-1.15.572-2.27 1.206-2.98.804-.94 2.142-1.64 3.248-1.68.03.13.05.28.05.43zm4.565 15.71c-.03.07-.463 1.58-1.518 3.12-.945 1.34-1.94 2.71-3.43 2.71-1.517 0-1.9-.88-3.63-.88-1.698 0-2.302.91-3.67.91-1.377 0-2.332-1.26-3.428-2.8-1.287-1.82-2.323-4.63-2.323-7.28 0-4.28 2.797-6.55 5.552-6.55 1.448 0 2.675.95 3.6.95.865 0 2.222-1.01 3.902-1.01.613 0 2.886.06 4.374 2.19-.13.09-2.383 1.37-2.383 4.19 0 3.26 2.854 4.42 2.955 4.45z" />
                </svg>
              </button>

              {/* 按钮 3：Google / OIDC 单点登录 */}
              <button
                type="button"
                onClick={() => handleThirdPartyAuthClick('Google / OIDC 统一身份认证')}
                disabled={isBusy}
                aria-label="通过 Google 或 OIDC 单点登录"
                title="Google / OIDC 统一身份认证"
                className="wb-btn-raised h-10 w-full justify-center"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="w-4 h-4"
                  aria-hidden="true"
                >
                  <path
                    fill="#2563EB"
                    d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                  />
                  <path
                    fill="#0A7D32"
                    d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                  />
                  <path
                    fill="#9A3412"
                    d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                  />
                  <path
                    fill="#C42323"
                    d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                  />
                </svg>
              </button>
            </div>

            {ssoNotice && (
              <div
                role="status"
                className="flex items-start gap-2 rounded-lg border border-warning-line bg-warning-soft/90 px-3 py-2 text-warning wb-meta text-[12px]"
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{ssoNotice}</span>
              </div>
            )}
          </div>

          {/* 分割线：居中的 or 文本 + 两侧半透明细线 */}
          <div
            className="flex items-center gap-3"
            role="separator"
            aria-orientation="horizontal"
          >
            <div className="h-px flex-1 bg-border-strong/80" />
            <span className="wb-meta text-[12px] text-ink-600 select-none">
              or
            </span>
            <div className="h-px flex-1 bg-border-strong/80" />
          </div>

          {/* 表单区：工号 + 密码 + 登录按钮 */}
          <form onSubmit={handleFormSubmit} noValidate className="space-y-4">
            {submitError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-danger-line bg-danger-soft/90 px-3.5 py-2.5 text-danger wb-meta text-[12px]"
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{submitError}</span>
              </div>
            )}

            {/* 工号标签与玻璃态输入框 */}
            <div className="space-y-1.5">
              <label
                htmlFor="login-employee-id"
                className="block text-[13px] font-medium text-ink-800"
              >
                工号
              </label>
              <input
                id="login-employee-id"
                name="username"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(e) => {
                  setUsername(e.target.value);
                  if (usernameError) setUsernameError(null);
                  if (submitError) setSubmitError(null);
                }}
                placeholder="请输入工号"
                disabled={isBusy}
                aria-invalid={Boolean(usernameError)}
                aria-describedby={
                  usernameError ? 'login-employee-id-error' : undefined
                }
                className={`wb-input wb-num w-full ${
                  usernameError ? 'wb-input-error' : ''
                }`}
              />
              {usernameError && (
                <p
                  id="login-employee-id-error"
                  role="alert"
                  className="wb-meta text-[12px] text-danger"
                >
                  {usernameError}
                </p>
              )}
            </div>

            {/* 密码标签与玻璃态密码输入框（支持显示/隐藏密码） */}
            <div className="space-y-1.5">
              <label
                htmlFor="login-password"
                className="block text-[13px] font-medium text-ink-800"
              >
                密码
              </label>
              <div className="relative">
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (passwordError) setPasswordError(null);
                    if (submitError) setSubmitError(null);
                  }}
                  placeholder="请输入密码"
                  disabled={isBusy}
                  aria-invalid={Boolean(passwordError)}
                  aria-describedby={
                    passwordError ? 'login-password-error' : undefined
                  }
                  className={`wb-input w-full pr-10 ${
                    passwordError ? 'wb-input-error' : ''
                  }`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  disabled={isBusy}
                  aria-label={showPassword ? '隐藏密码' : '显示密码'}
                  title={showPassword ? '隐藏密码' : '显示密码'}
                  className="absolute right-2 top-1/2 -translate-y-1/2 grid size-7 place-items-center rounded-md text-ink-600 transition-colors duration-150 hover:bg-surface-3 hover:text-ink-900 focus-visible:shadow-[var(--wb-focus)] outline-none disabled:opacity-50"
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
              {passwordError && (
                <p
                  id="login-password-error"
                  role="alert"
                  className="wb-meta text-[12px] text-danger"
                >
                  {passwordError}
                </p>
              )}
            </div>

            {/* 主操作按钮：登录（使用网站主题强调色 --color-brand-600） */}
            <div className="pt-1">
              <button
                type="submit"
                disabled={isBusy}
                className="wb-btn-primary h-10 w-full justify-center text-[14px] font-semibold"
              >
                {isSubmitting && (
                  <Loader2 className="w-4 h-4 animate-spin text-white" />
                )}
                <span>{isSubmitting ? '登录中...' : '登录'}</span>
              </button>
            </div>
          </form>
        </section>
      </main>
    </div>
  );
};
