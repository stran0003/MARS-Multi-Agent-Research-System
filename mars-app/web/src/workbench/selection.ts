import { useState } from 'react';
import { projectPath, useQuery } from './api';
import type { Ref, RunSummary } from './types';

export function stored(key: string) {
  try { return JSON.parse(localStorage.getItem(key) || 'null') as string | null; } catch { return null; }
}
export function save(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch { /* private session */ }
}

export function useStudies(pid: string, version: number) {
  const [choice, choose] = useState<Ref>();
  const runs = useQuery<RunSummary[]>(pid ? projectPath(pid) + '/runs' : '', version);
  const key = 'mars.study.' + pid;
  const pref = choice?.project_id === pid ? choice.run_id : stored(key);
  const selected = runs.data?.find(r => r.ref.run_id === pref) ?? runs.data?.[0];
  const rid = selected?.ref.run_id ?? '';

  function chooseRun(project: string, study?: string) {
    choose(study ? {project_id: project, run_id: study} : undefined);
    if (study) save('mars.study.' + project, study);
  }
  function onDeleted() {
    // A later choice, including the same run ID in another project, must survive a slow DELETE.
    if (stored(key) === rid) save(key, null);
    runs.invalidate();
    choose(current => current?.project_id === pid && current.run_id === rid ? undefined : current);
  }
  return {runs, selected, rid, chooseRun, onDeleted};
}
