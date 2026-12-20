import { useState } from 'react';
import { formatNumber } from '../format';
import { useT } from '../prefs';
import { useDatasetName } from '../useDatasetName';
import { stageLabel } from '../vocabulary';
import { ErrorNote } from './ui';
import './TraceabilityPanel.css';

interface Citation { id: string; kind: 'paper' | 'local' | 'unresolved'; source: string; use: string }
interface Proposal {
  round: number; id: string; selected: boolean; reviewed: boolean;
  original_title: string; original_summary: string; original_changes: string[]; original_spec: string; draft_citations: Citation[];
  title: string; summary: string; changes: string[]; spec: string; citations: Citation[];
}
type SpecChange = 'same' | 'changed' | 'unknown';
interface Attempt {
  candidate: string; commit: string; check: string; spec_change: SpecChange;
  mismatches: { name: string; declared: number; measured: number[] }[];
}
interface Candidate {
  id: string; family: string; iteration: number; summary: string; commit: string;
  origin?: { round: number; id: string } | null; spec_change: SpecChange;
  repairs: number; attempts: Attempt[]; reused: boolean; identity_conflict?: boolean;
}
type Metrics = Record<string, number>;
interface Pair { baseline: Metrics; candidate: Metrics; delta: Metrics }
interface Score {
  candidate: string; stage: string; dataset: string; steps: number | null; pairing?: 'matched' | 'unknown' | 'conflict';
  pairs?: (Pair & { seed: number })[]; medians?: Pair;
}
export interface Traceability {
  run_id: string; proposals: Proposal[]; candidates: Candidate[]; scores: Score[]; warnings: string[];
  papers: { id: string; round: number; title: string; url: string }[];
  materials: { id: string; round: number; title: string; file: string }[];
}

function Evidence({ data, round, citation }: { data: Traceability; round: number; citation: Citation }) {
  const t = useT();
  const matches = (ref: { round: number; id: string }) => ref.round === round && ref.id === citation.source;
  const paper = citation.kind === 'paper' && data.papers.find(matches);
  const material = citation.kind === 'local' && data.materials.find(matches);
  const title = (paper && (paper.title || paper.id)) || (material && (material.title || material.file || material.id));
  return <div className="trace-evidence small">
    <code>{citation.id}</code>{' · '}
    {paper && /^https?:\/\//i.test(paper.url) ? <a href={paper.url} target="_blank" rel="noreferrer">{title}</a>
      : title || t({ zh: '来源未核实', en: 'Unverified source' })}
    {citation.use && <div className="muted">{citation.use}</div>}
  </div>;
}

function Version({ data, plan, draft }: { data: Traceability; plan: Proposal; draft: boolean }) {
  const t = useT();
  const title = draft ? plan.original_title : plan.title;
  const summary = draft ? plan.original_summary : plan.summary;
  const spec = draft ? plan.original_spec : plan.spec;
  const changes = draft ? plan.original_changes : plan.changes;
  const citations = draft ? plan.draft_citations : plan.citations;
  return <div>
    <div className="muted small">{draft ? t({ zh: '提案原稿', en: 'Original draft' })
      : plan.selected ? t({ zh: '交接稿', en: 'Handoff' }) : t({ zh: '评审稿', en: 'Reviewed draft' })}</div>
    {title && <strong>{title}</strong>}
    {summary && <div>{summary}</div>}
    {!!changes.length && <ul>{changes.map((value, index) => <li key={index}>{value}</li>)}</ul>}
    {spec && <details><summary>{t({ zh: '实施说明', en: 'Implementation spec' })}</summary>{spec}</details>}
    {citations.map(c => <Evidence key={c.id} data={data} round={plan.round} citation={c} />)}
    {!title && !summary && !spec && !changes.length && !citations.length && <span className="muted">—</span>}
  </div>;
}

function Versions({ data, plan }: { data: Traceability; plan: Proposal }) {
  const t = useT();
  return <section>
    <div className="actions"><h4>{t({ zh: '提案版本', en: 'Proposal versions' })}</h4>
      <span className="small muted">{t('调研 · 第 {n} 轮', { n: plan.round + 1 })} · <code>{plan.id}</code></span>
    </div>
    <div className="trace-versions">
      <Version data={data} plan={plan} draft />
      {(plan.reviewed || plan.selected) && <Version data={data} plan={plan} draft={false} />}
    </div>
  </section>;
}

function Implementation({ candidate }: { candidate: Candidate }) {
  const t = useT();
  const changed = (state: SpecChange) => state === 'changed' &&
    <span className="tag">{t({ zh: '实施说明已改动', en: 'Implementation spec changed' })}</span>;
  return <section>
    <h4>{t({ zh: '实际实现与修复提交', en: 'Implementation and repair commits' })}</h4>
    {candidate.attempts.map(a => <div key={a.candidate} className="trace-attempt">
      <div className="actions">
        <strong>{t({ zh: '预检退回', en: 'Precheck failed' })}</strong>
        {a.check === 'consistency' ? t({ zh: '一致性检查', en: 'Consistency' })
          : a.check === 'initialization' ? t({ zh: '初始化检查', en: 'Initialization' }) : a.check}
        <code>{a.candidate}</code><code title={a.commit}>{a.commit.slice(0, 12) || '—'}</code>{changed(a.spec_change)}
      </div>
      {a.mismatches.map((m, i) => <div className="small" key={i}>
        <code>{m.name}</code> · {t({ zh: '声明值', en: 'Declared' })} {m.declared}
        {' · '}{t({ zh: '实测值', en: 'Measured' })} {m.measured.join(', ')}
      </div>)}
    </div>)}
    {candidate.repairs > 0 && !candidate.attempts.length && <div className="small muted">
      {t({ zh: '修复 {n} 次，退回记录未核实', en: '{n} repairs, unverified attempt history' }, { n: candidate.repairs })}
    </div>}
    <div className="actions">
      <strong>{candidate.repairs > 0 ? t({ zh: '修复后提交', en: 'Repaired commit' }) : t({ zh: '实现提交', en: 'Implementation commit' })}</strong>
      <code>{candidate.id}</code><code title={candidate.commit}>{candidate.commit.slice(0, 12) || '—'}</code>
      {changed(candidate.spec_change)}
      {candidate.reused && <span className="tag">{t({ zh: '复用', en: 'Reused' })}</span>}
    </div>
    {candidate.summary && <div className="muted">{candidate.summary}</div>}
  </section>;
}

function Comparison({ score }: { score: Score }) {
  const t = useT(), datasetName = useDatasetName();
  const { pairs, medians } = score;
  const label = `${datasetName(score.dataset)} · ${t(stageLabel(score.stage))}`;
  const cell = (value: number, signed = false) =>
    <td title={String(value)}>{signed && value > 0 ? '+' : ''}{formatNumber(value, 6)}</td>;
  return <div className="trace-score">
    <div className="actions">
      <strong>{label}</strong>
      {score.steps != null && <span className="small muted">{score.steps === 0 ? t('完整预算') : t('{n} 步', { n: formatNumber(score.steps) })}</span>}
    </div>
    {score.pairing === 'matched' && pairs?.length && medians ? <div className="table-wrap">
      <table aria-label={label}>
        <thead><tr>
          <th scope="col">{t('指标')}</th><th scope="col">{t('种子')}</th>
          <th scope="col">{t('基线')}</th><th scope="col">{t('候选')}</th>
          <th scope="col">{t('候选')} − {t('基线')}</th>
        </tr></thead>
        {Object.keys(medians.delta).map(metric => <tbody key={metric}>
          {pairs.map((pair, index) => <tr key={pair.seed}>
            {!index && <th scope="rowgroup" rowSpan={pairs.length + 1}>{metric}</th>}
            <th scope="row">{pair.seed}</th>
            {cell(pair.baseline[metric])}{cell(pair.candidate[metric])}{cell(pair.delta[metric], true)}
          </tr>)}
          <tr className="trace-median">
            <th scope="row">{t('中位数')}</th>
            {cell(medians.baseline[metric])}{cell(medians.candidate[metric])}{cell(medians.delta[metric], true)}
          </tr>
        </tbody>)}
      </table>
    </div> : <div className="muted">{score.pairing === 'conflict'
      ? t({ zh: '评测条件或记录不一致，未配对', en: 'Evaluation conditions or records disagree. No match.' })
      : t({ zh: '配对实测记录不足', en: 'Insufficient paired measurements' })}</div>}
  </div>;
}

function CandidateTrace({ data, candidate }: { data: Traceability; candidate: Candidate }) {
  const t = useT();
  const { origin } = candidate;
  const plans = origin ? data.proposals.filter(p => p.round === origin.round && p.id === origin.id) : [];
  const scores = data.scores.filter(s => s.candidate === candidate.id);
  return <>
    {plans.length === 1 ? <Versions data={data} plan={plans[0]} />
      : <section className="muted">{t({ zh: '提案归属未核实', en: 'Proposal origin unverified' })}</section>}
    <Implementation candidate={candidate} />
    <section>
      <h4>{t({ zh: '逐种子配对实测', en: 'Paired measurements by seed' })}</h4>
      {scores.length ? scores.map(s => <Comparison key={`${s.stage}/${s.dataset}`} score={s} />)
        : <div className="muted">{t({ zh: '暂无评测记录', en: 'No evaluation records yet' })}</div>}
    </section>
  </>;
}

interface Props {
  data: Traceability | null; error: string;
  focus: { route: string; iteration: number } | null;
  research: { round: string; focus: string | null } | null;
}

export function TraceabilityPanel({ data, error, focus, research }: Props) {
  const t = useT();
  const [selection, setSelection] = useState('');
  const title = t({ zh: '研究溯源', en: 'Research traceability' });
  if (error) return <section className="card"><h3>{title}</h3><ErrorNote error={error} /></section>;
  if (!data) return <p className="muted" role="status">{title} · {t('正在读取…')}</p>;

  // A proposal ID is only unique inside its research round. Never infer an origin from the route name.
  const candidates = data.candidates.filter(c => !c.identity_conflict &&
    (!focus || (c.family === focus.route && c.iteration === focus.iteration)));
  const round = research ? Number(research.round.replace(/^r/, '')) : null;
  const plans = round == null ? data.proposals : data.proposals.filter(p => p.round === round);
  const showPlans = !!research || (!focus && !candidates.length);
  const options = showPlans ? plans : candidates;
  const selectable = !focus || !!research;
  const keyOf = (row: Candidate | Proposal) => 'round' in row ? `r${row.round} · ${row.id}` : row.id;
  const requested = selection || (research?.focus ? `r${round} · ${research.focus}` : '');
  const current = selectable && requested ? options.find(row => keyOf(row) === requested) : options[0];
  return <section className="card trace-panel" aria-label={title}>
    <header className="actions">
      <h3>{title}</h3>
      {focus && !research && <span className="muted small">{focus.route} · {t('第 {k} 轮', { k: focus.iteration })}</span>}
      {selectable && options.length > (current ? 1 : 0) && <select aria-label={showPlans ? t('提案') : t('候选')}
        value={current ? keyOf(current) : ''} onChange={e => setSelection(e.target.value)}>
        {!current && <option disabled value="">—</option>}
        {options.map(item => <option key={keyOf(item)}>{keyOf(item)}</option>)}
      </select>}
    </header>
    {current && (selectable || options.length === 1) ? <div className="trace-path">
      {'round' in current ? <Versions data={data} plan={current} /> : <CandidateTrace data={data} candidate={current} />}
    </div> : <div className="muted">{t({ zh: '本轮暂无可核实的溯源记录', en: 'No verified trace for this round' })}</div>}
    {!!data.warnings.length && <details className="small muted">
      <summary>{t({ zh: '运行记录提示', en: 'Run warnings' })} · {data.warnings.length}</summary>
      {data.warnings.map(warning => <div key={warning}>{t(warning)}</div>)}
    </details>}
  </section>;
}
