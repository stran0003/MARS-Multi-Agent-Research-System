// Existing app-level utilities run in their own document so their styles and
// project providers never mount in the six-view workspace.
import { useEffect, useState } from 'react';
import { ProjectProvider, readLocal, useProjects } from './projects';
import { ConfirmProvider } from './components/Confirm';
import { CommandBar, CommandProvider } from './components/CommandBar';
import { ProjectSwitch, NewProject } from './pages/Projects';
import { Models } from './pages/Models';
import { Reports } from './pages/Reports';
import { useT } from './prefs';
import { api, type RunSummary } from './api';
import './styles.css';
import './app-tools.css';

const query = new URLSearchParams(location.search);
const rid = query.get('rid') || undefined;
const pid = query.get('pid');
const send = (type: string, project?: string, study?: string) =>
  window.parent.postMessage({type, pid: project, rid: study}, location.origin);

function Commands() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  useEffect(() => {
    let active = true;
    api.runs().then(rows => { if (active) setRuns(rows); }, () => { if (active) setRuns([]); });
    return () => { active = false; };
  }, []);
  return <CommandProvider><CommandBar page={rid ? 'run' : 'home'} objectId={rid} runs={runs} run={runs?.find(r => r.id === rid)} embedded /></CommandProvider>;
}

function Utility() {
  const {current, loading, error} = useProjects();
  const t = useT();
  const [page, setPage] = useState(query.get('app-tool'));
  useEffect(() => {
    function route() {
      const study = location.hash.match(/^#\/runs\/([^/?]+)/)?.[1];
      if (location.hash === '#/' || study) {
        const selected = current?.id || pid || readLocal<string | undefined>('mars.project', undefined);
        send('mars:open', selected, study && decodeURIComponent(study));
      } else if (location.hash === '#/models') setPage('models');
      else if (location.hash === '#/projects/new') setPage('new');
      else setPage(query.get('app-tool'));
    }
    function close(e: KeyboardEvent) {
      if (e.key === 'Escape' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) {
        e.preventDefault();
        send('mars:close');
      }
    }
    window.addEventListener('hashchange', route);
    window.addEventListener('keydown', close);
    return () => { window.removeEventListener('hashchange', route); window.removeEventListener('keydown', close); };
  }, [current?.id]);
  if (loading) return null;
  if (error) return <p role="alert">{error}</p>;
  if (pid && pid !== current?.id && page !== 'projects') return <p>{t('请重新选择项目')}</p>;
  if (page === 'command') return <Commands />;
  return <div className="app-utility">
    {page === 'projects' && <ProjectSwitch />}
    {page === 'new' && <NewProject />}
    {page === 'configure' && <NewProject editing />}
    {page === 'models' && <Models />}
    {page === 'reports' && <Reports />}
  </div>;
}

export default function AppTools() {
  return <ConfirmProvider><ProjectProvider><Utility /></ProjectProvider></ConfirmProvider>;
}
