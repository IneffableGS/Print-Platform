import React, { useState } from 'react';
import {
  AlertTriangle,
  Eye,
  EyeOff,
  Loader2,
  ShieldCheck,
} from 'lucide-react';
import { AuthSession, apiJson, saveAuthSession } from '../utils/api';

interface LoginPageProps {
  onLoginSuccess: (session: AuthSession) => void;
}

/**
 * 统一认证平台（SSO / OIDC / OAuth2）接入预留配置。
 * 若环境变量 VITE_SSO_AUTH_URL 已配置真实统一认证地址，点击「统一认证平台」将跳转至该认证入口；
 * 尚未配置真实服务时，展示明确提示，不伪造登录成功。
 */
const SSO_AUTH_URL = (
  import.meta.env.VITE_SSO_AUTH_URL as string | undefined
)?.trim() || '';

export const LoginPage: React.FC<LoginPageProps> = ({ onLoginSuccess }) => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [usernameError, setUsernameError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [ssoNotice, setSsoNotice] = useState<string | null>(null);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSsoRedirecting, setIsSsoRedirecting] = useState(false);

  /**
   * 独立交互入口 1：统一认证平台登录
   * 与工号密码表单完全解耦，不走本地 /api/v1/auth/login，也不模拟成功。
   */
  const handleUnifiedAuthClick = () => {
    setSubmitError(null);
    setUsernameError(null);
    setPasswordError(null);

    if (SSO_AUTH_URL) {
      setIsSsoRedirecting(true);
      setSsoNotice(null);
      window.location.assign(SSO_AUTH_URL);
      return;
    }

    // TODO(SSO): 接入企业统一认证平台（配置 VITE_SSO_AUTH_URL 并对接后端 OAuth2/CAS 回调换取 sessions.token）
    setSsoNotice(
      '统一认证平台尚未接入真实认证服务（待配置 VITE_SSO_AUTH_URL 与单点登录回调），请使用下方工号与密码登录。'
    );
  };

  /**
   * 独立交互入口 2：工号与密码登录
   * 对接后端 POST /api/v1/auth/login，与数据库 users (username, password_hash, role) 及 sessions 表保持一致。
   */
  const handleFormSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (isSubmitting || isSsoRedirecting) return;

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
    <div className="min-h-screen w-full bg-transparent relative text-ink-700 font-sans antialiased grid grid-cols-1 lg:grid-cols-2">
      {/* 左侧：品牌展示区（桌面端左右分栏，移动端自动隐藏转为单栏） */}
      <aside
        aria-label="品牌展示区"
        className="wb-login-brand hidden lg:flex flex-col items-center justify-center p-12 select-none"
      >
        {/* 低对比度几何弧线与网格装饰，增强质感且不喧宾夺主 */}
        <svg
          aria-hidden="true"
          viewBox="0 0 800 800"
          fill="none"
          className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-25"
        >
          <path
            d="M-120 620 C 140 500, 420 680, 920 340"
            stroke="url(#login-arc-1)"
            strokeWidth="1.5"
          />
          <path
            d="M-80 220 C 240 380, 520 120, 880 280"
            stroke="url(#login-arc-2)"
            strokeWidth="1"
          />
          <circle
            cx="650"
            cy="160"
            r="240"
            stroke="url(#login-arc-2)"
            strokeWidth="1"
          />
          <defs>
            <linearGradient id="login-arc-1" x1="0" y1="0" x2="800" y2="800" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#3b82f6" stopOpacity="0" />
              <stop offset="50%" stopColor="#60a5fa" stopOpacity="0.65" />
              <stop offset="100%" stopColor="#1d4ed8" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="login-arc-2" x1="800" y1="0" x2="0" y2="800" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#93c5fd" stopOpacity="0" />
              <stop offset="50%" stopColor="#3b82f6" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#1e3a8a" stopOpacity="0" />
            </linearGradient>
          </defs>
        </svg>

        {/* 深色磨砂玻璃品牌卡 */}
        <div className="wb-enter-card relative z-10 flex items-center justify-center gap-4 rounded-2xl border border-white/20 bg-white/10 px-7 py-6 backdrop-blur-md shadow-[0_20px_50px_-12px_rgba(0,0,0,0.45)]">
          <div className="flex h-[52px] items-center rounded-lg bg-white/95 px-3 shadow-sm shrink-0">
            <img
              src="/assets/rui-insurance-logo.jpg"
              alt="瑞众保险 RUI INSURANCE"
              className="h-9 w-auto object-contain"
            />
          </div>
          <div className="min-w-0">
            <div className="wb-line-mask">
              <div className="wb-display wb-enter-line text-[26px] text-white tracking-wide">
                保险电子保单比对
              </div>
            </div>
            <div className="wb-line-mask mt-1">
              <p className="wb-tagline wb-enter-line-delay text-white/80">
                双版比对 · 智能核验 · 归档溯源
              </p>
            </div>
          </div>
        </div>
      </aside>

      {/* 右侧：透光玻璃登录表单区 */}
      <main className="relative z-10 flex min-h-screen flex-col items-center justify-center bg-transparent px-5 py-8 sm:px-10">
        <div className="wb-studio-frame wb-enter-card w-full max-w-[420px] wb-glass-panel rounded-2xl p-6 sm:p-9 space-y-6">
          {/* 移动端顶部紧凑品牌标识（仅在小屏单栏时展示） */}
          <div className="flex items-center justify-center gap-3 pb-2 lg:hidden">
            <img
              src="/assets/rui-insurance-logo.jpg"
              alt="瑞众保险 RUI INSURANCE"
              className="h-10 w-auto rounded object-contain"
            />
            <span className="wb-display text-[20px] text-ink-900">保险电子保单比对</span>
          </div>

          {/* 登录标题与欢迎语 */}
          <header className="text-center space-y-2">
            <h1 className="wb-title text-[24px] text-ink-900">登录</h1>
            <p className="wb-meta text-ink-600">
              欢迎使用系统，请登录后继续。
            </p>
          </header>

          {/* 身份认证入口：统一认证平台（独立按钮） */}
          <div className="space-y-2">
            <button
              type="button"
              onClick={handleUnifiedAuthClick}
              disabled={isSubmitting || isSsoRedirecting}
              className="wb-btn-raised h-10 w-full justify-center gap-2 text-ink-900 hover:bg-surface-2"
            >
              {isSsoRedirecting ? (
                <Loader2 className="w-4 h-4 animate-spin text-brand-700" />
              ) : (
                <ShieldCheck className="w-4 h-4 text-brand-600" />
              )}
              <span>统一认证平台</span>
            </button>

            {ssoNotice && (
              <div
                role="status"
                className="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-warning wb-meta"
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{ssoNotice}</span>
              </div>
            )}
          </div>

          {/* 分隔区域：左右分隔线，中间显示「或」 */}
          <div
            className="flex items-center gap-3"
            role="separator"
            aria-orientation="horizontal"
          >
            <div className="h-px flex-1 bg-border-strong" />
            <span className="wb-meta text-ink-600 select-none">或</span>
            <div className="h-px flex-1 bg-border-strong" />
          </div>

          {/* 工号与密码登录表单 */}
          <form onSubmit={handleFormSubmit} noValidate className="space-y-4">
            {submitError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg bg-danger-soft px-3.5 py-2.5 text-danger wb-meta"
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{submitError}</span>
              </div>
            )}

            {/* 工号输入框 */}
            <div className="space-y-2">
              <label
                htmlFor="login-employee-id"
                className="block text-[14px] font-medium text-ink-900"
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
                disabled={isSubmitting || isSsoRedirecting}
                aria-invalid={Boolean(usernameError)}
                aria-describedby={
                  usernameError ? 'login-employee-id-error' : undefined
                }
                className={`wb-input w-full ${
                  usernameError ? 'wb-input-error' : ''
                }`}
              />
              {usernameError && (
                <p
                  id="login-employee-id-error"
                  role="alert"
                  className="wb-meta text-danger"
                >
                  {usernameError}
                </p>
              )}
            </div>

            {/* 密码输入框 */}
            <div className="space-y-2">
              <label
                htmlFor="login-password"
                className="block text-[14px] font-medium text-ink-900"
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
                  disabled={isSubmitting || isSsoRedirecting}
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
                  disabled={isSubmitting || isSsoRedirecting}
                  aria-label={showPassword ? '隐藏密码' : '显示密码'}
                  title={showPassword ? '隐藏密码' : '显示密码'}
                  className="absolute right-2 top-1/2 -translate-y-1/2 grid size-7 place-items-center rounded-md text-ink-600 transition-colors duration-150 hover:bg-surface-3 hover:text-ink-900"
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
                  className="wb-meta text-danger"
                >
                  {passwordError}
                </p>
              )}
            </div>

            {/* 主操作按钮：登录 */}
            <div className="pt-2">
              <button
                type="submit"
                disabled={isSubmitting || isSsoRedirecting}
                className="wb-btn-primary h-10 w-full justify-center"
              >
                {isSubmitting && (
                  <Loader2 className="w-4 h-4 animate-spin text-white" />
                )}
                <span>{isSubmitting ? '登录中...' : '登录'}</span>
              </button>
            </div>
          </form>
        </div>
      </main>
    </div>
  );
};
