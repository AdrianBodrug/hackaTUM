import { Component, type ReactNode } from 'react';

/** Keeps a broken extension from taking the review tool down with it. */
export class ErrorBoundary extends Component<{ name: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return (
        <p className="banner" role="alert">
          The {this.props.name} view could not be shown. The review tool still works: switch back to Review.
        </p>
      );
    }
    return this.props.children;
  }
}
