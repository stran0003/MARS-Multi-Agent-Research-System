import { lazy, Suspense, useEffect, useState } from 'react';
import { runPath, useQuery } from '../api';
import { compare, numberLabel, verdict, type Graph } from './evolution/model';
import { navigation, type Proposal, type Source, type ViewProps } from '../types';
import { Drawer, Icon, Notice, Raw } from '../ui';
import { buildStages, type Observation } from './stages';
import './system.css';

const Panorama = lazy(() => import('./Panorama'));

export default function SystemView(props: ViewProps) {
  const {pid, rid, t, navigate, target} = props;
  const overview = target === 'panorama';
  return <>
    <div className="view-head">
      <h1>{t('系统视图','System')}</h1>
      <div className="segmented">
        <button className={overview ? '' : 'active'} onClick={() => navigate('system')}>{t('阶段流程图', 'Stage flow')}</button>
        <button className={overview ? 'active' : ''} onClick={() => navigate('system', 'panorama')}>{t('原版全景架构图', 'Original architecture')}</button>
      </div>
    </div>
    {overview ? <Suspense fallback={<Notice t={t} />}><Panorama pid={pid} rid={rid} t={t} /></Suspense>
      : <StageFlow {...props} />}
  </>;
}

function StageFlow(props: ViewProps) {
  const {pid, rid, version, t, navigate, run} = props;
  const path = runPath(pid, rid);
  const graph = useQuery<{nodes: Observation[]}>(path + '/system', version);
  const literature = useQuery<{sources: Source[]}>(path + '/literature', version);
  const plans = useQuery<{proposals: Proposal[]}>(path + '/proposals', version);
  const lineage = useQuery<Graph>(path + '/evolution', version);
  const [selected, select] = useState<number>();
  const [position, seek] = useState<number>();
  const [playing, play] = useState(false);
  const [speed, setSpeed] = useState(1);
  const stages = buildStages(props, graph.data?.nodes ?? [], literature.data?.sources, plans.data?.proposals, lineage.data?.nodes);
  const recorded = stages.filter(stage => stage.tone !== 'muted');
  const end = Math.max(0, recorded.length - 1);
  const current = Math.min(position ?? end, end);
  const active = recorded[current];
  const focused = selected !== undefined ? stages[selected] : null;
  const move = (index: number) => { play(false); seek(Math.min(end, Math.max(index, 0))); };
  useEffect(() => {
    if (!playing) return;
    if (current >= end) { play(false); return; }
    const timer = window.setTimeout(() => seek(current + 1), 1250 / speed);
    return () => clearTimeout(timer);
  }, [playing, current, end, speed]);
  const measurements = lineage.data?.nodes.flatMap(n => (n.measurements ?? [])
    .filter(row => row.stage === 'confirm')
    .map(row => ({n,row,reading: compare(row,run?.metric ?? '')}))) ?? [];
  if (!graph.data) return <Notice {...graph} t={t} />;
  return <>
    <section className="panel stage-panel">
      <header><i className={'wb-dot ' + (active?.tone ?? 'muted')} />
        <strong className="wb-ellipsis">{active ? active.title + ' · ' + active.fact : run?.title}</strong>
        {run?.metric && <span className="muted">{run.metric} {['lower','min'].includes(run.direction) ? '↓' : ['higher','max'].includes(run.direction) ? '↑' : ''}</span>}
      </header>
      <div className="stage-grid">
        {stages.map((stage, i) => {
          const later = active && i > stages.indexOf(active);
          const tone = later ? 'muted' : stage.tone;
          return <button className={'stage-node' + (stage === active ? ' current' : '') + (later ? ' future' : '')} key={i}
            onClick={() => { play(false); select(i); }}>
            <span className={'stage-icon ' + (i < 6 ? 'blue' : i === 6 ? 'amber' : 'green')}><Icon name={stage.icon} size={20} /></span>
            <span><strong>{stage.title}</strong><small>{later && position !== undefined ? t('待回放','Upcoming') : stage.fact}</small></span>
            <span className={'stage-mark ' + tone}>{tone === 'muted' || tone === 'blue' ? <i className="wb-dot" /> :
              <Icon name={tone === 'green' ? 'check' : tone === 'amber' ? 'pause' : 'close'} size={15}/>}</span>
          </button>;
        })}
      </div>
      <footer>
        <button className="btn replay" disabled={!end} onClick={() => { if (current === end) seek(0); play(!playing); }}>
          <Icon name={playing ? 'pause' : 'play'} size={15}/>{playing ? t('暂停','Pause') : t('回放','Replay')}
        </button>
        <button className="icon-btn" aria-label={t('上一阶段','Previous stage')} disabled={!current} onClick={() => move(current-1)}><Icon name="prev" size={15}/></button>
        <button className="icon-btn" aria-label={t('下一阶段','Next stage')} disabled={current === end} onClick={() => move(current+1)}><Icon name="skip" size={15}/></button>
        <input type="range" min={0} max={end} value={current} aria-label={t('阶段进度','Stage progress')} disabled={!end} onChange={e => move(+e.target.value)} />
        <span>{recorded.length ? current+1 : 0} / {recorded.length}</span>
        <select aria-label={t('播放速度', 'Playback speed')} value={speed} onChange={e => setSpeed(+e.target.value)}>
          {[0.5,1,2,4].map(value => <option key={value} value={value}>{value}×</option>)}
        </select>
      </footer>
    </section>
    {focused && <Drawer t={t} title={focused.title} close={() => select(undefined)}>
      <div className="wb-stack">
        {focused.fact !== focused.output && <h3 className={focused.tone}>{focused.fact}</h3>}
        <section><strong>{t('输入','Input')}</strong><p>{focused.input}</p></section>
        <section><strong>{t('产出','Output')}</strong><p>{focused.output}</p></section>
        {(selected ?? 0) >= 7 && measurements.length > 0 && <section>
          <h3>{t('确认阶段中位数','Confirmation medians')} · {run?.metric}</h3>
          <table className="stage-results"><thead><tr>
            <th>{t('数据集','Dataset')}</th><th>{t('基线','Baseline')}</th>
            <th>{t('候选','Candidate')}</th><th>{t('变化','Change')}</th></tr></thead>
            <tbody>{measurements.map(({n,row,reading}) => {
              const tone = reading && verdict(reading.delta,run?.direction ?? '',t).tone;
              return <tr key={JSON.stringify([n.id,row.dataset])}>
                <td><button className="link" onClick={() => navigate('evolution',n.id)}>
                  {n.route_id} · {row.dataset}</button></td>
                {reading ? <><td>{numberLabel(reading.baseline)}</td><td>{numberLabel(reading.candidate)}</td>
                  <td className={tone === 'good' ? 'green' : tone === 'bad' ? 'rose' : ''}>{numberLabel(reading.delta,true)}</td></>
                  : <td colSpan={3}>{t('未配对','Unpaired')}</td>}
              </tr>;
            })}</tbody>
          </table>
        </section>}
        <section>{[focused.link, ...(['literature','proposals','evolution','trace'] as const).filter(id => id !== focused.link)].map(id => {
          const [,zh,en] = navigation.find(item => item[0] === id)!;
          return <button key={id} className="wb-option" onClick={() => navigate(id)}><Icon name={id} />{t(zh,en)}<Icon name="arrow" /></button>;
        })}</section>
        <Raw t={t} value={focused.rows} />
      </div>
    </Drawer>}
  </>;
}
