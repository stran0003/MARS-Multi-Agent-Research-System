import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { usePrefs } from '../prefs';
import { projectsPath, runPath, useQuery } from './api';
import { save, stored, useStudies } from './selection';
import { navigation, type Project, type RunSummary, type ViewId, type ViewProps } from './types';
import { MainNav } from './MainNav';
import { RunNotice } from './RunNotice';
import { ViewErrorBoundary } from './ErrorBoundary';
import { WarningBadge, WarningProvider } from './Warnings';
import { Drawer, Icon, Notice, stateLabel } from './ui';
import { DeleteStudyButton, ToolPanel, type Tool, toolTitles, type ControlAction } from './ToolPanel';
import './workbench.css';

const views = {
  system: lazy(() => import('./views/SystemView')),
  literature: lazy(() => import('./views/LiteratureView')),
  proposals: lazy(() => import('./views/ProposalsView')),
  evolution: lazy(() => import('./views/EvolutionView')),
  trace: lazy(() => import('./views/TraceView')),
  memory: lazy(() => import('./views/MemoryView')),
};

function currentView() {
  return navigation.find(([id]) => location.hash === '#/' + id)?.[0] ?? 'system';
}

export default function WorkbenchShell() {
  return <WarningProvider><Workspace /></WarningProvider>;
}

function Workspace() {
  const {lang, setLang, theme, setTheme} = usePrefs();
  const t = useCallback((zh: string, en: string) => lang === 'zh' ? zh : en, [lang]);
  const [compact, setCompact] = useState(() => innerWidth <= 900 || stored('mars.rail') === 'small');
  const [view, setView] = useState<ViewId>(currentView);
  const [target, setTarget] = useState<string>();
  const [tool, setTool] = useState<Tool>();
  const [intent, setIntent] = useState<{run: RunSummary; action: ControlAction}>();
  const [full, setFull] = useState(false);
  const [traceLoading, setTraceLoading] = useState(false);
  const [version, update] = useState(0);
  const refresh = useCallback(() => update(x => x + 1), []);
  const [projectId, chooseProject] = useState(() => stored('mars.project'));
  const projects = useQuery<Project[]>(projectsPath);
  const project = projects.data?.find(p => p.project_id === projectId) ?? projects.data?.[0];
  const pid = project?.project_id ?? '';
  const {runs, selected, rid, chooseRun, onDeleted} = useStudies(pid, version);
  const summary = useQuery<RunSummary>(rid ? runPath(pid, rid) : '', version);
  const run = summary.data ?? selected ?? null;
  const [status, tone] = stateLabel(run?.state ?? '', t);
  const dark = theme === 'dark';
  const close = () => setTool(undefined);
  const navigate = useCallback((id: ViewId, to?: string) => {
    setTarget(to);
    setView(id);
    if (location.hash !== '#/' + id) history.pushState(null, '', '#/' + id);
    if (innerWidth <= 700) setCompact(true);
    window.scrollTo(0, 0);
    setTool(undefined);
  }, []);
  function open(pid: string, rid?: string) {
    chooseProject(pid);
    chooseRun(pid, rid);
    if (pid) save('mars.project', pid);
    navigate('system', view === 'system' ? target : undefined);
  }

  useEffect(() => {
    if (pid) save('mars.project', pid);
  }, [pid]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setTool(previous => previous === 'command' ? undefined : 'command');
      }
      if (e.key === 'Escape' && innerWidth <= 700) setCompact(true);
    };
    const change = () => { setTarget(undefined); setView(currentView()); close(); };
    const resize = () => setCompact(innerWidth <= 900 || stored('mars.rail') === 'small');
    const fullscreen = () => setFull(Boolean(document.fullscreenElement));
    window.addEventListener('keydown', onKey);
    window.addEventListener('hashchange', change);
    window.addEventListener('resize', resize);
    document.addEventListener('fullscreenchange', fullscreen);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('hashchange', change);
      window.removeEventListener('resize', resize);
      document.removeEventListener('fullscreenchange', fullscreen);
    };
  }, []);
  useEffect(() => {
    if (!rid || !['blue', 'amber'].includes(tone) || summary.loading || summary.fetching || traceLoading) return;
    const timer = setInterval(() => { if (!document.hidden) refresh(); }, view === 'trace' ? 20000 : 10000);
    return () => clearInterval(timer);
  }, [rid, tone, view, refresh, summary.loading, summary.fetching, traceLoading, version]);

  function openControls(action?: ControlAction) {
    setIntent(run && action ? {run, action} : undefined);
    setTool('control');
  }
  const startStudy = () => setTool('start');
  const props: ViewProps = {pid, rid, run, t, navigate, target, version, refresh, setTraceLoading, startStudy, readOnly: project?.read_only ?? true, revision: summary.revision};
  const View = views[view];
  const [, zh, en] = navigation.find(([id]) => id === view)!;
  const viewName = t(zh, en);
  const resetKey = JSON.stringify([pid, rid, view, target]);
  const toolTitle = tool ? t(toolTitles[tool][0], toolTitles[tool][1]) : '';
  const error = projects.error || runs.error || summary.error;
  const start = t('新建研究', 'New research');
  const settings = t('设置', 'Settings');
  const toggle = t('切换侧栏', 'Toggle sidebar');
  const focus = full ? t('退出全屏', 'Exit full screen') : t('全屏专注', 'Full screen');
  const mode = dark ? t('浅色', 'Light theme') : t('深色', 'Dark theme');
  const command = t('研究指令', 'Commands');
  const create = t('新建项目文件夹', 'New project folder');
  const browse = t('打开已有项目', 'Open project');
  return <div className={'wb-shell' + (compact ? ' compact' : '')}>
    {!compact && innerWidth <= 700 && <button className="wb-shade" aria-label={toggle} onClick={() => setCompact(true)} />}
    <aside className="wb-side">
      <div className="brand" aria-label="MARS">
        <svg width="26" height="26" viewBox="0 0 28 28" aria-hidden="true">
          <circle cx="14" cy="14" r="11" fill="#ff9568" />
          <path d="M5 20q10 0 19-9a10.5 10.5 0 0 1-19 9" fill="#e96b51" />
          <path d="M5 19C-6 21 12 15 23 8c10-2-3 9-17 12" stroke="var(--text)" strokeWidth="1.6" fill="none" />
          <path d="M6 21Q18 19 24 12" stroke="var(--card)" strokeWidth="1.6" fill="none" />
        </svg><strong>MARS</strong>
      </div>
      <button className="side-item new" title={start} aria-label={start} onClick={startStudy}><Icon name="plus" /><span>{start}</span></button>
      <MainNav view={view} t={t} navigate={navigate} />
      <div className="side-footer">
        <button className="side-item" aria-label={command} title={command + ' (Ctrl/⌘ K)'} onClick={() => setTool('command')}>
          <Icon name="chat" /><span>{command}</span><kbd>⌘K</kbd>
        </button>
        <div className="side-options">
          <button className="icon-btn" title={mode} aria-label={mode} onClick={() => setTheme(dark ? 'light' : 'dark')}><Icon name={dark ? 'sun' : 'moon'} /></button>
          <button className="icon-btn" title={t('English','中文')} aria-label={t('English','中文')} onClick={() => setLang(lang === 'zh' ? 'en' : 'zh')}>{t('EN', '中')}</button>
        </div>
      </div>
    </aside>
    <div className="wb-stage">
      <header className="wb-top">
        <button className="icon-btn" title={toggle} aria-label={toggle} aria-expanded={!compact}
          onClick={() => { if (innerWidth > 900) save('mars.rail', compact ? 'large' : 'small'); setCompact(!compact); }}><Icon name="panel" /></button>
        <label className="crumb" title={project?.name}>
          <span>{project?.name || t('项目', 'Project')}</span><Icon name="down" size={14} />
          <select aria-label={t('项目', 'Project')} value={pid} onChange={e => e.target.value ? open(e.target.value) : setTool('projects')}>
            {!pid && <option disabled value="">{t('选择项目','Select a project')}</option>}
            {projects.data?.map(p => <option key={p.project_id} value={p.project_id}>{p.name}</option>)}
            <option value="">{t('项目管理', 'Manage projects')}</option>
          </select>
        </label>
        <span className="crumb-sep">/</span>
        <label className="crumb research" title={run?.title}>
          <span>{run?.title || t('当前研究', 'Research')}</span><Icon name="down" size={14} />
          <select aria-label={t('当前研究','Current research')} value={rid} onChange={e => e.target.value ? open(pid,e.target.value) : startStudy()}>
            {!rid && <option disabled value="">{t('当前研究','Research')}</option>}
            {runs.data?.map(item => <option key={item.ref.run_id} value={item.ref.run_id}>{item.title}</option>)}
            <option value="">+ {start}</option>
          </select>
        </label>
        <DeleteStudyButton run={run} t={t} readOnly={props.readOnly} onDelete={() => openControls('delete')} />
        {run ? <button className={'status badge ' + tone} onClick={() => openControls()}><i />{status}<Icon name="down" size={12}/></button> : <span className="status" />}
        <WarningBadge t={t} />
        <button className="icon-btn" title={settings} aria-label={settings} onClick={() => setTool('settings')}><Icon name="settings" /></button>
        <button className="icon-btn" title={focus} aria-label={focus} onClick={() => {
          if (document.fullscreenElement) void document.exitFullscreen();
          else void document.documentElement.requestFullscreen().catch(() => setCompact(true));
        }}><Icon name={full ? 'contract' : 'expand'} /></button>
      </header>
      <RunNotice {...props} view={view} openControls={openControls} openModels={() => setTool('models')} />
      <main className="wb-main">
        {error || projects.loading || runs.loading ? <Notice error={error} t={t} retry={() => { projects.refresh(); refresh(); }} />
          : !pid || (!rid && view !== 'memory') ? <section className="panel wb-stack wb-welcome">
            <Icon name="folder" size={32} /><h1>{project?.name ?? t('开始一项研究','Start a study')}</h1>
            <div className="wb-row">
              {pid && <button className="primary" onClick={startStudy}>{start}</button>}
              <button className="btn" onClick={() => setTool('projects')}>{browse}</button>
              <button className={pid ? 'btn' : 'primary'} onClick={() => setTool('new')}>{create}</button>
            </div>
          </section> : <ViewErrorBoundary resetKey={resetKey} viewName={viewName} t={t}>
            <Suspense fallback={<Notice t={t} />}><View key={resetKey} {...props} /></Suspense>
          </ViewErrorBoundary>}
      </main>
    </div>
    {tool && <Drawer key={tool} resizeKey={tool} defaultWidth={tool === 'command' ? 680 : undefined} title={toolTitle} close={close} t={t} wide={['projects','new','models','reports','configure'].includes(tool)}>
      <ViewErrorBoundary resetKey={resetKey} viewName={viewName + ' · ' + toolTitle} t={t}>
        <ToolPanel {...props} tool={tool} setTool={setTool} project={project} onDeleted={onDeleted}
          initialAction={intent?.run === run ? intent.action : undefined}
          open={(id, study) => { projects.refresh(); refresh(); open(id, study); }} />
      </ViewErrorBoundary>
    </Drawer>}
  </div>;
}
