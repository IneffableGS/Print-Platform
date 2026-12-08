import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { LogOut, ShieldCheck, User, X } from 'lucide-react';
import type { AuditLogItem, UserSession } from '../types';
import { api, getOperatorName, setOperatorName } from '../api/client';

export function OpticalDepthBackdrop() {
  return (
    <div className="wb-optical-backdrop" aria-hidden="true">
      <div className="wb-optical-glows" />
      <div className="wb-optical-grid-sharp" />
      <div className="wb-optical-grid-bokeh" />
    </div>
  );
}

/**
 * CtaArrowButton — adapted from Uiverse `alexmaracinaru/empty-moose-12` (MIT License)
 */
export function CtaArrowButton({
  label,
  onClick,
  direction = 'right',
  ariaExpanded,
  className = '',
}: {
  label: string;
  onClick: () => void;
  direction?: 'right' | 'down' | 'up';
  ariaExpanded?: boolean;
  className?: string;
}) {
  const rotation = direction === 'down' ? 'rotate(90deg)' : direction === 'up' ? 'rotate(-90deg)' : undefined;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={ariaExpanded}
      className={`wb-cta-arrow ${className}`}
    >
      <span className="wb-cta-arrow-label">{label}</span>
      <svg
        width="26"
        height="10"
        viewBox="0 0 46 16"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        style={rotation ? { transform: rotation } : undefined}
        aria-hidden="true"
      >
        <path
          d="M8,0,6.545,1.455l5.506,5.506H-30V9.039H12.052L6.545,14.545,8,16l8-8Z"
          transform="translate(30)"
          fill="currentColor"
        />
      </svg>
    </button>
  );
}

export interface RadioOption<T extends string> {
  value: T;
  label: string;
}

export function GlassRadioGroup<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
}: {
  options: RadioOption<T>[];
  value: T;
  onChange: (v: T) => void;
  ariaLabel?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const btnRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [glider, setGlider] = useState({ left: 0, width: 0, ready: false });

  const measure = () => {
    const container = containerRef.current;
    const activeEl = btnRefs.current[value];
    if (!container || !activeEl) return;
    const cRect = container.getBoundingClientRect();
    const aRect = activeEl.getBoundingClientRect();
    setGlider({
      left: aRect.left - cRect.left,
      width: aRect.width,
      ready: true,
    });
  };

  useLayoutEffect(() => {
    measure();
  }, [value, options.length]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [value]);

  return (
    <div ref={containerRef} className="wb-radio-group" role="radiogroup" aria-label={ariaLabel}>
      {glider.ready && (
        <span
          className="wb-glider"
          style={{
            width: `${glider.width}px`,
            transform: `translateX(${glider.left}px)`,
          }}
          aria-hidden="true"
        />
      )}
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            ref={(el) => {
              btnRefs.current[opt.value] = el;
            }}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(opt.value)}
            className={`wb-radio-btn ${active ? 'is-active' : ''}`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

const NAV_ITEMS: Array<{ path: string; label: string }> = [
  { path: '/', label: '对比验证' },
  { path: '/batch-jobs', label: '批量任务' },
  { path: '/verification-records', label: '验收台账' },
  { path: '/settings', label: '系统设置' },
  { path: '/roadmap', label: '更新日志' },
];

export function TopNav({
  currentPath,
  session,
  onNavigate,
  onLogout,
}: {
  currentPath: string;
  session: UserSession;
  onNavigate: (path: string) => void;
  onLogout: () => void;
}) {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [operatorInput, setOperatorInput] = useState(getOperatorName());
  const railRef = useRef<HTMLDivElement>(null);
  const itemRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [glider, setGlider] = useState({ left: 0, width: 0, ready: false });

  const normalizedPath =
    currentPath === '/analytics' || currentPath === '/contracts'
      ? '/verification-records'
      : NAV_ITEMS.some((i) => i.path === currentPath)
        ? currentPath
        : '/';

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const measureRail = () => {
    const rail = railRef.current;
    const activeEl = itemRefs.current[normalizedPath];
    if (!rail || !activeEl) return;
    const rRect = rail.getBoundingClientRect();
    const aRect = activeEl.getBoundingClientRect();
    setGlider({
      left: aRect.left - rRect.left,
      width: aRect.width,
      ready: true,
    });
  };

  useLayoutEffect(() => {
    measureRail();
  }, [normalizedPath]);

  useEffect(() => {
    const el = railRef.current;
    if (!el) return;
    const ro = new ResizeObserver(measureRail);
    ro.observe(el);
    return () => ro.disconnect();
  }, [normalizedPath]);

  const handleSaveOperator = () => {
    const trimmed = operatorInput.trim();
    if (trimmed) {
      setOperatorName(trimmed);
    }
    setMenuOpen(false);
  };

  return (
    <header className={`wb-topbar fixed top-0 inset-x-0 z-40 ${scrolled ? 'is-scrolled' : ''}`}>
      <div className="max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-10">
        <div className="flex flex-col lg:grid lg:grid-cols-[1fr_auto_1fr] lg:items-center lg:h-16 py-2 lg:py-0 gap-1.5">
          {/* Left: Brand Lockup */}
          <div className="flex items-center justify-between lg:justify-start">
            <button
              type="button"
              onClick={() => onNavigate('/')}
              className="inline-flex items-center gap-3 bg-transparent border-0 p-0 cursor-pointer text-left"
            >
              <img
                src="/assets/rui-insurance-logo.jpg"
                alt="瑞智核芯"
                className="h-[26px] w-auto object-contain rounded-[2px]"
              />
              <span className="h-4 w-px bg-slate-900/20" aria-hidden="true" />
              <span className="wb-display text-[17px] sm:text-[18px] whitespace-nowrap">
                瑞智核芯 • 通用文档比对
              </span>
            </button>

            {/* Mobile Account Chip */}
            <div className="lg:hidden relative">
              <button
                type="button"
                onClick={() => setMenuOpen((o) => !o)}
                className="wb-account-chip"
              >
                <span className="w-2 h-2 rounded-[2px] bg-brand-600" />
                <span>{getOperatorName()}</span>
              </button>
            </div>
          </div>

          {/* Center: Scheme 01 Floating Hairline Nav Rail */}
          <nav
            ref={railRef}
            className="wb-nav-rail justify-self-center grid grid-cols-5 lg:inline-flex"
            aria-label="主导航"
          >
            {NAV_ITEMS.map((item) => {
              const active = normalizedPath === item.path;
              return (
                <button
                  key={item.path}
                  ref={(el) => {
                    itemRefs.current[item.path] = el;
                  }}
                  type="button"
                  onClick={() => onNavigate(item.path)}
                  className={`wb-nav-item text-[13.5px] sm:text-[15.5px] px-1.5 sm:px-3.5 ${active ? 'is-active' : ''}`}
                >
                  {item.label}
                </button>
              );
            })}
            {glider.ready && (
              <span
                className="wb-nav-glider"
                style={{
                  width: `${glider.width}px`,
                  transform: `translateX(${glider.left}px)`,
                }}
                aria-hidden="true"
              />
            )}
          </nav>

          {/* Right: Desktop Account Identity Chip */}
          <div className="hidden lg:flex justify-self-end relative">
            <button
              type="button"
              onClick={() => setMenuOpen((o) => !o)}
              className="wb-account-chip"
            >
              <span className="w-2 h-2 rounded-[2px] bg-brand-600" />
              <span className="wb-mono text-[12.5px] text-ink-600">{session.username}</span>
              <span className="text-ink-900">{getOperatorName()}</span>
            </button>

            {menuOpen && (
              <div className="wb-glass-modal absolute right-0 top-12 w-[256px] p-4 z-50">
                <div className="flex items-center justify-between pb-3 border-b border-border-subtle">
                  <div className="flex items-center gap-2 text-ink-900 text-sm font-medium">
                    <User className="w-4 h-4 text-brand-600" />
                    <span>复核人身份标识</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setMenuOpen(false)}
                    className="p-1 text-ink-600 hover:text-ink-900 bg-transparent border-0 cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="py-3 space-y-2.5">
                  <div>
                    <div className="wb-meta text-[12.5px]">当前工号</div>
                    <div className="wb-mono text-ink-900">{session.username}</div>
                  </div>
                  <div>
                    <label className="wb-meta text-[12.5px] block mb-1" htmlFor="op-name-input">
                      审计落库复核人署名
                    </label>
                    <div className="flex gap-1.5">
                      <input
                        id="op-name-input"
                        value={operatorInput}
                        onChange={(e) => setOperatorInput(e.target.value)}
                        className="wb-input h-8 flex-1 text-[13px]"
                        placeholder="输入姓名或工号"
                      />
                      <button
                        type="button"
                        onClick={handleSaveOperator}
                        className="wb-btn-secondary h-8 px-2.5 text-[12.5px]"
                      >
                        保存
                      </button>
                    </div>
                  </div>
                </div>

                <div className="pt-2.5 border-t border-border-subtle">
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      onLogout();
                    }}
                    className="w-full wb-btn-secondary h-9 text-danger justify-center"
                  >
                    <LogOut className="w-4 h-4" />
                    <span>退出登录</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}

export function DirectoryFooter({ onNavigate }: { onNavigate: (path: string) => void }) {
  return (
    <footer className="max-w-[1280px] mx-auto px-4 sm:px-8 lg:px-10 pb-14 pt-6 border-t border-border-strong/70">
      <div className="grid grid-cols-1 md:grid-cols-[1.5fr_1fr_1fr_1fr] gap-8">
        <div className="space-y-3">
          <div className="wb-display text-[21px]">瑞智核芯 • 通用文档比对</div>
          <p className="wb-meta max-w-sm">
            面向各类 PDF 文档的高精度双版本差异定位、核心字段互核与可审计验收工作台。
          </p>
          <div className="pt-1">
            <CtaArrowButton label="查阅实施指南" onClick={() => onNavigate('/guides')} />
          </div>
        </div>

        <div className="space-y-2">
          <div className="wb-mono text-[12.5px] text-ink-400">工作台模块</div>
          <ul className="space-y-1.5 text-[13.5px] text-ink-700 list-none p-0 m-0">
            <li>
              <button type="button" onClick={() => onNavigate('/')} className="bg-transparent border-0 p-0 cursor-pointer hover:text-brand-600">
                双版文档对比
              </button>
            </li>
            <li>
              <button type="button" onClick={() => onNavigate('/batch-jobs')} className="bg-transparent border-0 p-0 cursor-pointer hover:text-brand-600">
                批量任务调度
              </button>
            </li>
            <li>
              <button type="button" onClick={() => onNavigate('/verification-records')} className="bg-transparent border-0 p-0 cursor-pointer hover:text-brand-600">
                验收台账与归档
              </button>
            </li>
          </ul>
        </div>

        <div className="space-y-2">
          <div className="wb-mono text-[12.5px] text-ink-400">配置与文档</div>
          <ul className="space-y-1.5 text-[13.5px] text-ink-700 list-none p-0 m-0">
            <li>
              <button type="button" onClick={() => onNavigate('/settings')} className="bg-transparent border-0 p-0 cursor-pointer hover:text-brand-600">
                系统设置与白名单
              </button>
            </li>
            <li>
              <button type="button" onClick={() => onNavigate('/roadmap')} className="bg-transparent border-0 p-0 cursor-pointer hover:text-brand-600">
                更新日志与路线图
              </button>
            </li>
            <li>
              <button type="button" onClick={() => onNavigate('/guides')} className="bg-transparent border-0 p-0 cursor-pointer hover:text-brand-600">
                实施指南
              </button>
            </li>
          </ul>
        </div>

        <div className="space-y-2">
          <div className="wb-mono text-[12.5px] text-ink-400">核验体系</div>
          <div className="space-y-1.5 text-[13px] text-ink-600">
            <div className="flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-brand-600" />
              <span>Engine v3.0 · Fail-Closed</span>
            </div>
            <div>视觉模式：native_roi_fast</div>
            <div>支持策略：通用 / 保单 / 说明书</div>
          </div>
        </div>
      </div>
    </footer>
  );
}

export function AuditLogsModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [filter, setFilter] = useState<'ALL' | 'PDF_COMPARE' | 'ARCHIVE_RECORD' | 'UPDATE_SETTINGS'>('ALL');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    api
      .listAuditLogs(filter)
      .then((res) => setLogs(res.logs || []))
      .catch(() => setLogs([]))
      .finally(() => setLoading(false));
  }, [open, filter]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 wb-glass-backdrop flex items-center justify-center p-4">
      <div className="wb-glass-modal w-full max-w-3xl max-h-[82vh] flex flex-col">
        <div className="flex items-center justify-between px-6 py-4 border-b border-border-subtle">
          <div>
            <h3 className="wb-subtitle m-0">操作审计日志</h3>
            <p className="wb-meta m-0 text-[13px]">记录比对、归档、白名单豁免及配置变更轨迹</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="wb-btn-secondary h-8 w-8 p-0"
            aria-label="关闭审计弹窗"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-6 py-3 border-b border-border-subtle">
          <GlassRadioGroup
            ariaLabel="审计事件筛选"
            value={filter}
            onChange={setFilter}
            options={[
              { value: 'ALL', label: '全部操作' },
              { value: 'PDF_COMPARE', label: '文档比对' },
              { value: 'ARCHIVE_RECORD', label: '台账归档' },
              { value: 'UPDATE_SETTINGS', label: '系统设置' },
            ]}
          />
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-2.5">
          {loading ? (
            <div className="wb-meta py-8 text-center">正在加载审计记录…</div>
          ) : logs.length === 0 ? (
            <div className="wb-meta py-8 text-center">暂无匹配的审计记录</div>
          ) : (
            logs.map((log) => (
              <div key={log.id} className="wb-glass-well px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="wb-badge wb-badge-brand">{log.action}</span>
                    <span className="text-ink-900 font-medium text-[13.5px]">{log.operator}</span>
                    <span className="wb-mono text-ink-600 text-[12px]">{log.target}</span>
                  </div>
                  <div className="text-[13.5px] text-ink-700">{log.detail}</div>
                </div>
                <div className="wb-mono text-[12px] text-ink-400 shrink-0">
                  {new Date(log.createdAt).toLocaleString('zh-CN')}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
