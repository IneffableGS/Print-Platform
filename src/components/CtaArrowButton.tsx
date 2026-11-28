/*
 * From Uiverse.io by alexmaracinaru - https://uiverse.io/alexmaracinaru/empty-moose-12
 * MIT License, Copyright (c) alexmaracinaru (Alex Maracinaru)
 */
import React from 'react';

export interface CtaArrowButtonProps {
  label: string;
  onClick: () => void;
  className?: string;
  disabled?: boolean;
  title?: string;
  ariaExpanded?: boolean;
  ariaControls?: string;
  direction?: 'right' | 'down' | 'up';
  type?: 'button' | 'submit' | 'reset';
}

export const CtaArrowButton: React.FC<CtaArrowButtonProps> = ({
  label,
  onClick,
  className = '',
  disabled = false,
  title,
  ariaExpanded,
  ariaControls,
  direction = 'right',
  type = 'button',
}) => {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      title={title}
      aria-expanded={ariaExpanded}
      aria-controls={ariaControls}
      data-direction={direction}
      className={`wb-cta-arrow ${className}`.trim()}
    >
      <span className="wb-cta-arrow-label">{label}</span>
      <svg
        className="wb-cta-arrow-icon"
        viewBox="0 0 46 16"
        width="30"
        height="10"
        fill="none"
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
};
