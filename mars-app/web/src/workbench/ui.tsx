import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { Translate } from './types';
import { isRunning } from './studyStatus';

const paths = {
  system: 'M3 3h7v6H3zM14 15h7v6h-7zM3 15h7v6H3zM6.5 9v6m0-3h11v3',
  literature: 'M12 6C9 4 5 4 2.5 5v14Q7 17 12 20q5-3 9.5-1V5Q17 3 12 6v14',
  proposals: 'M9 17c0-3-4-4-4-9a7 7 0 0 1 14 0c0 5-4 6-4 9zM10 21h4',
  evolution: 'M8 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M8 19a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M21 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M5.5 7.5v9c0-6 13-1.5 13-8',
  trace: 'M3 4h10v4H3zM7 11h13v3H7zM12 17h7v3h-7z',
  memory: 'M4 6c0-5 16-5 16 0s-16 5-16 0v12c0 5 16 5 16 0V6M4 12c0 5 16 5 16 0',
  plus: 'M12 4v16M4 12h16',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  panel: 'M3 4h18v16H3zM9 4v16',
  down: 'm6 9 6 6 6-6',
  next: 'm9 6 6 6-6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  settings: 'M9.5 3 10 1.8h4L15 5l2 .9 3-1 2 3.5-2.4 2.4v2.4l2.4 2.4-2 3.5-3-1-2 .9-1 3h-4l-1-3-2-.9-3 1-2-3.5 2.4-2.4v-2.4L2 8.4l2-3.5 3 1L9 5zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  expand: 'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  contract: 'M9 3v6H3m12-6v6h6m0 6h-6v6M3 15h6v6',
  moon: 'M21 14A9.5 9.5 0 0 1 10 3a9.5 9.5 0 1 0 11 11',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2',
  chat: 'M21 13a6 6 0 0 1-6 6H9l-5 3v-5a6 6 0 0 1-2-4V9a6 6 0 0 1 6-6h7a6 6 0 0 1 6 6zM7 9h9m-9 4h6',
  close: 'm5 5 14 14M19 5 5 19',
  check: 'm5 12 4 4L19 6',
  play: 'M6 3v18l14-9z',
  pause: 'M8 4v16M16 4v16',
  prev: 'M6 5v14M18 5v14L9 12z',
  skip: 'M18 5v14M6 5v14l9-7z',
  shield: 'm12 2 8 3v6c0 5-5 9-8 11-3-2-8-6-8-11V5zM9 11l2 2 4-4',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  code: 'm7 6-5 6 5 6m10 0 5-6-5-6M14 3l-4 18',
  lab: 'M8 3h8m-6 0v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
  flag: 'M5 22V4c6-5 8 5 15 0v10c-7 5-9-5-15 0',
  table: 'M3 4h18v16H3zM3 10h18M3 15h18M10 10v10',
  file: 'M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h5',
  folder: 'M3 19V4h7l2 3h9v12z',
  download: 'M4 16v5h16v-5M12 3v13m-5-5 5 5 5-5',
  warning: 'M12 6v8m0 4v.1',
};
export type IconName = keyof typeof paths;
export function Icon({name, size = 18}: {name: IconName; size?: number}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}

export function Drawer({title, close, t, children, wide = false, defaultWidth = wide ? 830 : 520, resizeKey}: {
  title: string; close: () => void; t: Translate; children: ReactNode; wide?: boolean; defaultWidth?: number; resizeKey?: string;
}) {
  const key = resizeKey && 'mars.drawer.width.' + resizeKey;
  const [width, setWidth] = useState(() => {
    try {
      const stored = key && Number(localStorage.getItem(key));
      if (stored && Number.isFinite(stored) && stored > 0) return stored;
    } catch { /* Storage is optional. */ }
    return defaultWidth;
  });
  const [viewport, setViewport] = useState(window.innerWidth);
  const [drag, setDrag] = useState<{id: number; offset: number} | null>(null);
  const clamp = (value: number) => Math.max(380, Math.min(Math.round(viewport * 0.92), value));
  const hint = t('拖动调整宽度，双击重置', 'Drag to resize, double-click to reset');
  useEffect(() => {
    const resize = () => setViewport(window.innerWidth);
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  function save(value?: number) {
    if (!key) return;
    try {
      if (value === undefined) localStorage.removeItem(key);
      else localStorage.setItem(key, String(value));
    } catch { /* Storage is optional. */ }
  }
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  const label = t('关闭', 'Close');
  return <dialog ref={ref} aria-label={title} style={{width: clamp(width)}} className={'wb-drawer' + (drag ? ' wb-resizing' : '')}
    onCancel={close} onClick={e => { if (e.target === ref.current && e.clientX < ref.current.getBoundingClientRect().left) close(); }}>
    <div className="wb-drawer-resize" title={hint} aria-label={hint} role="separator" aria-orientation="vertical"
      onPointerDown={e => {
        if (e.button !== 0 || drag) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        setDrag({id: e.pointerId, offset: clamp(width) + e.clientX});
      }}
      onPointerMove={e => { if (drag?.id === e.pointerId) setWidth(clamp(drag.offset - e.clientX)); }}
      onLostPointerCapture={e => {
        if (drag?.id === e.pointerId) { setDrag(null); save(width); }
      }}
      onDoubleClick={() => { setWidth(defaultWidth); save(); }} />
    <header><h2>{title}</h2><button className="icon-btn" aria-label={label} title={label} onClick={close}><Icon name="close" /></button></header>
    <div className="wb-drawer-body">{children}</div>
  </dialog>;
}

export function CopyButton({text, t, label}: {text: string; t: Translate; label?: string}) {
  const [status, setStatus] = useState('');
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(''), 2500);
    return () => clearTimeout(timer);
  }, [status, text]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus(t('已复制', 'Copied'));
    } catch {
      setStatus(t('复制失败，请手动复制', 'Copy failed. Copy manually.'));
    }
  }
  return <button type="button" className="btn" onClick={copy} aria-live="polite">
    {status || label || t('复制诊断信息', 'Copy diagnostics')}
  </button>;
}

export function Raw({value, t, title}: {value: unknown; t: Translate; title?: string}) {
  return <details className="wb-raw"><summary>{title ?? t('查看原始记录', 'View raw record')}</summary><pre>{JSON.stringify(value, null, 2)}</pre></details>;
}
export function Notice({error, retry, t}: {error?: string; retry?: () => void; t: Translate}) {
  return <div className="panel empty" role="status">{error ? <>{error} <button className="btn" onClick={retry}>{t('重试', 'Retry')}</button></> : t('正在读取…', 'Loading…')}</div>;
}

export const roundLabel = (key: string, t: Translate) => t('第 ' + key.slice(1) + ' 轮', 'Round ' + key.slice(1));
export function roundsOf(rows: {round_id: string}[]) {
  return Array.from(new Set(rows.map(row => row.round_id))).sort((a, b) => Number(a.slice(1)) - Number(b.slice(1)));
}

export function stateLabel(state: string, t: Translate) {
  if (['completed', 'success', 'finished'].includes(state)) return [t('已完成', 'Completed'), 'green'];
  if (['failed', 'error'].includes(state)) return [t('失败', 'Failed'), 'rose'];
  if (['awaiting_approval', 'waiting_approval'].includes(state)) return [t('待确认', 'Review'), 'amber'];
  if (['interrupted', 'stopped', 'paused'].includes(state)) return [t('已暂停', 'Paused'), 'amber'];
  if (isRunning({state})) return [t('运行中', 'Running'), 'blue'];
  return [state, 'muted'];
}
