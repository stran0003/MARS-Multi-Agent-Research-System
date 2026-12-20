import { Component, type ErrorInfo, type ReactNode } from 'react';
import type { Translate } from './types';
import { CopyButton } from './ui';

interface Props {
  resetKey: string;
  viewName: string;
  t: Translate;
  children: ReactNode;
}

interface State {
  resetKey: string;
  error: Error | null;
  componentStack: string;
}

export class ViewErrorBoundary extends Component<Props, State> {
  state: State = { resetKey: this.props.resetKey, error: null, componentStack: '' };

  static getDerivedStateFromProps({ resetKey }: Props, state: State) {
    return resetKey === state.resetKey ? null : { resetKey, error: null, componentStack: '' };
  }

  static getDerivedStateFromError(reason: unknown) {
    return { error: reason instanceof Error ? reason : new Error(String(reason)) };
  }

  componentDidCatch(_error: Error, info: ErrorInfo) {
    this.setState({ componentStack: info.componentStack?.trim() ?? '' });
  }

  render() {
    const { children, viewName, t } = this.props;
    const { error, componentStack } = this.state;
    if (!error) return children;

    const message = error.name + ': ' + error.message;
    const errorStack = error.stack?.includes(message) ? error.stack : [message, error.stack].filter(Boolean).join('\n');
    const stack = [errorStack, componentStack && t('组件栈', 'Component stack') + '\n' + componentStack]
      .filter(Boolean).join('\n\n');
    const diagnostic = viewName + '\n' + stack;
    return <section className="panel wb-stack wb-failure" role="alert">
      <h2>{viewName} · {t('视图加载失败', 'View failed to render')}</h2>
      <p className="rose">{message}</p>
      <details className="wb-raw">
        <summary>{t('查看错误栈与组件栈', 'Show error and component stacks')}</summary>
        <pre>{stack}</pre>
      </details>
      <div className="wb-row">
        <CopyButton text={diagnostic} t={t} />
        <button className="btn" onClick={() => this.setState({ error: null, componentStack: '' })}>
          {t('重试', 'Retry')}
        </button>
      </div>
    </section>;
  }
}
