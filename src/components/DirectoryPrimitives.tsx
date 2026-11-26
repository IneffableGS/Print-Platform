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
      className="pointer-events-auto max-w-full max-sm:w-full sm:max-w-[calc(100%-22rem)]"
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
              className={`relative flex h-9 items-center gap-1.5 rounded-[8px] px-3.5 text-[14px] font-medium max-sm:h-8 max-sm:px-2.5 max-sm:text-[13px] whitespace-nowrap shrink-0 outline-none transition-all duration-200 focus-visible:shadow-[var(--wb-focus)] ${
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

/* 4. 3-Column Numbered Steps Strip with Animated Top-Border Highlight */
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
          <span className="wb-mono text-[12px] font-semibold tracking-wider text-brand-600 shrink-0 pt-0.5">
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
  /** Hover caption / aria destination hint */
  title: string;
  subtitle: string;
  tag: string;
  accent?: 'brand' | 'success' | 'danger' | 'neutral';
  /** Snapshot facts only (max 2); no instructional CTAs */
  lines: string[];
  /** Real readiness 0–100 for the bottom rail */
  progress: number;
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
            className="wb-collage-card absolute top-1/2 left-1/2 block w-[212px] rounded-xl p-[5px] text-left outline-none focus-visible:ring-2 focus-visible:ring-brand-600"
          >
            <div className="aspect-[16/10] w-full rounded-[8px] bg-surface-0/72 backdrop-blur-sm border-none shadow-none p-2.5 flex flex-col justify-between overflow-hidden">
              <div className="flex items-center justify-between gap-1.5">
                <span className="wb-card-title text-[13px] text-ink-900 truncate">
                  {card.subtitle}
                </span>
                <span
                  className={`rounded-[5px] px-1.5 py-0.5 text-[12px] leading-none font-medium shrink-0 shadow-[inset_0_1px_0_rgba(255,255,255,0.65)] ${accentColor}`}
                >
                  {card.tag}
                </span>
              </div>
              <div className="space-y-1 min-h-[34px]">
                {card.lines.slice(0, 2).map((line, li) => (
                  <div
                    key={li}
                    className={`truncate text-[12px] leading-[16px] ${
                      li === 0 ? 'wb-data text-ink-700' : 'wb-meta'
                    }`}
                  >
                    {line}
                  </div>
                ))}
              </div>
              <div
                className="h-[2px] w-full overflow-hidden rounded-full bg-brand-100/80"
                aria-hidden="true"
              >
                <div
                  className={`h-full rounded-full transition-[width] duration-500 ease-out ${
                    card.accent === 'danger'
                      ? 'bg-danger'
                      : card.accent === 'success'
                        ? 'bg-success'
                        : card.accent === 'brand'
                          ? 'bg-brand-600'
                          : 'bg-ink-400'
                  }`}
                  style={{
                    width: `${Math.max(0, Math.min(100, card.progress))}%`,
                  }}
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
          <p className="wb-collage-caption px-3 py-0.5 wb-card-title text-[13px] whitespace-nowrap text-ink-900">
            {cards[hoveredIdx].title}
          </p>
        )}
      </div>
    </div>
  );
};

/* 7. Structured Multi-Column Studio Footer with Ghosted Wordmark */
export type FooterNavTab =
  | 'visual'
  | 'reconciliation'
  | 'batch'
  | 'settings'
  | 'methodology'
  | 'roadmap';

export const DirectoryFooter: React.FC<{
  templateCode?: string;
  onOpenMethodology: () => void;
  onSelectTab?: (tab: FooterNavTab) => void;
}> = ({ onOpenMethodology, onSelectTab }) => {
  const go = (tab: FooterNavTab) => {
    if (onSelectTab) {
      onSelectTab(tab);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } else if (tab === 'methodology') {
      onOpenMethodology();
    }
  };

  return (
    <footer className="mt-16 sm:mt-20 border-t border-border-strong/75 pt-8 pb-4">
      <div className="grid grid-cols-2 lg:grid-cols-[1.6fr_1fr_1fr_1fr] gap-8">
        <div className="col-span-2 lg:col-span-1 space-y-3">
          <div className="wb-display text-[19px] leading-snug text-ink-900">瑞智核芯•电子保单核验</div>
          <p className="wb-meta text-ink-600 max-w-[300px] leading-relaxed">
            瑞众保险电子保单打印服务商与打印平台双版本差异核验、坐标溯源与批量自动化回归工作台。
          </p>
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
                onClick={() => go('batch')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                批量任务
              </button>
            </li>
            <li>
              <button
                type="button"
                onClick={() => go('reconciliation')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                验收台账
              </button>
            </li>
          </ul>
        </div>

        <div className="space-y-2.5">
          <div className="wb-eyebrow">配置与文档</div>
          <ul className="space-y-2 text-[14px]">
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
            <li>
              <button
                type="button"
                onClick={() => go('roadmap')}
                className="text-ink-600 hover:text-brand-600 transition-colors"
              >
                更新日志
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
  onGoRecords: () => void;
  onGoArchivedFiles?: () => void;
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
    onGoRecords,
    onGoArchivedFiles,
  } = params;
  const openArchivedFiles = onGoArchivedFiles ?? onGoRecords;

  const sidesReady = Number(Boolean(oldPdf)) + Number(Boolean(newPdf));
  const bothReady = sidesReady === 2;
  const policyProgress =
    sidesReady === 0 ? (contNo ? 35 : 8) : sidesReady === 1 ? 55 : contNo ? 100 : 85;
  const checkProgress = !bothReady
    ? sidesReady === 0
      ? 8
      : 42
    : diffCount > 0
      ? 78
      : checksCount > 0
        ? 100
        : 68;
  const checkAccent: CollageCardItem['accent'] =
    diffCount > 0 ? 'danger' : checksCount > 0 && bothReady ? 'success' : 'brand';
  const checkTag =
    diffCount > 0 ? `${diffCount} 差` : checksCount > 0 && bothReady ? '一致' : '待核';

  return [
    {
      id: 'policy',
      title: '打开归档文件',
      subtitle: '保单合同',
      tag: contNo ? '已识别' : '待解析',
      accent: contNo ? 'brand' : 'neutral',
      lines: [
        contNo || '—',
        bothReady ? '双端已配对' : '待补齐双端 PDF',
      ],
      progress: policyProgress,
      onClick: openArchivedFiles,
    },
    {
      id: 'old-pdf',
      title: '打开上传区',
      subtitle: '打印服务商',
      tag: oldPdf ? `${oldPdf.pageCount}P` : '待传',
      accent: oldPdf ? 'brand' : 'neutral',
      lines: oldPdf
        ? [oldPdf.fileName, `已抽取 · ${oldPdf.pageCount} 页`]
        : ['基准未就绪', '拖入上传区'],
      progress: oldPdf ? 100 : 0,
      onClick: onGoVisual,
    },
    {
      id: 'dual-check',
      title: '打开双屏核对',
      subtitle: '双端核对',
      tag: checkTag,
      accent: checkAccent,
      lines: [
        `核心 ${checksCount} · 差异 ${diffCount}`,
        bothReady ? '双端全量' : '单边预核',
      ],
      progress: checkProgress,
      onClick: onGoVisual,
    },
    {
      id: 'new-pdf',
      title: '打开上传区',
      subtitle: '打印平台',
      tag: newPdf ? `${newPdf.pageCount}P` : '待传',
      accent: newPdf ? 'brand' : 'neutral',
      lines: newPdf
        ? [newPdf.fileName, `已抽取 · ${newPdf.pageCount} 页`]
        : ['待验未就绪', '拖入上传区'],
      progress: newPdf ? 100 : 0,
      onClick: onGoVisual,
    },
    {
      id: 'ledger',
      title: '打开验收台账',
      subtitle: '验收台账',
      tag: `${recordsCount} 条`,
      accent: recordsCount > 0 ? 'brand' : 'neutral',
      lines: [
        `归档 ${recordsCount} 份`,
        'PASS / FAIL 可追溯',
      ],
      progress: recordsCount > 0 ? Math.min(100, 28 + recordsCount * 12) : 10,
      onClick: onGoRecords,
    },
  ];
}
