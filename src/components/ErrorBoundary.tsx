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
        <div className="min-h-screen bg-surface-1 flex items-center justify-center p-6">
          <div className="max-w-lg w-full wb-card rounded-xl p-6 space-y-4 border-danger-soft">
            <h2 className="text-base font-bold text-danger">
              工作台渲染异常
            </h2>
            <p className="text-xs text-ink-700 font-mono bg-surface-2 p-3 rounded-lg border border-border-subtle break-all">
              {this.state.errorMessage}
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="wb-btn-primary px-4 py-2"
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
