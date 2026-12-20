import { useCallback, useEffect, useState } from 'react';
import { useConfirm } from './components/Confirm';

type Action = 'stop' | 'resume';

function useTaskPoll<T>(read: () => Promise<T>, interval: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    const load = () => read().then((value) => {
      if (alive) {
        setData(value);
        setError('');
      }
    }, (e: Error) => alive && setError(e.message));
    load();
    const timer = window.setInterval(load, interval);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [read, interval]);
  return { data, error, setData, setError };
}

export function useTaskList<T>(read: () => Promise<T[]>) {
  const { data: items, error } = useTaskPoll(read, 15000);
  return { items, error };
}

export function useTaskDetail<T>(
  id: string, read: (id: string) => Promise<T>,
  send: (id: string, action: Action) => Promise<unknown>, prompts: Record<Action, string>,
) {
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => read(id), [id, read]);
  const { data, error, setData, setError } = useTaskPoll(load, 10000);
  const control = async (action: Action) => {
    if (!(await confirm(prompts[action]))) return;
    setBusy(true);
    try {
      await send(id, action);
      setData(await load());
      setError('');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { data, error, busy, control };
}
