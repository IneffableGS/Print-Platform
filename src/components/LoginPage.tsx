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
   * 对接后端 POST /api/v1/sessions，与数据库 users 及 sessions 表保持一致。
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
      }>('/api/v1/sessions', {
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
      {/* 1. 顶栏只保留返回与技术支持 */}
      <header
        aria-label="登录页顶部导航"
        className="wb-login-topbar wb-enter-nav fixed inset-x-0 top-0 z-30"
      >
        <div className="relative mx-auto flex h-16 max-w-[1440px] items-center justify-between px-4 sm:px-8">
          <button
            type="button"
            onClick={handleBackClick}
            disabled={isBusy}
            className="wb-btn-ghost h-9 px-3 text-[13px] font-medium text-ink-800 hover:text-brand-700"
          >
            <ArrowLeft className="w-4 h-4" strokeWidth={1.75} />
            <span>Back</span>
          </button>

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
          <header className="text-left">
            <h1 className="wb-display text-[25px] sm:text-[27px] leading-[1.2] text-ink-900">
              瑞智核芯•电子保单核验
            </h1>
          </header>

          <div className="space-y-2.5">
            <button
              type="button"
              onClick={() => handleThirdPartyAuthClick('统一认证平台登录')}
              disabled={isBusy}
              className="wb-btn-raised h-10 w-full"
            >
              {isSsoRedirecting && (
                <Loader2 className="w-4 h-4 animate-spin text-brand-600" />
              )}
              <span>统一认证平台登录</span>
            </button>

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
            <span className="wb-serif-en italic text-[14px] text-ink-500 select-none">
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
