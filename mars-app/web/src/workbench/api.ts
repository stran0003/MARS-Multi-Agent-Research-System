import { useCallback, useEffect, useState } from 'react';
import type { Envelope } from './types';
import { useWarnings } from './Warnings';

export const projectsPath = '/v1/projects';
export const projectPath = (pid: string) => projectsPath + '/' + encodeURIComponent(pid);
export const runPath = (pid: string, rid: string) => projectPath(pid) + '/runs/' + encodeURIComponent(rid);

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export function request<T>(path: string, body?: unknown, signal?: AbortSignal) {
  return send<T>(path, {
    signal,
    ...(body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  });
}

export function remove(path: string) {
  return send(path, {method: 'DELETE'});
}

async function send<T>(path: string, options: RequestInit): Promise<Envelope<T>> {
  const response = await fetch(path, options);
  const value = await response.json().catch(() => null);
  if (!response.ok || !value || typeof value !== 'object' || !('data' in value) || value.completeness === 'error') {
    const detail = value?.data?.detail ?? value?.detail;
    const message = typeof detail === 'string' ? detail :
      Array.isArray(detail) ? detail.map(item => item.msg).join(', ') : 'HTTP ' + response.status;
    const id = value?.data?.request_id;
    throw new ApiError(response.status, typeof id === 'string' && id ? message + ' (追踪号 ' + id + ')' : message);
  }
  return value;
}

// A project/run change invalidates the previous data immediately. Refreshes of
// the same resource retain the last complete envelope until the next one arrives.
export function useQuery<T>(path: string, version = 0) {
  const [nonce, reload] = useState(0);
  const [result, setResult] = useState<{path: string; version: number; nonce: number; value?: Envelope<T>; error?: string}>();
  const refresh = useCallback(() => reload(old => old + 1), []);
  const invalidate = useCallback(() => {
    setResult(current => current?.path === path ? undefined : current);
    refresh();
  }, [path, refresh]);
  useEffect(() => {
    if (!path) { setResult(undefined); return; }
    const controller = new AbortController();
    request<T>(path, undefined, controller.signal).then(value => {
      if (!controller.signal.aborted) setResult({path, version, nonce, value});
    }, (error: Error) => {
      if (!controller.signal.aborted) setResult({path, version, nonce, error: error.message});
    });
    return () => controller.abort();
  }, [path, version, nonce]);
  const current = result?.path === path ? result : undefined;
  const value = current?.value;
  useWarnings(value?.warnings);
  return {
    data: value?.data, revision: value?.revision ?? '', warnings: value?.warnings ?? [],
    fetching: Boolean(path && (current?.version !== version || current?.nonce !== nonce)),
    error: current?.error ?? '', loading: Boolean(path && !current), nextCursor: value?.next_cursor ?? null, refresh, invalidate,
  };
}
