import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  BookmarkCheck,
  Download,
  FileCode2,
  Plus,
  RotateCcw,
  Search,
  Upload,
  X,
} from 'lucide-react';
import { UploadedPdfDoc } from '../types/contract';

/* 1. Progressive Edge Blur Scrims (Directoryyy signature top/bottom blur atmosphere) */
export const DirectoryEdgeScrims: React.FC = () => (
  <>
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-40 top-0 h-10 max-sm:h-6 backdrop-blur-[2px] max-sm:backdrop-filter-none"
      style={{
        backgroundImage:
          'linear-gradient(to bottom, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to bottom, black 0%, black 40%, transparent 100%)',
      }}
    />
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-40 top-0 h-20 max-sm:h-12 backdrop-blur-[3px]"
      style={{
        backgroundImage:
          'linear-gradient(to bottom, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to bottom, black 0%, black 40%, transparent 100%)',
      }}
    />
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-40 bottom-0 h-20 max-sm:h-12 backdrop-blur-[2px] max-sm:backdrop-filter-none"
      style={{
        backgroundImage:
          'linear-gradient(to top, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to top, black 0%, black 40%, transparent 100%)',
      }}
    />
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-x-0 z-40 bottom-0 h-32 max-sm:h-20 backdrop-blur-[3px]"
      style={{
        backgroundImage:
          'linear-gradient(to top, color-mix(in srgb, var(--bg) 85%, transparent), color-mix(in srgb, var(--bg) 35%, transparent), transparent)',
        maskImage:
          'linear-gradient(to top, black 0%, black 40%, transparent 100%)',
      }}
    />
  </>
);

/* 2. Centered Top Floating Capsule Switcher */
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
  return (
    <nav
      aria-label="工作台视图切换"
      className="fixed top-6 left-1/2 z-50 -translate-x-1/2 max-sm:top-4 max-w-[calc(100vw-24px)]"
    >
      <div
        role="tablist"
        className="flex items-center gap-0.5 rounded-full bg-surface-2/95 p-[3px] shadow-xs overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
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
              className={`relative flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap shrink-0 outline-none transition-all duration-150 focus-visible:shadow-[var(--wb-focus)] ${
                active
                  ? 'bg-surface-0 text-ink-900 shadow-xs'
                  : 'text-ink-600 hover:text-ink-900'
              }`}
            >
              {active && (
                <span
                  aria-hidden="true"
                  className="size-1.5 rounded-full bg-brand-600 shrink-0"
                />
              )}
              <span>{item.label}</span>
              {typeof item.count === 'number' && (
                <span
                  className={`font-mono text-[12px] tabular-nums ${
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

/* 3. Inline Brand Paperclip-Sheet SVG Mark */
export const DirectoryMark: React.FC = () => (
  <svg
    viewBox="0 0 28 28"
    className="ml-0.5 mr-1 inline-block h-[24px] w-[24px] align-[-6px] shrink-0"
    fill="none"
    aria-hidden="true"
  >
    <rect x="3" y="2" width="18" height="23" rx="4" fill="#2563eb" />
    <path
      d="M8.5 9.5h7M8.5 14h7M8.5 18.5h4.5"
      stroke="#ffffff"
      strokeWidth="1.9"
      strokeLinecap="round"
    />
    <circle cx="20.5" cy="20.5" r="5" fill="#ffffff" stroke="#2563eb" strokeWidth="1.6" />
    <path
      d="M18.6 20.5l1.3 1.3 2.5-2.6"
      stroke="#2563eb"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

/* 4. Directoryyy Left Fixed Floating Rail + Responsive Horizontal Row */
export interface RailOption<T extends string> {
  value: T;
  label: string;
  count?: number;
  title?: string;
}

export function DirectoryFilterRail<T extends string>({
  options,
  value,
  onChange,
  ariaLabel = '筛选类别',
}: {
  options: RailOption<T>[];
  value: T;
  onChange: (val: T) => void;
  ariaLabel?: string;
}) {
  const labelRefs = useRef<(HTMLSpanElement | null)[]>([]);
  const [dotPos, setDotPos] = useState<{ x: number; y: number; rot: number }>({
    x: 0,
    y: 12.5,
    rot: 0,
  });
  const activeIndex = Math.max(
    0,
    options.findIndex((o) => o.value === value)
  );
  const prevIndexRef = useRef<number>(activeIndex);

  useLayoutEffect(() => {
    const el = labelRefs.current[activeIndex];
    if (!el) return;
    const prev = prevIndexRef.current;
    const delta = activeIndex - prev;
    prevIndexRef.current = activeIndex;
    setDotPos((curr) => ({
      x: el.offsetLeft + el.offsetWidth + 10,
      y: activeIndex * 32 + 12.5,
      rot:
        delta === 0
          ? curr.rot
          : curr.rot + (delta > 0 ? 90 : -90) * Math.min(Math.abs(delta), 2),
    }));
  }, [activeIndex, options]);

  return (
    <>
      {/* Desktop fixed left floating rail */}
      <nav
        aria-label={ariaLabel}
        className="fixed top-1/2 right-[calc(50%+300px+36px)] z-30 hidden -translate-y-1/2 lg:block"
      >
        <div role="group" aria-label={ariaLabel} className="relative flex w-40 flex-col">
          {dotPos.x > 0 && (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute top-0 left-0 bg-brand-600 rounded-[1px]"
              style={{
                width: 7,
                height: 7,
                transform: `translate(${dotPos.x}px, ${dotPos.y}px) rotate(${dotPos.rot}deg)`,
                transition:
                  'transform 340ms cubic-bezier(0.22, 1, 0.36, 1)',
              }}
            />
          )}
          {options.map((opt, idx) => {
            const active = idx === activeIndex;
            const disabled = opt.count === 0 && !active;
            return (
              <button
                key={opt.value}
                type="button"
                aria-pressed={active}
                disabled={disabled}
                title={opt.title}
                onClick={() => onChange(opt.value)}
                className={`flex h-8 w-full items-center rounded-md px-3 text-[14px] font-medium outline-none transition-colors duration-150 focus-visible:shadow-[var(--wb-focus)] ${
                  active
                    ? 'text-ink-900 font-semibold'
                    : 'text-ink-400 enabled:hover:text-ink-900 disabled:opacity-40'
                }`}
              >
                <span
                  ref={(node) => {
                    labelRefs.current[idx] = node;
                  }}
                  className="inline-flex items-baseline gap-1.5 whitespace-nowrap"
                >
                  <span>{opt.label}</span>
                  {typeof opt.count === 'number' && (
                    <span className="font-mono text-[12px] text-ink-400 tabular-nums">
                      {opt.count}
                    </span>
                  )}
                </span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Mobile & Tablet horizontal scrollable row fallback */}
      <div
        role="group"
        aria-label={ariaLabel}
        className="lg:hidden -mx-4 overflow-x-auto px-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        <div className="flex w-max gap-0.5 rounded-lg bg-surface-2 p-[3px]">
          {options.map((opt, idx) => {
            const active = idx === activeIndex;
            const disabled = opt.count === 0 && !active;
            return (
              <button
                key={opt.value}
                type="button"
                aria-pressed={active}
                disabled={disabled}
                title={opt.title}
                onClick={() => onChange(opt.value)}
                className={`relative flex h-[30px] shrink-0 items-center gap-1.5 rounded-[5px] px-3 text-[13px] font-medium whitespace-nowrap outline-none transition-colors duration-150 focus-visible:shadow-[var(--wb-focus)] ${
                  active
                    ? 'bg-surface-0 text-ink-900 shadow-xs'
                    : 'text-ink-600 enabled:hover:text-ink-900'
                }`}
              >
                <span>{opt.label}</span>
                {typeof opt.count === 'number' && (
                  <span className="font-mono text-[12px] text-ink-400 tabular-nums">
                    {opt.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>
    </>
  );
}

/* 5. Signature 5-Card Interactive Fanned Collage */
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
      className="relative mx-auto h-[196px] w-full max-sm:h-[154px] max-sm:[--scale:0.7] [--scale:1] select-none"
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
            className="absolute top-1/2 left-1/2 block w-[210px] rounded-md bg-surface-0 p-[5px] shadow-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-brand-600"
          >
            <div className="aspect-[16/10] w-full rounded-[3px] bg-surface-1 p-2.5 flex flex-col justify-between overflow-hidden">
              <div className="flex items-center justify-between gap-1.5">
                <span className="text-[12px] font-semibold text-ink-900 truncate">
                  {card.subtitle}
                </span>
                <span
                  className={`rounded-[4px] px-1.5 py-0.5 font-mono text-[12px] leading-none font-medium shrink-0 ${accentColor}`}
                >
                  {card.tag}
                </span>
              </div>
              <div className="space-y-1">
                {card.lines.slice(0, 3).map((line, li) => (
                  <div
                    key={li}
                    className="truncate font-mono text-[12px] leading-[15px] text-ink-600 tabular-nums"
                  >
                    {line}
                  </div>
                ))}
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
          <p className="text-[13px] font-medium whitespace-nowrap text-ink-900">
            {cards[hoveredIdx].title}
          </p>
        )}
      </div>
    </div>
  );
};

/* 6. Inline Submit / Quick XML Import Popover (Directoryyy SubmitPill pattern) */
export const DirectorySubmitPopover: React.FC<{
  xmlFileName: string;
  hasWorkspaceFiles: boolean;
  onUploadXml: (file: File) => void;
  onInspectXml: () => void;
  onResetWorkspace: () => void;
}> = ({
  xmlFileName,
  hasWorkspaceFiles,
  onUploadXml,
  onInspectXml,
  onResetWorkspace,
}) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLSpanElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    const onClickOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onClickOutside);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onClickOutside);
    };
  }, [open]);

  return (
    <span ref={wrapRef} className="relative inline-block align-baseline">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 rounded-full bg-surface-0 px-2.5 py-0.5 text-[13px] font-medium text-ink-900 shadow-xs transition-colors hover:text-brand-600 focus-visible:shadow-[var(--wb-focus)]"
      >
        <Plus className="w-3.5 h-3.5 text-brand-600" />
        <span>导入 / 切换 XML</span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="承保 XML 快捷操作"
          className="absolute left-0 top-full mt-2 z-50 w-72 rounded-xl bg-surface-0 p-2.5 shadow-lg space-y-2"
        >
          <div className="flex items-center justify-between px-1.5 pt-0.5">
            <span className="text-[13px] font-semibold text-ink-900">
              承保数据源快捷操作
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="grid size-6 place-items-center rounded-md text-ink-600 hover:bg-surface-2 hover:text-ink-900"
              aria-label="关闭气泡"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="rounded-md bg-surface-2 p-2 space-y-1.5">
            <label className="wb-drop w-full justify-start px-2.5">
              <Upload className="w-3.5 h-3.5 text-brand-600 shrink-0" />
              <span className="truncate">选择或替换本地 XML 文件</span>
              <input
                type="file"
                accept=".xml,text/xml,application/xml"
                aria-label="快捷上传承保中心XML文件"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) {
                    onUploadXml(f);
                    setOpen(false);
                  }
                  e.target.value = '';
                }}
                className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
              />
            </label>

            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onInspectXml();
              }}
              className="wb-btn-raised w-full justify-start px-2.5"
            >
              <FileCode2 className="w-3.5 h-3.5 text-brand-600 shrink-0" />
              <span>浏览 XML 原始节点全文</span>
            </button>

            {hasWorkspaceFiles && (
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onResetWorkspace();
                }}
                className="wb-btn-ghost w-full justify-start px-2.5 text-danger hover:bg-danger-soft"
              >
                <RotateCcw className="w-3.5 h-3.5 shrink-0" />
                <span>清空当前工作台文件</span>
              </button>
            )}
          </div>

          <p className="px-1.5 pb-0.5 text-[12px] text-ink-600 truncate tabular-nums">
            当前：{xmlFileName}
          </p>
        </div>
      )}
    </span>
  );
};

/* 7. Directoryyy Search Field + '/' Shortcut */
export const DirectorySearchField: React.FC<{
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  inputRef?: React.RefObject<HTMLInputElement | null>;
}> = ({
  value,
  onChange,
  placeholder = '搜索字段、保单值、差异或节点名...',
  inputRef,
}) => {
  const localRef = useRef<HTMLInputElement | null>(null);
  const resolvedRef = inputRef || localRef;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const activeTag = document.activeElement?.tagName;
      if (e.key === 'Escape' && document.activeElement === resolvedRef.current) {
        onChange('');
        resolvedRef.current?.blur();
        return;
      }
      if (
        e.key === '/' &&
        activeTag !== 'INPUT' &&
        activeTag !== 'TEXTAREA' &&
        activeTag !== 'SELECT'
      ) {
        e.preventDefault();
        resolvedRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onChange, resolvedRef]);

  return (
    <label className="relative flex-1 min-w-[200px]">
      <span className="sr-only">{placeholder}</span>
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-400" />
      <input
        ref={resolvedRef}
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="wb-input w-full pl-9 pr-9 [&::-webkit-search-cancel-button]:appearance-none"
      />
      {!value && (
        <kbd className="wb-kbd pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 max-sm:hidden">
          /
        </kbd>
      )}
    </label>
  );
};

/* 8. Directoryyy List vs Grid View Toggle */
export const DirectoryViewToggle: React.FC<{
  view: 'list' | 'grid';
  onChange: (view: 'list' | 'grid') => void;
}> = ({ view, onChange }) => (
  <div className="flex gap-0.5 rounded-lg bg-surface-2 p-[3px] shrink-0">
    <button
      type="button"
      aria-label="列表视图"
      aria-pressed={view === 'list'}
      onClick={() => onChange('list')}
      className={`grid size-[30px] place-items-center rounded-[5px] outline-none transition-all duration-150 focus-visible:shadow-[var(--wb-focus)] ${
        view === 'list'
          ? 'bg-surface-0 text-ink-900 shadow-xs'
          : 'text-ink-400 hover:text-ink-900'
      }`}
    >
      <svg viewBox="0 0 16 16" className="size-4" fill="currentColor" aria-hidden="true">
        <rect x="2" y="3" width="12" height="1.75" rx="0.875" />
        <rect x="2" y="7.125" width="12" height="1.75" rx="0.875" />
        <rect x="2" y="11.25" width="12" height="1.75" rx="0.875" />
      </svg>
    </button>
    <button
      type="button"
      aria-label="网格视图"
      aria-pressed={view === 'grid'}
      onClick={() => onChange('grid')}
      className={`grid size-[30px] place-items-center rounded-[5px] outline-none transition-all duration-150 focus-visible:shadow-[var(--wb-focus)] ${
        view === 'grid'
          ? 'bg-surface-0 text-ink-900 shadow-xs'
          : 'text-ink-400 hover:text-ink-900'
      }`}
    >
      <svg viewBox="0 0 16 16" className="size-4" fill="currentColor" aria-hidden="true">
        <rect x="2" y="2" width="5.25" height="5.25" rx="1.5" />
        <rect x="8.75" y="2" width="5.25" height="5.25" rx="1.5" />
        <rect x="2" y="8.75" width="5.25" height="5.25" rx="1.5" />
        <rect x="8.75" y="8.75" width="5.25" height="5.25" rx="1.5" />
      </svg>
    </button>
  </div>
);

/* 9. Pointer-Following Floating HoverPreview Frame */
export interface HoverPreviewPayload {
  id: string;
  title: string;
  badgeText?: string;
  badgeTone?: 'danger' | 'success' | 'brand';
  xmlValue?: string;
  oldValue?: string;
  newValue?: string;
  note?: string;
}

export const DirectoryHoverPreview: React.FC<{
  item: HoverPreviewPayload | null;
  pos: { x: number; y: number } | null;
}> = ({ item, pos }) => {
  if (!item || !pos) return null;

  const badgeCls =
    item.badgeTone === 'danger'
      ? 'text-danger bg-danger-soft'
      : item.badgeTone === 'success'
        ? 'text-success bg-success-soft'
        : 'text-brand-700 bg-brand-100';

  return (
    <div
      aria-hidden="true"
      style={{
        transform: `translate3d(${pos.x}px, ${pos.y}px, 0)`,
        width: 330,
        transition: 'transform 120ms cubic-bezier(0.22, 1, 0.36, 1)',
      }}
      className="pointer-events-none fixed top-0 left-0 z-50 hidden md:block rounded-md bg-surface-0 p-[5px] shadow-lg"
    >
      <div className="rounded-[2px] bg-surface-1 p-3 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[13px] font-semibold text-ink-900 truncate">
            {item.title}
          </span>
          {item.badgeText && (
            <span
              className={`rounded-[4px] px-1.5 py-0.5 text-[12px] font-medium shrink-0 ${badgeCls}`}
            >
              {item.badgeText}
            </span>
          )}
        </div>

        <div className="space-y-1 font-mono text-[12px] tabular-nums">
          {item.xmlValue !== undefined && (
            <div className="truncate text-ink-600">
              <span className="text-brand-600">XML:</span> {item.xmlValue || '(空)'}
            </div>
          )}
          {item.oldValue !== undefined && (
            <div className="truncate text-success">
              <span>旧版:</span> {item.oldValue || '[未检出]'}
            </div>
          )}
          {item.newValue !== undefined && (
            <div className="truncate text-danger">
              <span>新版:</span> {item.newValue || '[未检出]'}
            </div>
          )}
        </div>

        {item.note && (
          <p className="text-[12px] text-ink-600 line-clamp-2">{item.note}</p>
        )}
      </div>
    </div>
  );
};

/* 10. Sticky Bottom Centered Magnetic CTA Pill */
export const DirectoryStickyCta: React.FC<{
  onSaveRecord: () => void;
  onExportReport: () => void;
  diffCount: number;
  exportEnabled?: boolean;
  exportTitle?: string;
}> = ({
  onSaveRecord,
  onExportReport,
  diffCount,
  exportEnabled = true,
  exportTitle = '导出 Markdown 对比核对清单',
}) => {
  const pillRef = useRef<HTMLDivElement | null>(null);
  const [offset, setOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse' || !pillRef.current) return;
      const rect = pillRef.current.getBoundingClientRect();
      const dx = e.clientX - (rect.left + rect.width / 2);
      const dy = e.clientY - (rect.top + rect.height / 2);
      const inside =
        Math.abs(dx) < rect.width / 2 + 120 && Math.abs(dy) < rect.height / 2 + 60;
      if (inside) {
        setOffset({
          x: Math.max(-7, Math.min(7, dx * 0.08)),
          y: Math.max(-7, Math.min(7, dy * 0.08)),
        });
      } else {
        setOffset({ x: 0, y: 0 });
      }
    };
    window.addEventListener('pointermove', onMove, { passive: true });
    return () => window.removeEventListener('pointermove', onMove);
  }, []);

  return (
    <div className="pointer-events-none sticky bottom-7 z-40 mt-12 flex justify-center max-sm:bottom-4">
      <div
        ref={pillRef}
        style={{
          transform: `translate3d(${offset.x}px, ${offset.y}px, 0)`,
          transition: 'transform 180ms cubic-bezier(0.22, 1, 0.36, 1)',
        }}
        className="pointer-events-auto flex items-center gap-1 rounded-full bg-surface-0 p-1 shadow-lg"
      >
        <button
          type="button"
          onClick={onSaveRecord}
          className="inline-flex h-9 items-center gap-2 rounded-full bg-brand-600 px-4 text-[13px] font-medium text-white shadow-xs transition-colors hover:bg-brand-700 active:scale-[0.98]"
        >
          <BookmarkCheck className="w-3.5 h-3.5" />
          <span>保存验证记录</span>
          {diffCount > 0 && (
            <span className="font-mono text-[12px] opacity-90 tabular-nums">
              ({diffCount}差)
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={onExportReport}
          disabled={!exportEnabled}
          title={exportTitle}
          className={`inline-flex h-9 items-center gap-1.5 rounded-full px-3 text-[13px] font-medium transition-colors ${
            exportEnabled
              ? 'text-ink-700 hover:bg-surface-2 hover:text-ink-900'
              : 'cursor-not-allowed text-ink-600 opacity-45'
          }`}
        >
          <Download
            className={`w-3.5 h-3.5 ${exportEnabled ? 'text-brand-600' : 'text-ink-600'}`}
          />
          <span className="max-sm:hidden">导出清单</span>
        </button>
      </div>
    </div>
  );
};

/* 11. Minimalist Footer with Live Tabular Clock */
export const DirectoryFooter: React.FC<{
  templateCode: string;
  onOpenMethodology: () => void;
}> = ({ templateCode, onOpenMethodology }) => {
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

  return (
    <footer className="mt-16 border-t border-border-strong pt-6 pb-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-3 px-1 text-[14px] font-medium">
        <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-ink-700">
          <span>XML × 旧平台 × 新平台三方核对</span>
          <span aria-hidden="true" className="text-ink-400">
            ·
          </span>
          <button
            type="button"
            onClick={onOpenMethodology}
            className="text-ink-900 underline decoration-border-strong underline-offset-4 transition-colors hover:decoration-ink-900"
          >
            模板 {templateCode || '标准保单'}
          </button>
        </p>
        <p className="font-mono text-[13px] text-ink-900 tabular-nums tracking-wide">
          {nowText || '--:--:--'} CST
        </p>
      </div>
    </footer>
  );
};

/* Helper Status Line Component for Intro Links (Directoryyy SponsorLink style) */
export const DirectoryActionLink: React.FC<{
  icon: React.ReactNode;
  title: string;
  detail: string;
  onClick: () => void;
}> = ({ icon, title, detail, onClick }) => (
  <button
    type="button"
    onClick={onClick}
    className="group/link -mx-1 flex w-fit max-w-full items-center gap-2.5 rounded-md px-1 py-0.5 text-left outline-none focus-visible:shadow-[var(--wb-focus)]"
  >
    <span className="grid size-8 shrink-0 place-items-center rounded-md bg-surface-0 shadow-xs text-brand-600">
      {icon}
    </span>
    <span className="text-[14px] truncate">
      <span className="font-semibold text-ink-900">{title}</span>
      <span className="text-ink-600 transition-colors group-hover/link:text-ink-900">
        : {detail}
      </span>
    </span>
    <span
      aria-hidden="true"
      className="text-[13px] text-ink-400 transition-transform duration-200 ease-out group-hover/link:translate-x-0.5 group-hover/link:-translate-y-0.5 shrink-0"
    >
      ↗
    </span>
  </button>
);

export function buildCollageCards(params: {
  xmlFileName: string;
  contNo: string;
  oldPdf: UploadedPdfDoc | null;
  newPdf: UploadedPdfDoc | null;
  checksCount: number;
  diffCount: number;
  recordsCount: number;
  onOpenXml: () => void;
  onGoVisual: () => void;
  onGoUploads: () => void;
  onGoRecords: () => void;
}): CollageCardItem[] {
  const {
    xmlFileName,
    contNo,
    oldPdf,
    newPdf,
    checksCount,
    diffCount,
    recordsCount,
    onOpenXml,
    onGoVisual,
    onGoUploads,
    onGoRecords,
  } = params;

  return [
    {
      id: 'xml',
      title: '承保中心 XML 黄金真值',
      subtitle: '承保 XML',
      tag: '基准',
      accent: 'brand',
      lines: [
        contNo || '未解析保单号',
        xmlFileName,
        '<LCCont> · <LCPol>',
      ],
      onClick: onOpenXml,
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
      id: 'three-way',
      title: '三方交叉比对核验中心',
      subtitle: '三方核对',
      tag: diffCount > 0 ? `${diffCount}差` : checksCount > 0 ? '一致' : '待核对',
      accent: diffCount > 0 ? 'danger' : 'brand',
      lines: [
        `核心核对 ${checksCount} 项`,
        `差异检出 ${diffCount} 项`,
        oldPdf && newPdf ? '三方全量模式' : '单边 / 准备中',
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
      onClick: onGoRecords,
    },
  ];
}
