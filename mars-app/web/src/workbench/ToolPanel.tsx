import { ConstraintField } from '../components/ConstraintField';
import { StudyGates, buildContractGates, formatGateSummary, type StudyGateRow } from '../components/StudyGates';
import { useEffect, useRef, useState } from 'react';
import { projectPath, remove, request, runPath } from './api';
import { isRunning } from './studyStatus';
import type { Project, Ref, ViewProps } from './types';
import { Icon, stateLabel, type IconName } from './ui';

export const toolTitles = {
  settings: ['设置', 'Settings'], start: ['新建研究', 'New research'], command: ['研究指令', 'Research commands'],
  projects: ['项目管理', 'Projects'], new: ['新建项目文件夹', 'New project folder'], models: ['模型连接', 'Model connections'],
  reports: ['报告导出', 'Export reports'], configure: ['项目设置', 'Project settings'], control: ['运行状态', 'Run status'],
} as const;
export type Tool = keyof typeof toolTitles;
export type ControlAction = 'delete' | 'resume';
type Props = ViewProps & {
  tool: Tool; project?: Project; open: (pid: string, rid?: string) => void;
  setTool: (tool?: Tool) => void;
  initialAction?: ControlAction;
  onDeleted: () => void;
};

function AppTool({tool, pid, rid, open, setTool, t}: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    const receive = (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== location.origin) return;
      if (event.data?.type === 'mars:open') open(event.data.pid, event.data.rid);
      if (event.data?.type === 'mars:close') setTool();
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, [open, setTool]);
  const query = new URLSearchParams({'app-tool': tool, pid, rid});
  return <iframe className="wb-frame" ref={frame} title={t(toolTitles[tool][0], toolTitles[tool][1])} src={'/?' + query} />;
}

const studyLimits = [
  ['proposers', '每次调研独立提案数', 'Proposals per survey', 2],
  ['routes', '每轮入选并行路线数', 'Parallel routes per round', 3],
  ['max_iterations_per_route', '每条路线最多演进代数', 'Generations per route', 5],
  ['max_step1_rounds', '最多调研-进化循环轮数', 'Survey cycles', 3],
  ['max_rounds', '总演进轮次上限', 'Total evolution rounds', 15],
  ['max_families', '总路线家族上限', 'Total route families', 9],
  ['screen_steps', '筛选训练轮数 (epoch)', 'Screen epochs', 10],
  ['verify_steps', '复验训练轮数 (epoch)', 'Verify epochs', 20],
  ['seed_count', '筛选随机种子数', 'Screen seed count', 1],
  ['codingagent_minutes', '每轮编码限时（分钟）', 'Coding minutes / gen', 30],
  ['step1_minutes', '调研总时限（分钟）', 'Survey limit (min)', 360],
] as const;

const flatBudgetKeys = new Set([
  'proposers', 'routes', 'max_iterations_per_route', 'max_step1_rounds',
  'max_rounds', 'max_families', 'codingagent_minutes', 'step1_minutes',
]);

function NewStudy({pid, run, open, t}: Props) {
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  const [constraintText, setConstraintText] = useState('');
  const constraints = constraintText.split('\n').map(line => line.trim()).filter(Boolean);
  const [gates, setGates] = useState<StudyGateRow[]>(() => [{
    metric: run?.metric ?? '',
    bound: 'max_worse',
    value: '',
    placeholder: '0.3',
  }]);
  const [metricLabels, setMetricLabels] = useState<Record<string, string>>({});
  const [budget, setBudget] = useState<Record<string, string>>(() =>
    Object.fromEntries(studyLimits.map(([key,,, value]) => [key, String(value)])));
  const [external, setExternal] = useState(true);
  const [continuous, setContinuous] = useState(true);
  const [docContext, setDocContext] = useState(true);
  const [docDomain, setDocDomain] = useState(true);
  const [docImplement, setDocImplement] = useState(true);
  const switches = [
    {label: t('开启外部文献调研', 'External literature search'), enabled: external, change: setExternal},
    {label: t('注入背景知识库 (context/*.md)', 'Inject background docs (context/*.md)'), enabled: docContext, change: setDocContext},
    {label: t('注入领域研究说明 (domain.md)', 'Inject domain prompt (domain.md)'), enabled: docDomain, change: setDocDomain},
    {label: t('注入编码实现规范 (implement.md)', 'Inject coding prompt (implement.md)'), enabled: docImplement, change: setDocImplement},
    {label: t('开启持续多轮演进', 'Continuous evolution'), enabled: continuous, change: setContinuous},
  ];
  const [mode, setMode] = useState('key');
  const [id, setId] = useState(() => 'study-' + Date.now());
  const [contract, setContract] = useState('');
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit() {
    setBusy(true);
    setError('');
    try {
      const result = await request<Ref>(projectPath(pid) + '/runs', {run_id: id, contract_yaml: contract, human_approval: mode !== 'ai'});
      open(pid, result.data.run_id);
    } catch (reason) { setError((reason as Error).message); setBusy(false); }
  }
  return <form className="wb-stack" onSubmit={e => {
    e.preventDefault();
    if (confirm) { void submit(); return; }
    const seedCount = Math.max(1, Math.min(5, Math.round(Number(budget.seed_count) || 1)));
    const seeds = Array.from({length: seedCount}, (_, i) => i === 0 ? 20260903 : 20260903 + i);
    const flatBudget = Object.fromEntries(
      studyLimits.filter(([key]) => flatBudgetKeys.has(key)).map(([key]) => [key, Number(budget[key])]),
    );
    const screenSteps = Math.max(1, Math.round(Number(budget.screen_steps) || 10));
    const verifySteps = Math.max(1, Math.round(Number(budget.verify_steps) || 20));
    const activeGates = buildContractGates(gates);
    setContract(JSON.stringify({title: title.trim(), objective: objective.trim(), constraints,
      targets: {gates: activeGates},
      budget: {
        ...flatBudget,
        hours: 72,
        debate_rounds: 1,
        repair_turns: 4,
        screen: {steps: screenSteps, seeds, margin_floor: 0},
        verify: {steps: verifySteps, seed: seeds[0], seeds: [seeds[0]]},
      },
      external_research: external,
      external_docs: {context_sources: docContext, domain: docDomain, implement: docImplement},
      strategy: {continuous_evolution: continuous, defer_holdout: true},
      approval_mode: mode}, null, 2));
    setConfirm(true);
  }}>
    {confirm ? <>
      <h3>{t('确认研究约定','Review research contract')}</h3>
      <label>{t('运行标识','Run ID')}<input value={id} required pattern="[A-Za-z0-9][A-Za-z0-9_.\-]{0,79}" onChange={e => setId(e.target.value)} /></label>
      <p>{t('审批方式','Approval mode')} · {mode === 'key' ? t('关键节点','Key decisions') : mode === 'step' ? t('逐步确认','Every step') : t('自动执行','Automatic')}</p>
      <p>{title}</p><p>{objective}</p>
      {constraints.length > 0 && <p>{t('硬约束','Hard constraints')} · {constraints.length}</p>}
      {buildContractGates(gates).length > 0
        ? buildContractGates(gates).map((g, i) => <p key={i}>{formatGateSummary(g, t, metricLabels)}</p>)
        : <p>{t('项目主指标', 'Project metric')}</p>}
      <div className="wb-study-grid">
        {studyLimits.map(([key, zh, en]) => <span key={key}>{t(zh, en)} · <strong>{budget[key]}</strong></span>)}
        {switches.map(({label, enabled}) => <span key={label}>{label} · {enabled ? t('是','Yes') : t('否','No')}</span>)}
      </div>
      <details><summary>{t('查看完整约定','View full contract')}</summary><pre className="wb-code">{contract}</pre></details>
      <p className="amber">{t('启动后会在当前项目执行研究并消耗算力。','Starting uses compute in the current project.')}</p>
      {error && <div className="rose" role="alert">{error}</div>}
      <div className="wb-row"><button className="btn" type="button" disabled={busy} onClick={() => setConfirm(false)}>{t('上一步','Back')}</button>
        <button className="primary" disabled={busy || !contract.trim()}>{t('确认并启动','Confirm and start')}</button></div>
    </> : <>
      <label>{t('研究名称','Study name')}<input value={title} required onChange={e => setTitle(e.target.value)} /></label>
      <label>{t('研究目标','Research objective')}<textarea rows={3} value={objective} required onChange={e => setObjective(e.target.value)} /></label>
      <ConstraintField projectId={pid} t={t} value={constraintText} onChange={setConstraintText} />
      <StudyGates projectId={pid} fallbackMetric={run?.metric ?? ''} rows={gates} onChange={setGates} onLabels={setMetricLabels} t={t} />
      <section>
        <h3>{t('调研与演进参数','Research and evolution')}</h3>
        <div className="wb-study-grid">
          {studyLimits.map(([key, zh, en]) => <label key={key}>{t(zh, en)}
            <input type="number" required min={1} step={1} value={budget[key]}
              onChange={e => setBudget({...budget, [key]: e.target.value})} />
          </label>)}
          {switches.map(({label, enabled, change}) => <label key={label}>
            <input type="checkbox" checked={enabled} onChange={e => change(e.target.checked)} />{label}
          </label>)}
        </div>
        <small>{t('调研循环超过 1 轮时，路线停滞或跑完后会自动带着经验重新调研，生成新提案。内网无法访问外网时可关闭外部文献调研。',
          'With multiple cycles, stalled or finished routes inform new proposals. Disable external search on offline networks.')}</small>
      </section>
      <label>{t('审批方式','Approval mode')}<select value={mode} onChange={e => setMode(e.target.value)}>
        <option value="key">{t('关键节点','Key decisions')}</option><option value="step">{t('逐步确认','Every step')}</option>
        <option value="ai">{t('自动执行','Automatic')}</option>
      </select></label>
      <button className="primary" disabled={!title.trim() || !objective.trim()}>{t('检查研究约定','Review contract')}</button>
    </>}
  </form>;
}

export function DeleteStudyButton({run, t, readOnly, onDelete}: Pick<ViewProps, 'run' | 't' | 'readOnly'> & {onDelete: () => void}) {
  if (!run || readOnly) return null;
  const running = isRunning(run);
  const label = t('删除当前研究', 'Delete study');
  const hint = running ? t('研究运行中，请先暂停再删除', 'Pause the running study before deleting it.') : label;
  return <span className="wb-trash" title={hint}>
    <button className="icon-btn rose" aria-label={label} title={hint} disabled={running} onClick={onDelete}><Icon name="trash" /></button>
  </span>;
}

function Controls({pid, rid, run, t, readOnly, refresh, setTool, navigate, onDeleted, initialAction}: Props) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const running = !!run && isRunning(run);
  const [confirm, setConfirm] = useState<'control' | 'delete' | undefined>(() => {
    if (readOnly || running) return;
    return initialAction === 'resume' ? 'control' : initialAction;
  });
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  if (!run) return null;
  const [label, tone] = stateLabel(run.state, t);
  const interrupt = isRunning({state: run.state});
  const allow = interrupt || (!running && ['interrupted','stopped','paused','failed'].includes(run.state));
  const actionLabel = interrupt ? t('暂停并中断执行','Pause and interrupt') : t('恢复研究','Resume study');
  const confirmLabel = interrupt ? t('确认操作','Confirm') : t('确认继续研究', 'Confirm resume');
  async function act(action: 'control' | 'delete') {
    if (busy || readOnly || (action === 'delete' ? running : !allow)) return;
    setError('');
    if (confirm !== action) { setConfirm(action); return; }
    setBusy(true);
    try {
      if (action === 'delete') {
        await remove(runPath(pid, rid));
        if (mounted.current) navigate('system');
        onDeleted();
      } else {
        await request(runPath(pid, rid) + (interrupt ? '/interrupt' : '/resume'), {});
        if (mounted.current) setTool();
        refresh();
      }
    } catch (reason) {
      setError((reason as Error).message);
      setBusy(false);
      setConfirm(undefined);
      refresh();
    }
  }
  return <div className="wb-stack">
    <h3>{run.title}</h3><p><span className={'badge ' + tone}>{label}</span></p>
    {!run.approval && tone === 'amber' && !allow && <p>{t('待确认节点尚未同步，请刷新状态。','Refresh to load the pending decision.')}</p>}
    {run.approval ? <button className="primary" disabled={busy} onClick={() => navigate('proposals')}>{t('前往确认', 'Review')}</button>
      : allow && !readOnly && <>
        <p>{interrupt ? t('中断当前执行并保留进度，之后可以恢复。','Interrupt execution now and resume from the checkpoint later.') :
          t('恢复将继续消耗算力。','Resuming this study uses compute.')}</p>
        <button className="primary" disabled={busy || confirm === 'delete'} onClick={() => act('control')}>
          {confirm === 'control' ? confirmLabel : actionLabel}
        </button>
      </>}
    {error && <p role="alert" className="rose">{error}</p>}
    <button className="btn" disabled={busy} onClick={refresh}>{t('刷新状态','Refresh status')}</button>
    {!readOnly && <section className="wb-delete">
      {running && <p>{t('请先暂停并中断运行后再删除', 'Pause and interrupt the study before deleting it.')}</p>}
      {confirm === 'delete' ? <>
        <p className="rose" role="alert">{t('将永久删除本次研究记录与中间产物，不会影响项目源码与数据集，删除后不可恢复',
          'This permanently deletes the study record and intermediate files. Project source code and datasets will be kept. This cannot be undone.')}</p>
        <div className="wb-row">
          <button className="btn" disabled={busy} onClick={() => setConfirm(undefined)}>{t('取消', 'Cancel')}</button>
          <button className="btn rose" disabled={busy} onClick={() => act('delete')}>{t('确认删除研究', 'Confirm deletion')}</button>
        </div>
      </> : <button className="btn rose" disabled={busy || running} onClick={() => act('delete')}>{t('删除研究', 'Delete study')}</button>}
    </section>}
  </div>;
}

export function ToolPanel(props: Props) {
  const {tool, setTool, project, t, pid, readOnly} = props;
  const option = (key: Tool, icon: IconName) => <button className="wb-option" onClick={() => setTool(key)}>
    <Icon name={icon}/>{t(toolTitles[key][0], toolTitles[key][1])}<Icon name="next" size={15} /></button>;
  if (tool === 'control') return <Controls key={JSON.stringify([pid,props.rid,props.run?.state,props.run?.running,readOnly])} {...props} />;
  if (tool === 'start' || tool === 'settings' || (!pid && tool === 'command')) return <div className="wb-stack">
    {project && <h3>{project.name} {readOnly && <span className="badge">{t('只读', 'Read-only')}</span>}</h3>}
    {tool === 'start' && pid && !readOnly && <NewStudy {...props} />}
    <section>
      {option('projects', 'folder')}{option('new', 'plus')}
      {tool === 'settings' && <>{pid && !readOnly && option('configure', 'settings')}{option('models','system')}{pid && option('reports','download')}</>}
    </section>
  </div>;
  return <AppTool {...props} />;
}
