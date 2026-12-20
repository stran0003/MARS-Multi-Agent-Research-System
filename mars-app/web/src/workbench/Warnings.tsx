import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import type { Translate } from './types';
import { CopyButton, Drawer } from './ui';

type Register = (warnings: string[]) => () => void;
const RegisterWarnings = createContext<Register | null>(null);
const Messages = createContext<string[]>([]);

export function WarningProvider({ children }: { children: ReactNode }) {
  const [groups, setGroups] = useState<string[][]>([]);
  const register = useCallback((warnings: string[]) => {
    const group = warnings.filter(item => typeof item === 'string');
    setGroups(current => [...current, group]);
    return () => setGroups(current => current.filter(items => items !== group));
  }, []);
  return <RegisterWarnings.Provider value={register}>
    <Messages.Provider value={[...new Set(groups.flat())]}>{children}</Messages.Provider>
  </RegisterWarnings.Provider>;
}

// Each mounted query owns its warnings until the response changes or the view closes.
export function useWarnings(warnings?: string[]) {
  const register = useContext(RegisterWarnings);
  useEffect(() => {
    if (Array.isArray(warnings) && warnings.length) return register?.(warnings);
  }, [register, warnings]);
}

export function WarningBadge({ t }: { t: Translate }) {
  const messages = useContext(Messages);
  return messages.length ? <WarningList messages={messages} t={t} /> : null;
}

function WarningList({ messages, t }: { messages: string[]; t: Translate }) {
  const [open, setOpen] = useState(false);
  const title = t('数据告警', 'Data warnings') + ' (' + messages.length + ')';
  return <>
    <button type="button" className="badge amber wb-warnings" aria-label={title} title={title}
      aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}>
      <span aria-hidden="true">⚠</span>{messages.length}
    </button>
    {open && <Drawer title={title} t={t} close={() => setOpen(false)}>
      <div className="wb-stack">
        <CopyButton text={messages.join('\n')} t={t} />
        <ol className="wb-warning-list">{messages.map(message => <li key={message}>{message}</li>)}</ol>
      </div>
    </Drawer>}
  </>;
}
