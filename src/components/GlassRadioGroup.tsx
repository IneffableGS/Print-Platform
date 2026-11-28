/*
From Uiverse.io by june7011 - https://uiverse.io/june7011/kind-donkey-56
MIT License, Copyright (c) Smit-Prajapati (Smit Prajapati), june7011 (Qihai)
*/

import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';

export interface GlassRadioOption<T extends string = string> {
  value: T;
  label: React.ReactNode;
  numeric?: boolean;
  title?: string;
  disabled?: boolean;
}

export interface GlassRadioGroupProps<T extends string = string> {
  ariaLabel: string;
  value: T;
  options: ReadonlyArray<GlassRadioOption<T>>;
  onChange: (value: T) => void;
  className?: string;
  fullWidth?: boolean;
  tall?: boolean;
  numeric?: boolean;
  orientation?: 'horizontal' | 'vertical';
}

interface GliderMetrics {
  x: number;
  y: number;
  w: number;
  h: number;
  ready: boolean;
}

export function GlassRadioGroup<T extends string = string>({
  ariaLabel,
  value,
  options,
  onChange,
  className = '',
  fullWidth = false,
  tall = false,
  numeric = false,
  orientation = 'horizontal',
}: GlassRadioGroupProps<T>) {
  const reactId = useId();
  const groupName = `wb-radio-${reactId}`;
  const containerRef = useRef<HTMLDivElement | null>(null);
  const labelRefs = useRef<Array<HTMLLabelElement | null>>([]);
  const [glider, setGlider] = useState<GliderMetrics>({ x: 0, y: 0, w: 0, h: 0, ready: false });
  const [animated, setAnimated] = useState(false);

  const selectedIndex = Math.max(
    0,
    options.findIndex((opt) => opt.value === value)
  );

  const measureGlider = useCallback(() => {
    const activeLabel = labelRefs.current[selectedIndex];
    if (!activeLabel || activeLabel.offsetWidth <= 0 || activeLabel.offsetHeight <= 0) {
      return;
    }
    const nextX = activeLabel.offsetLeft;
    const nextY = activeLabel.offsetTop;
    const nextW = activeLabel.offsetWidth;
    const nextH = activeLabel.offsetHeight;
    setGlider((prev) => {
      if (
        prev.ready &&
        prev.x === nextX &&
        prev.y === nextY &&
        prev.w === nextW &&
        prev.h === nextH
      ) {
        return prev;
      }
      return { x: nextX, y: nextY, w: nextW, h: nextH, ready: true };
    });
  }, [selectedIndex]);

  useLayoutEffect(() => {
    measureGlider();
  }, [measureGlider, options, orientation]);

  useEffect(() => {
    const rafId = window.requestAnimationFrame(() => {
      setAnimated(true);
    });
    return () => window.cancelAnimationFrame(rafId);
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(() => {
        measureGlider();
      });
      ro.observe(container);
      for (const lbl of labelRefs.current) {
        if (lbl) ro.observe(lbl);
      }
    }

    const onWindowResize = () => measureGlider();
    window.addEventListener('resize', onWindowResize);

    if (typeof document !== 'undefined' && 'fonts' in document) {
      void (document as Document & { fonts?: FontFaceSet }).fonts?.ready.then(() => {
        measureGlider();
      });
    }

    return () => {
      ro?.disconnect();
      window.removeEventListener('resize', onWindowResize);
    };
  }, [measureGlider, options.length, orientation]);

  const inlineVars: React.CSSProperties = {
    '--wb-radio-count': Math.max(1, options.length),
    '--wb-radio-index': selectedIndex,
    ...(glider.ready
      ? {
          '--wb-glider-x': `${glider.x}px`,
          '--wb-glider-y': `${glider.y}px`,
          '--wb-glider-w': `${glider.w}px`,
          '--wb-glider-h': `${glider.h}px`,
        }
      : {}),
  } as React.CSSProperties;

  const rootClasses = [
    'wb-radio-group',
    orientation === 'vertical' ? 'wb-radio-group-vertical' : '',
    animated ? 'is-animated' : '',
    fullWidth ? 'wb-radio-group-full' : '',
    tall ? 'wb-radio-group-tall' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div
      ref={containerRef}
      role="radiogroup"
      aria-label={ariaLabel}
      style={inlineVars}
      className={rootClasses}
    >
      {options.map((opt, idx) => {
        const inputId = `${groupName}-${idx}`;
        const checked = idx === selectedIndex;
        return (
          <React.Fragment key={opt.value}>
            <input
              id={inputId}
              name={groupName}
              type="radio"
              className="wb-radio-input"
              checked={checked}
              disabled={opt.disabled}
              onChange={() => {
                if (!opt.disabled) onChange(opt.value);
              }}
            />
            <label
              ref={(el) => {
                labelRefs.current[idx] = el;
              }}
              htmlFor={inputId}
              title={opt.title}
              className={`wb-radio-label${(opt.numeric ?? numeric) ? ' wb-num' : ''}`}
            >
              {opt.label}
            </label>
          </React.Fragment>
        );
      })}

      <div className="wb-glider-track" aria-hidden="true">
        <div className="wb-glider" />
      </div>
    </div>
  );
}
