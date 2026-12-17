import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "Unexpected interface error" };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("LEADFORGE interface error", error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-ink-950 p-6 text-slate-200">
          <div className="glass-panel max-w-lg p-6 text-center">
            <h1 className="font-display text-xl font-semibold text-white">Something went wrong in the interface</h1>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">{this.state.message}</p>
            <p className="mt-2 text-xs leading-relaxed text-slate-500">
              The backend and stored data are unaffected. Reload the page to try again.
            </p>
            <button type="button" className="btn-primary mt-5" onClick={() => window.location.reload()}>
              Reload LEADFORGE AI
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
