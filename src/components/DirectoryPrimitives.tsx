import React, { useEffect, useRef, useState } from 'react';
import { UploadedPdfDoc } from '../types/contract';

/* 0. Restrained Scroll-Reveal Primitive (respects prefers-reduced-motion) */
export const ScrollReveal: React.FC<{
  children: React.ReactNode;
  className?: string;
  delayMs?: number;
}> = ({ children, className = '', delayMs = 0 }) => {
  const ref = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState<boolean>(() => {
    if (typeof window === 'undefined') return true;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return true;
    }
    return typeof IntersectionObserver === 'undefined';
  });

  useEffect(() => {
    if (visible || !ref.current || typeof IntersectionObserver === 'undefined') {
      setVisible(true);
      return;
    }
    const el = ref.current;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisible(true);
          obs.disconnect();
        }
      },
      { rootMargin: '0px 0px -24px 0px', threshold: 0.12 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [visible]);

  return (
    <div
      ref={ref}
      style={delayMs > 0 ? { transitionDelay: `${delayMs}ms` } : undefined}
      className={`wb-reveal ${visible ? 'is-visible' : ''} ${className}`}
    >
      {children}
    </div>
  );
};

/* 1. Progressive Edge Blur Scrims */
export const DirectoryEdgeScrims: React.FC = () => (
  <>
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-30 top-0 h-10 max-sm:h-6 backdrop-blur-[2px] max-sm:backdrop-filter-none"
      style={{
        backgroundImage:
          'linear-gradient(to bottom, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to bottom, black 0%, black 40%, transparent 100%)',
      }}
    />
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-30 top-0 h-20 max-sm:h-12 backdrop-blur-[3px]"
      style={{
        backgroundImage:
          'linear-gradient(to bottom, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to bottom, black 0%, black 40%, transparent 100%)',
      }}
    />
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-30 bottom-0 h-20 max-sm:h-12 backdrop-blur-[2px] max-sm:backdrop-filter-none"
      style={{
        backgroundImage:
          'linear-gradient(to top, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to top, black 0%, black 40%, transparent 100%)',
      }}
    />
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-30 bottom-0 h-32 max-sm:h-20 backdrop-blur-[3px]"
      style={{
        backgroundImage:
          'linear-gradient(to top, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to top, black 0%, black 40%, transparent 100%)',
      }}
    />
  </>
);

/* 2. Centered Top Floating Capsule Switcher (scroll-aware glass elevation) */
export interface FloatingNavItem<T extends string> {
  id: T;
  label: string;
  count?: number;
}

export function DirectoryFloatingPillNav<T extends string>({
  items,
  activeId,
  onSelect,
}: {
  items: FloatingNavItem<T>[];
  activeId: T;
  onSelect: (id: T) => void;
}) {
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 44);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  return (
    <nav
      aria-label="工作台视图切换"
      className="fixed top-6 left-1/2 z-40 -translate-x-1/2 max-sm:top-3.5 max-w-[calc(100vw-20px)]"
    >
      <div
        role="tablist"
        className={`wb-glass-nav wb-enter-nav ${scrolled ? 'is-scrolled' : ''} flex items-center gap-1 rounded-xl p-1.5 max-sm:p-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden`}
      >
        {items.map((item) => {
          const active = item.id === activeId;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => onSelect(item.id)}
              className={`relative flex h-8 items-center gap-1.5 rounded-[8px] px-3.5 text-[13px] font-medium max-sm:h-7 max-sm:px-2.5 max-sm:text-[12px] whitespace-nowrap shrink-0 outline-none transition-all duration-200 focus-visible:shadow-[var(--wb-focus)] ${
                active
                  ? 'bg-surface-0/95 text-ink-900 shadow-xs'
                  : 'text-ink-600 hover:bg-surface-0/55 hover:text-ink-900'
              }`}
            >
              {active && (
                <span
                  aria-hidden="true"
                  className="size-1.5 rounded-full bg-brand-600 shrink-0 shadow-[0_0_0_3px_color-mix(in_srgb,var(--color-brand-600)_18%,transparent)]"
                />
              )}
              <span>{item.label}</span>
              {typeof item.count === 'number' && (
                <span
                  className={`wb-num text-[12px] max-sm:text-[11px] font-medium ${
                    active ? 'text-brand-600' : 'text-ink-400'
                  }`}
                >
                  {item.count}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </nav>
  );
}

/* 3. Pulsing Live Status Chip & Arrow Action Link */
export const LiveStatusChip: React.FC<{
  label: string;
  className?: string;
}> = ({ label, className = '' }) => (
  <span className={`wb-chip-live ${className}`}>
    <span aria-hidden="true" className="wb-live-dot" />
    <span>{label}</span>
  </span>
);

export const ArrowActionLink: React.FC<{
  label: string;
  onClick: () => void;
  className?: string;
}> = ({ label, onClick, className = '' }) => (
  <button
    type="button"
    onClick={onClick}
    className={`wb-arrow-link outline-none focus-visible:shadow-[var(--wb-focus)] rounded-md ${className}`}
  >
    <span>{label}</span>
    <svg
      viewBox="0 0 16 16"
      className="wb-arrow-icon size-4 shrink-0"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M2 8h11M9 4l4 4-4 4"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  </button>
);

/* 4. Hairline 4-Column Workbench Stats Row (collapses 2x2 <= 820px) */
export interface WorkbenchStatItem {
  value: string | number;
  title: string;
  subtitle: string;
  tone?: 'default' | 'brand' | 'success';
}

export const WorkbenchStatsStrip: React.FC<{
  items: WorkbenchStatItem[];
  className?: string;
}> = ({ items, className = '' }) => (
  <section aria-label="工作台核心运行概览" className={`wb-stats-strip ${className}`}>
    {items.slice(0, 4).map((item) => (
      <div key={item.title} className="wb-stats-cell">
        <div
          className={`wb-stat-value ${
            item.tone === 'brand'
              ? 'text-brand-700'
              : item.tone === 'success'
                ? 'text-success'
                : 'text-ink-900'
          }`}
        >
          {item.value}
        </div>
        <div className="mt-2.5 wb-meta text-ink-700 leading-[1.4]">
          <div className="font-semibold text-ink-900">{item.title}</div>
          <div className="text-ink-500 mt-0.5">{item.subtitle}</div>
        </div>
      </div>
    ))}
  </section>
);

/* 5. 3-Column Numbered Steps Strip with Animated Top-Border Highlight */
export interface WorkbenchStepItem {
  index: string;
  title: string;
  description: string;
}

export const WorkbenchStepsStrip: React.FC<{
  steps: WorkbenchStepItem[];
  className?: string;
}> = ({ steps, className = '' }) => {
  const ref = useRef<HTMLOListElement | null>(null);
  const [visible, setVisible] = useState<boolean>(() => {
    if (typeof window === 'undefined') return true;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return true;
    }
    return typeof IntersectionObserver === 'undefined';
  });

  useEffect(() => {
    if (visible || !ref.current || typeof IntersectionObserver === 'undefined') {
      setVisible(true);
      return;
    }
    const el = ref.current;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisible(true);
          obs.disconnect();
        }
      },
      { threshold: 0.15 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [visible]);

  return (
    <ol
      ref={ref}
      className={`wb-steps-strip ${visible ? 'is-visible' : ''} ${className}`}
    >
      {steps.map((step) => (
        <li key={step.index} className="wb-step-item">
          <span className="wb-num text-[12px] font-semibold tracking-wider text-brand-600 shrink-0 pt-0.5">
            {step.index}
          </span>
          <div className="min-w-0 space-y-1">
            <div className="wb-card-title text-ink-900">{step.title}</div>
            <p className="wb-meta text-ink-600 leading-relaxed">{step.description}</p>
          </div>
        </li>
      ))}
    </ol>
  );
};

/* 6. Signature 5-Card Interactive Fanned Collage */
interface CollageCardItem {
  id: string;
  title: string;
  subtitle: string;
  tag: string;
  accent?: 'brand' | 'success' | 'danger' | 'neutral';
  lines: string[];
  onClick: () => void;
}

const FAN_LAYOUT = [
  { x: -150, r: -9 },
  { x: -75, r: -4.5 },
  { x: 0, r: 0 },
  { x: 75, r: 4.5 },
  { x: 150, r: 9 },
];

export const DirectoryCollage: React.FC<{
  cards: CollageCardItem[];
}> = ({ cards }) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const centerIdx = Math.floor(FAN_LAYOUT.length / 2);

  const getTranslateX = (idx: number, active: number | null) => {
    const base = FAN_LAYOUT[idx]?.x ?? 0;
    if (active === null) return base;
    if (active === centerIdx) return base * 1.18;
    const dir = Math.sign(centerIdx - active);
    const rel = (idx - active) * dir;
    if (rel < 0) return base - 20 * dir;
    if (rel === 0) return base;
    return FAN_LAYOUT[active].x + dir * (212 + (rel - 1) * 22);
  };

  return (
    <div
      className="wb-enter-card relative mx-auto h-[196px] w-full max-sm:h-[154px] max-sm:[--scale:0.7] [--scale:1] select-none"
      onPointerLeave={() => setHoveredIdx(null)}
    >
      {cards.slice(0, FAN_LAYOUT.length).map((card, idx) => {
        const isHovered = hoveredIdx === idx;
        const rot = isHovered ? 0 : FAN_LAYOUT[idx].r;
        const tx = getTranslateX(idx, hoveredIdx);
        const ty = isHovered ? -16 : 0;
        const zIndex = isHovered
          ? 20
          : idx === centerIdx
            ? 3
            : Math.abs(idx - centerIdx) === 1
              ? 2
              : 1;

        const accentColor =
          card.accent === 'success'
            ? 'text-success bg-success-soft'
            : card.accent === 'danger'
              ? 'text-danger bg-danger-soft'
              : card.accent === 'brand'
                ? 'text-brand-700 bg-brand-100'
                : 'text-ink-600 bg-surface-2';

        return (
          <button
            key={card.id}
            type="button"
            aria-label={card.title}
            onClick={card.onClick}
            onPointerEnter={(e) => {
              if (e.pointerType === 'mouse') setHoveredIdx(idx);
            }}
            onFocus={() => setHoveredIdx(idx)}
            onBlur={() => setHoveredIdx(null)}
            style={{
              zIndex,
              transform: `translate(-50%, -50%) scale(var(--scale)) translate(${tx}px, ${ty}px) rotate(${rot}deg)`,
              transition:
                'transform 480ms cubic-bezier(0.22, 1, 0.36, 1)',
            }}
            className="wb-glass-panel wb-glass-interactive absolute top-1/2 left-1/2 block w-[212px] rounded-xl p-[5px] text-left outline-none focus-visible:ring-2 focus-visible:ring-brand-600"
          >
            <div className="aspect-[16/10] w-full rounded-[8px] bg-surface-0/72 backdrop-blur-sm border border-white/85 p-2.5 flex flex-col justify-between overflow-hidden">
              <div className="flex items-center justify-between gap-1.5">
                <span className="wb-card-title text-[13px] text-ink-900 truncate">
                  {card.subtitle}
                </span>
                <span
                  className={`rounded-[5px] px-1.5 py-0.5 wb-num text-[12px] leading-none font-medium shrink-0 shadow-[inset_0_1px_0_rgba(255,255,255,0.65)] ${accentColor}`}
                >
                  {card.tag}
                </span>
              </div>
              <div className="space-y-1">
                {card.lines.slice(0, 3).map((line, li) => (
                  <div
                    key={li}
                    className="truncate wb-num text-[12px] leading-[16px] text-ink-600"
                  >
                    {line}
                  </div>
                ))}
              </div>
              <div className="h-[2px] w-full overflow-hidden rounded-full bg-brand-100/80">
                <div
                  className={`h-full rounded-full ${
                    card.accent === 'danger'
                      ? 'w-4/5 bg-danger'
                      : card.accent === 'success'
                        ? 'w-full bg-success'
                        : card.accent === 'brand'
                          ? 'w-5/6 bg-brand-600'
                          : 'w-1/2 bg-ink-400'
                  }`}
                />
              </div>
            </div>
          </button>
        );
      })}

      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 -bottom-2 flex h-6 justify-center max-sm:-bottom-4"
      >
        {hoveredIdx !== null && cards[hoveredIdx] && (
          <p className="wb-glass-well rounded-full px-3 py-0.5 wb-card-title text-[13px] whitespace-nowrap text-ink-900 shadow-xs">
            {cards[hoveredIdx].title}
          </p>
        )}
      </div>
    </div>
  );
};

/* 7. Structured Multi-Column Studio Footer with Live CST Clock & Ghosted Wordmark */
export type FooterNavTab =
  | 'visual'
  | 'uploads'
  | 'reconciliation'
  | 'dashboard'
  | 'batch'
  | 'settings'
  | 'methodology';

export const DirectoryFooter: React.FC<{
  templateCode: string;
  onOpenMethodology: () => void;
  onSelectTab?: (tab: FooterNavTab) => void;
}> = ({ templateCode, onOpenMethodology, onSelectTab }) => {
  const [nowText, setNowText] = useState<string>('');

  useEffect(() => {
    const fmt = new Intl.DateTimeFormat('zh-CN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      timeZone: 'Asia/Shanghai',
    });
    const tick = () => setNowText(fmt.format(new Date()));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, []);

  const go = (tab: FooterNavTab) => {
    if (onSelectTab) {
      onSelectTab(tab);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } else if (tab === 'methodology') {
      onOpenMethodology();
    }
  };

  return (
    <footer className="mt-16 sm:mt-20 border-t border-border-strong/75 pt-8 pb-4 space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-[1.6fr_1fr_1fr_1fr] gap-8 pb-6 border-b border-border-subtle/80">
        <div className="col-span-2 lg:col-span-1 space-y-3">
          <div className="wb-subtitle text-ink-900">保险电子保单比对</div>
          <p className="wb-meta text-ink-600 max-w-[300px] leading-relaxed">
            瑞众保险电子保单新旧打印平台双版本差异核验、坐标溯源与批量自动化回归工作台。
          </p>
          <div className="pt-1">
            <LiveStatusChip label="系统运行正常" />
          </div>
        </div>

        <div className="space-y-2.5">
          <div className="wb-eyebrow">工作台模块</div>
          <ul className="space-y-2 text-[14px]">
            <li>
              <button
                type="button"
                onClick={() => go('visual')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                对比验证
              </button>
            </li>
            <li>
              <button
                type="button"
                onClick={() => go('uploads')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                上传合同
              </button>
            </li>
            <li>
              <button
                type="button"
                onClick={() => go('reconciliation')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                偏差清单
              </button>
            </li>
            <li>
              <button
                type="button"
                onClick={() => go('dashboard')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                验收看板
              </button>
            </li>
          </ul>
        </div>

        <div className="space-y-2.5">
          <div className="wb-eyebrow">批处理与配置</div>
          <ul className="space-y-2 text-[14px]">
            <li>
              <button
                type="button"
                onClick={() => go('batch')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                批量任务
              </button>
            </li>
            <li>
              <button
                type="button"
                onClick={() => go('settings')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                系统设置
              </button>
            </li>
            <li>
              <button
                type="button"
                onClick={onOpenMethodology}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                实施指南
              </button>
            </li>
          </ul>
        </div>

        <div className="space-y-2.5">
          <div className="wb-eyebrow">核验体系</div>
          <ul className="space-y-2 text-[14px] text-ink-600">
            <li>双版文本与表格坐标比对</li>
            <li>核心字段重点终验</li>
            <li>SMTP 值班异常推送</li>
          </ul>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 wb-body text-[13px] font-medium">
        <p className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 text-ink-600">
          <span>旧平台 PDF × 新平台 PDF 双版本核对</span>
          <span aria-hidden="true" className="text-ink-400">
            ·
          </span>
          <button
            type="button"
            onClick={onOpenMethodology}
            className="text-ink-900 underline decoration-border-strong underline-offset-4 transition-colors hover:text-brand-600 hover:decoration-brand-600"
          >
            模板 {templateCode || '标准保单'}
          </button>
        </p>
        <p className="wb-glass-well rounded-full px-3 py-1 wb-data tracking-wide">
          {nowText || '--:--:--'} CST
        </p>
      </div>

      <div aria-hidden="true" className="wb-footer-wordmark pt-2">
        电子保单双版比对
      </div>
    </footer>
  );
};

export function buildCollageCards(params: {
  contNo: string;
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  checksCount: number;
  diffCount: number;
  recordsCount: number;
  onGoVisual: () => void;
  onGoUploads: () => void;
  onGoRecords: () => void;
  onGoBatch?: () => void;
}): CollageCardItem[] {
  const {
    contNo,
    oldPdf,
    newPdf,
    checksCount,
    diffCount,
    recordsCount,
    onGoVisual,
    onGoUploads,
    onGoRecords,
    onGoBatch,
  } = params;

  return [
    {
      id: 'policy',
      title: '当前对比保单合同',
      subtitle: '保单合同',
      tag: contNo ? '已识别' : '待导入',
      accent: 'brand',
      lines: [
        contNo || '待从 PDF 解析保单号',
        oldPdf && newPdf ? '新旧双版本已配对' : '请上传新旧平台 PDF',
        '点击进入上传管理',
      ],
      onClick: onGoUploads,
    },
    {
      id: 'old-pdf',
      title: '旧打印平台基准 PDF',
      subtitle: '旧平台 PDF',
      tag: oldPdf ? `${oldPdf.pageCount}P` : '待上传',
      accent: oldPdf ? 'brand' : 'neutral',
      lines: oldPdf
        ? [oldPdf.fileName, `${oldPdf.pageCount} 页已完成抽取`, '点击查看双屏预览']
        : ['尚未上传旧版 PDF', '支持拖拽导入', '点击前往上传区'],
      onClick: onGoVisual,
    },
    {
      id: 'dual-check',
      title: '新旧双版本交叉核验中心',
      subtitle: '双版本核对',
      tag: diffCount > 0 ? `${diffCount}差` : checksCount > 0 ? '一致' : '待核对',
      accent: diffCount > 0 ? 'danger' : 'brand',
      lines: [
        `核心核对 ${checksCount} 项`,
        `差异检出 ${diffCount} 项`,
        oldPdf && newPdf ? '双版本全量模式' : '单边 / 准备中',
      ],
      onClick: onGoVisual,
    },
    {
      id: 'new-pdf',
      title: '新打印平台待验收 PDF',
      subtitle: '新平台 PDF',
      tag: newPdf ? `${newPdf.pageCount}P` : '待上传',
      accent: newPdf ? 'brand' : 'neutral',
      lines: newPdf
        ? [newPdf.fileName, `${newPdf.pageCount} 页已完成抽取`, '点击核查模板差异']
        : ['尚未上传新版 PDF', '支持拖拽导入', '点击前往上传区'],
      onClick: onGoVisual,
    },
    {
      id: 'ledger',
      title: '已归档保单验证台账',
      subtitle: '验证台账',
      tag: `${recordsCount} 条`,
      accent: 'brand',
      lines: [
        `已归档 ${recordsCount} 份验证`,
        '支持 PASS / FAIL 追溯',
        '点击管理对比记录',
      ],
      onClick: onGoBatch || onGoRecords,
    },
  ];
}
