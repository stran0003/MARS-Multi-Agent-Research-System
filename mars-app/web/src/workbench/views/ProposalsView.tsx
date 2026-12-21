import { useState } from 'react';
import { ApiError, request, runPath, useQuery } from '../api';
import type { Graph } from './evolution/model';
import type { Proposal, ViewProps } from '../types';
import { Drawer, Icon, Notice, Raw, roundLabel, roundsOf } from '../ui';
import { pendingChoices, proposalKey, sourceKey } from './evidence';
import './evidence.css';

function ProposalDetail({item: plan, selected, close, pid, rid, version, navigate, t}: ViewProps & {
  item?: Proposal; selected: string; close: () => void;
}) {
  const lineage = useQuery<Graph>(runPath(pid,rid) + '/evolution',version);
  const origin = lineage.data?.nodes.find(n => n.origin && proposalKey(n.origin) === selected)?.origin;
  const item: Proposal | null | undefined = plan ?? (origin && {...origin, citations: []});
  if (!item) return null;
  const commits = lineage.data?.nodes.filter(n => n.origin?.proposal_id === item.proposal_id && n.origin.round_id === item.round_id);
  const revised = item.handoff || item.revised;
  const links = item.citations?.filter(entry => entry.source);
  return <Drawer title={t('提案对照','Proposal history') + ' · ' + item.proposal_id} close={close} t={t}>
    <div className="wb-stack proposal-detail">
      <h2>{item.title}</h2>
      <section><h3>{t('提案原稿','Original draft')}</h3>
        <p>{item.original?.one_sentence || '—'}</p>
        <p className="muted">{item.original?.mechanism_hypothesis}</p>
        {item.original && <Raw t={t} value={item.original} />}</section>
      <section><h3>{t('质询与回应','Critique and response')}</h3>
        {item.review?.rebuttals?.length ? item.review.rebuttals.map((row,i) => <details key={i} open={i === 0}>
          <summary>{row.issue}</summary><p className="muted">{row.response}</p>
        </details>) : <p>{item.review?.revision_reason || item.review?.critiques?.[0]?.strengths?.[0] || '—'}</p>}
        {item.review && <Raw t={t} value={item.review} />}
      </section>
      <section><h3>{item.handoff ? t('交接稿','Handoff') : t('修订稿','Revision')}</h3>
        <p>{revised?.one_sentence || '—'}</p><p className="muted">{revised?.mechanism_hypothesis}</p>
        {revised && <Raw t={t} value={revised} />}
      </section>
      <section><h3>{t('实际代码修复提交','Implementation and fixes')}</h3>
        {!lineage.data ? <Notice t={t} {...lineage} /> : !commits?.length ? <p className="muted">{t('尚无对应提交','No linked commits')}</p> :
          commits.map(n => <div key={n.id}>
            <p>{n.task}</p>
            <button className="link" onClick={() => navigate('evolution',n.id)}>{n.commit?.slice(0,8)} · {n.repairs ?? 0} {t('次修复','repairs')} <Icon name="arrow" size={14} /></button>
            {n.diff?.map(d => <pre key={d.path} className="wb-code">{d.path + '\n' + d.patch}</pre>)}
          </div>)}
      </section>
      {!!links?.length && <section><h3>{t('关联文献','Linked evidence')}</h3>{links.map((entry,i) =>
        <button key={i} className="wb-option" onClick={() => navigate('literature',sourceKey(entry.source!))}>
          {entry.how_used || t('查看证据','View evidence')}<Icon name="next" /></button>)}</section>}
      <button className="btn" onClick={() => navigate('trace',item.proposal_id)}>{t('查看调用轨迹','View call trace')} <Icon name="arrow" /></button>
      <Raw t={t} value={item} />
    </div>
  </Drawer>;
}

export default function ProposalsView(props: ViewProps) {
  const {pid,rid,run,readOnly,t,version,revision,refresh,target} = props;
  const path = runPath(pid,rid);
  const plans = useQuery<{proposals: Proposal[]}>(path + '/proposals',version);
  const [selected,select] = useState(target);
  const [choice,setChoice] = useState({revision: '', ids: [] as string[]});
  const [busy,setBusy] = useState(false);
  const [message,notify] = useState('');
  const [submitted,setSubmitted] = useState('');
  const pending = run?.approval;
  const choices = pendingChoices(run);
  const eligible = new Set(choices.map(proposalKey));
  const checked = choice.revision === revision ? choice.ids : [];
  const blocked = pending?.kind === 'proposals' && (!choices.length || pending.payload?.limit_reached ||
    (pending.payload?.allowed_decisions && !pending.payload.allowed_decisions.includes('select')));
  const canSubmit = !blocked && !!pending?.id && !!revision && revision !== submitted && !busy && !readOnly;
  const isSelection = pending?.kind === 'proposals';
  const rows = [...(plans.data?.proposals ?? [])];
  for (const option of choices) if (!rows.some(row => proposalKey(row) === proposalKey(option))) rows.push(option);
  const detail = rows.find(p => proposalKey(p) === selected);
  const currentRound = choices[0]?.round_id;
  const groups = roundsOf(rows).sort((a,b) => Number(b === currentRound) - Number(a === currentRound));
  const payload = pending?.payload;
  async function approve(answer: boolean | string[]) {
    if (!pending || !canSubmit) return;
    setBusy(true);
    notify('');
    try {
      await request(path + '/approvals', {approval_id: pending.id, revision, approve: answer});
      setSubmitted(revision);
      notify(t('确认已提交。','Decision submitted.'));
      refresh();
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setChoice({revision: '',ids: []});
        setSubmitted(revision);
        notify(t('审批内容已更新，已重新读取，请核对后再提交。','The decision changed. Review the refreshed choices before submitting.'));
        refresh();
      } else notify((error as Error).message);
    } finally { setBusy(false); }
  }
  if (!plans.data && !pending) return <Notice t={t} {...plans} />;
  return <>
    <div className="view-head"><h1>{t('提案','Proposals')}</h1></div>
    {message && <p role="status" className="decision-note">{message}</p>}
    {pending && <div className="panel approval-bar">
      {blocked ? <p>{t('此节点不支持选择提案，请在研究内核中确认。', 'This decision requires review in the research kernel.')}</p> : isSelection ? <>
        <strong>{t('待确认','Pending review')} · {checked.length} / {choices.length}</strong>
        <button className="primary" disabled={!canSubmit || !checked.length} onClick={() => approve(checked)}>{t('确认所选提案','Approve selection')}</button>
      </> : <>
        <div>
          <h3>{pending.kind === 'training_target' ? t('训练已达标','Training target reached') :
            pending.kind === 'contract' ? t('确认研究约定','Confirm research contract') : t('确认下一阶段','Confirm the next stage')}</h3>
          <p>{payload?.contract?.title || payload?.candidate || (payload?.steps != null ? payload.steps + ' / ' + payload.limit : '')}</p>
          <p>{payload?.contract?.objective}</p>
          <Raw t={t} value={payload} title={t('核对详情','Review details')} />
        </div>
        <div className="wb-row">
          {pending.kind === 'training_target' && <button className="btn" disabled={!canSubmit} onClick={() => approve(false)}>{t('采用当前结果','Use current result')}</button>}
          <button className="primary" disabled={!canSubmit} onClick={() => approve(true)}>{pending.kind === 'training_target' ? t('继续训练','Continue training') : t('确认','Approve')}</button>
        </div>
      </>}
    </div>}
    {!rows.length && !pending && <div className="panel empty">{t('暂未生成提案','No proposals yet')}</div>}
    {groups.map(group => {
      const plans = rows.filter(p => p.round_id === group);
      const resolved = plans.some(p => p.handoff);
      return <section className="proposal-round" key={group}>
        <div className="wb-row"><h3>{roundLabel(group,t)}</h3><span className="badge">{plans.length}</span></div>
        <div className="proposal-grid">
          {plans.map(item => {
            const key = proposalKey(item);
            const waiting = eligible.has(key);
            const chosen = checked.includes(item.proposal_id);
            const review = item.review?.critiques?.[0];
            const issue = item.review?.rebuttals?.[0]?.issue;
            const summary = item.handoff || item.revised || item.original;
            const score = item.ranking?.score;
            return <article key={key} className={'panel plan-card' + (waiting && chosen ? ' chosen' : '')}>
              <div className="wb-row">
                {waiting && <input type="checkbox" aria-label={item.title} checked={chosen} disabled={!canSubmit}
                  onChange={e => setChoice({revision, ids: e.target.checked ? [...checked,item.proposal_id] : checked.filter(x => x !== item.proposal_id)})} />}
                <b className="blue">{item.proposal_id}</b>
                <span className={'badge ' + (waiting ? 'amber' : item.handoff ? 'green' : '')}>
                  {waiting ? t('待确认','Pending') : item.handoff ? t('已入选','Selected') : resolved ? t('未入选','Not selected') :
                    item.ranking ? t('已评审','Reviewed') : t('草案','Draft')}
                </span>
              </div>
              <button className="plan-body" onClick={() => select(key)}>
                <h2>{item.title || item.proposal_id}</h2>
                <p>{summary?.one_sentence || item.ranking?.one_sentence || summary?.mechanism_hypothesis || '—'}</p>
                <div className="plan-review">
                  <div className="wb-row"><strong>{t('评审结论','Review')}</strong>
                    {Number.isFinite(score) && <b>{Number(score!.toFixed(2))}</b>}</div>
                  <p>{item.review?.revision_reason || issue || review?.strengths?.[0] || t('暂无评审意见','No feedback recorded')}</p>
                </div>
                <footer><span>{item.citations?.length ?? 0} {t('条引用','citations')}</span><span className="link">{t('对照修订','Compare revisions')}<Icon name="arrow" size={15}/></span></footer>
              </button>
            </article>;
          })}
        </div>
      </section>;
    })}
    {selected && <ProposalDetail {...props} selected={selected} item={detail} close={() => select(undefined)} />}
  </>;
}
