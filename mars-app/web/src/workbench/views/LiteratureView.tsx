import { useState } from 'react';
import { runPath, useQuery } from '../api';
import type { Proposal, Source, ViewProps } from '../types';
import { Drawer, Icon, Notice, Raw, roundLabel, roundsOf } from '../ui';
import { citedBy, decision, excerpt, proposalKey, sourceKey, sourceStatus } from './evidence';
import './evidence.css';

export default function LiteratureView({pid,rid,t,target,navigate,version}: ViewProps) {
  const path = runPath(pid,rid);
  const query = useQuery<{sources: Source[]}>(path + '/literature', version);
  const plans = useQuery<{proposals: Proposal[]}>(path + '/proposals', version);
  const [round, setRound] = useState('');
  const [status, setStatus] = useState('');
  const [selected, select] = useState(target);
  if (!query.data) return <Notice t={t} {...query} />;
  const rows = query.data.sources;
  const rounds = roundsOf(rows);
  const roundSources = round ? rows.filter(row => row.round_id === round) : rows;
  const sources = roundSources.filter(row => !status || decision(row) === status)
    .sort((a,b) => rounds.indexOf(a.round_id) - rounds.indexOf(b.round_id));
  const localOnly = sources.length > 0 && roundSources.every(row => row.kind === 'local');
  const detail = rows.find(row => sourceKey(row) === selected);
  const sourceTitle = (row: Source) => {
    const title = row.title || t('未命名资料','Untitled source');
    if (row.kind !== 'local') return title;
    const label = title === 'module' ? t('模块说明','Module overview') : title;
    return row.source_name ? row.source_name + ' · ' + label : label;
  };
  const describe = (row: Source) => {
    if (row.kind === 'local') {
      const kind = row.material_kind === 'baseline_code' ? t('基线代码','Baseline code') : t('本地资料','Local source');
      return roundLabel(row.round_id,t) + ' · ' + kind;
    }
    const authors = Array.isArray(row.authors) ? row.authors.join(', ') : row.authors;
    return [roundLabel(row.round_id,t),authors || t('文献', 'Publication'),row.year].filter(Boolean).join(' · ');
  };
  const references = new Map(sources.map(row => [sourceKey(row), citedBy(row, plans.data?.proposals ?? [])]));
  function links(row: Source, detailed = false) {
    return (references.get(sourceKey(row)) ?? []).map(({plan,usage}) => <div key={proposalKey(plan)}>
      <button className="badge blue" onClick={() => navigate('proposals',proposalKey(plan))}>{plan.proposal_id}{detailed && ' · ' + plan.title}</button>
      {detailed && <p>{usage}</p>}
    </div>);
  }
  return <>
    <div className="view-head">
      <h1>{t('文献','Literature')}</h1>
      <div className="wb-row">
        <select value={round} aria-label={t('轮次','Round')} onChange={e => setRound(e.target.value)}>
          <option value="">{t('全部轮次','All rounds')}</option>
          {rounds.map(key => <option key={key} value={key}>{roundLabel(key,t)}</option>)}
        </select>
        <select value={status} aria-label={t('状态','Status')} onChange={e => setStatus(e.target.value)}>
          <option value="">{t('全部状态','All statuses')}</option>
          <option value="kept">{t('已采纳','Adopted')}</option><option value="excluded">{t('已排除','Excluded')}</option>
          <option value="unknown">{t('无筛选结论','Unclassified')}</option>
        </select>
      </div>
    </div>
    <section className="panel evidence-list">
      <header><h3>{t('研究证据','Research evidence')} <span className="badge">{sources.length}</span></h3><span>{t('引用提案','Cited by')}</span></header>
      {localOnly && <p className="local-source-note">{t('本次研究未开启外部文献检索，以下为提案引用的本地项目资料。',
        'External literature search was not enabled for this run; showing referenced local project materials.')}</p>}
      {plans.error && <p className="amber">{t('提案引用暂不可用','Citations unavailable')}</p>}
      {!sources.length && <p className="empty">{t('暂无符合条件的文献','No matching sources')}</p>}
      {sources.map(row => {
        const citations = links(row);
        const [label,tone] = sourceStatus(row, !!citations.length,t);
        const usage = references.get(sourceKey(row))?.[0]?.usage;
        const first = excerpt(row).replace(/^"""/,'').split(/"""|\n/)[0];
        const finding = (row.kind === 'local' && usage) || first || t('未记录摘录','No excerpt');
        return <article key={sourceKey(row)}>
          <button className="source-entry" onClick={() => select(sourceKey(row))}>
            <span className="source-symbol"><Icon name={row.kind === 'local' ? 'file' : 'literature'} size={19} /></span>
            <span className="source-copy">
              <span className="wb-row"><strong>{sourceTitle(row)}</strong><span className={'badge ' + tone}>{label}</span></span>
              <small>{describe(row)}</small>
              <span className="evidence-line">{finding}</span>
            </span>
          </button>
          <div className="wb-row">{citations.length ? citations : <span className="muted">—</span>}</div>
          <button className="icon-btn" aria-label={t('查看摘录', 'View excerpt')} onClick={() => select(sourceKey(row))}><Icon name="next" size={16} /></button>
        </article>;
      })}
    </section>
    {detail && <Drawer title={t('文献详情','Source details')} close={() => select(undefined)} t={t}>
      <div className="wb-stack">
        <section><h2>{sourceTitle(detail)}</h2><p className="muted">{describe(detail)}</p>
          {detail.kind === 'local' && detail.source_name && <p>{t('来源文件','Source file')} · <code>{detail.source_name}</code></p>}
          {detail.url && /^https?:\/\//i.test(detail.url) && <a target="_blank" rel="noreferrer" href={detail.url}>{t('打开来源','Open source')} ↗</a>}
        </section>
        <section><h3>{t('完整摘录','Full excerpt')}</h3>
          {detail.kind === 'local' ? <pre className="wb-code">{detail.text}</pre> : <p>{detail.abstract}</p>}
          {detail.cards?.map((card,i) => <section key={i}>
            <strong>{t('证据卡','Evidence card')} {i+1}</strong>
            {typeof card.mechanism === 'string' && <p>{card.mechanism}</p>}
            {typeof card.quote === 'string' && <blockquote>{card.quote}</blockquote>}
            {typeof card.limitations === 'string' && <p className="muted">{card.limitations}</p>}
            {typeof card.full_text === 'string' && <details><summary>{t('原文','Full text')}</summary><p>{card.full_text}</p></details>}
          </section>)}
        </section>
        <section><h3>{t('筛选理由','Screening rationale')}</h3>
          <p>{decision(detail) === 'unknown' ? t('没有记录最终筛选结论。','No final decision recorded.') :
            decision(detail) === 'kept' ? t('最终采纳','Retained in final screening') : t('最终排除','Excluded in final screening')}</p>
          {detail.decisions?.map((item,i) => item.reason && <p className="muted" key={i}>{t('初筛','Initial screening')} · {item.reason}</p>)}
        </section>
        {links(detail).length > 0 && <section><h3>{t('提案引用','Citations')}</h3>{links(detail,true)}</section>}
        <button className="btn" onClick={() => navigate('memory',detail.title)}><Icon name="memory" />{t('查找关联经验','Find related memories')}<Icon name="arrow" /></button>
        <Raw value={detail} t={t} />
      </div>
    </Drawer>}
  </>;
}
