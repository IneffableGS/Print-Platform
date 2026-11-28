import React from 'react';

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage:
        error instanceof Error ? error.message : String(error || '未知前端异常'),
    };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-transparent relative flex items-center justify-center p-6">
          <div className="max-w-lg w-full wb-glass-modal p-7 sm:p-8 space-y-5">
            <h2 className="wb-subtitle text-danger">
              工作台渲染异常
            </h2>
            <p className="wb-data text-ink-700 bg-surface-2/85 p-4 rounded-none border border-border-subtle break-all leading-relaxed">
              {this.state.errorMessage}
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="wb-btn-primary"
            >
              重新加载工作台
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
