import { useState } from 'react';
import { projectPath, useQuery } from '../../api';
import { Drawer, Raw } from '../../ui';
import {
  download, entryLabel, entryTitle, stageLabel, stages, validBudget,
  type Entry, type Memory, type Quotas, type Stage, type Translate,
} from './model';

interface Props {
  pid: string;
  t: Translate;
  version: number;
  quotas: Quotas;
  applyQuotas: (next: Quotas) => void;
}

function QuotaForm({ t, quotas, applyQuotas }: Pick<Props, 't' | 'quotas' | 'applyQuotas'>) {
  const [values, setValues] = useState<Quotas>(quotas);
  const [saved, setSaved] = useState<boolean>();
  const valid = Object.values(values).every(validBudget);
  function save() {
    try {
      applyQuotas(values);
      setSaved(true);
    } catch { setSaved(false); }
  }
  return <details className="panel mem-quota">
    <summary>{t('阶段配额', 'Stage quotas')}</summary>
    <div className="mem-pad">
      <p className="muted">{t('仅用于本机当前项目的筛查预览。每阶段可用 0 至 100000 字。', 'Local screening defaults for this project, from 0 to 100,000 characters per stage.')}</p>
      <div className="mem-quota-fields">
        {(Object.keys(stages) as Stage[]).map(stage => <label key={stage}>{stageLabel(stage, t)}
          <input type="number" min={0} max={100000} step={1} value={Number.isNaN(values[stage]) ? '' : values[stage] ?? 800}
            onChange={e => { setValues({ ...values, [stage]: e.target.valueAsNumber }); setSaved(undefined); }} />
        </label>)}
      </div>
      <div className="mem-actions">
        <button className="btn primary" disabled={!valid} onClick={save}>{t('保存本机配额', 'Save locally')}</button>
        <button className="btn" disabled={!valid} onClick={() => download('memory-quotas.json',
          JSON.stringify({ memory: { quotas: values } }, null, 2))}>{t('导出调整', 'Export changes')}</button>
        {saved !== undefined && <span role="status">{saved ? t('已保存', 'Saved') : t('本机存储不可用', 'Storage unavailable')}</span>}
      </div>
    </div>
  </details>;
}

function Revision({ entry, pid, t }: Pick<Props, 'pid' | 't'> & { entry: Entry }) {
  const key = 'mars:memory:draft:' + JSON.stringify([pid, entry.id, entry.revision]);
  const [draft, setDraft] = useState(() => {
    try { return localStorage.getItem(key) ?? entry.body ?? ''; }
    catch { return entry.body ?? ''; }
  });
  const [saved, setSaved] = useState<boolean>();
  const changed = draft !== (entry.body ?? '');
  function save() {
    try {
      if (changed) localStorage.setItem(key, draft);
      else localStorage.removeItem(key);
      setSaved(true);
    } catch { setSaved(false); }
  }
  return <div className="mem-revision">
    <label>{t('修订草稿', 'Revision draft')}
      <textarea rows={4} value={draft} onChange={e => { setDraft(e.target.value); setSaved(undefined); }} />
    </label>
    <p className="muted">{t('仅保存在本机，不改动项目记录和筛查结果。', 'Saved on this device only. Project records and screening stay unchanged.')}</p>
    <div className="mem-actions">
      <button className="btn primary" disabled={!draft.trim()} onClick={save}>{t('保存草稿', 'Save draft')}</button>
      <button className="btn" disabled={!draft.trim()} onClick={() => download('memory-revision.json',
        JSON.stringify({ project_id: pid, id: entry.id, revision: entry.revision, body: draft }, null, 2))}>
        {t('导出修订', 'Export revision')}
      </button>
      <button className="btn" disabled={!changed} onClick={() => { setDraft(entry.body ?? ''); setSaved(undefined); }}>
        {t('还原原文', 'Reset')}
      </button>
      {saved !== undefined && <span role="status">{saved ? t('已保存', 'Saved') : t('本机存储不可用', 'Storage unavailable')}</span>}
    </div>
    <Raw value={entry} t={t} />
  </div>;
}

export function Library({ t, pid, version, quotas, applyQuotas }: Props) {
  const { data, loading, error, warnings, refresh } = useQuery<Memory>(projectPath(pid) + '/memory', version);
  const [filter, setFilter] = useState('');
  const [expanded, setExpanded] = useState<string>();
  const unavailable = warnings.some(w => w.startsWith('memory_projection_'));
  const entries = (data?.entries ?? []).filter(row =>
    [row.title, row.body, row.tags].join(' ').toLowerCase().includes(filter.trim().toLowerCase()));
  const selected = entries.find(entry => entry.id === expanded);
  return <>
    <QuotaForm {...{ t, quotas, applyQuotas }} />
    <section className="panel">
      <div className="mem-heading">
        <h2>{t('项目记录', 'Project records')} <span>{entries.length}</span></h2>
        <input type="search" value={filter} onChange={e => setFilter(e.target.value)}
          placeholder={t('搜索记录或标签', 'Search records and tags')} aria-label={t('搜索记录', 'Search records')} />
      </div>
      {error || unavailable ? <div className="empty">{t('暂时无法读取项目经验', 'Project memory is unavailable')}
        <button className="btn" onClick={refresh}>{t('重试', 'Retry')}</button>
      </div> : !entries.length && <div className="empty">{loading ? t('读取中…', 'Loading…') : t('暂无记录', 'No records')}</div>}
      {entries.map(entry => <article className="mem-record mem-pad" key={entry.id}>
        <div className="mem-title">
          <strong>{entryTitle(entry, t)}</strong>
          <small>{entryLabel(entry, t)}</small>
          <button className="mem-link" aria-haspopup="dialog" onClick={() => setExpanded(entry.id)}>
            {t('修订', 'Edit draft')}
          </button>
        </div>
        <p>{entry.body}</p>
      </article>)}
    </section>
    {selected && <Drawer t={t} title={entryTitle(selected, t)} close={() => setExpanded(undefined)}>
      <h3>{t('项目原文', 'Original record')}</h3>
      <p>{selected.body}</p>
      <Revision key={selected.revision} entry={selected} pid={pid} t={t} />
    </Drawer>}
  </>;
}
