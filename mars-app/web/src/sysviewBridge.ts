import type { Lang, Theme } from './prefs';

// The workbench uses its light palette by default, even for the legacy "system" preference.
export function sysviewUrl(pid: string, rid: string, lang: Lang, theme: Theme) {
  const query = new URLSearchParams({
    project: pid, run: rid, lang, theme: theme === 'dark' ? 'dark' : 'light',
  });
  return '/api/sysview/page?' + query;
}
