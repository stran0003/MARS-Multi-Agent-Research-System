import { useState } from 'react';
import type { ViewProps } from '../types';
import { Library } from './memory/Library';
import { ScreeningPanel } from './memory/ScreeningPanel';
import { Snapshot } from './memory/Snapshot';
import { stages, validBudget, type Criteria, type Quotas, type Stage } from './memory/model';
import './memory.css';

function savedQuotas(key: string): Quotas {
  const quotas: Quotas = {};
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '{}');
    for (const stage of Object.keys(stages) as Stage[]) {
      if (validBudget(saved?.[stage])) quotas[stage] = saved[stage];
    }
  } catch {
    // Unavailable browser storage must not prevent read-only screening.
  }
  return quotas;
}

function MemoryWorkspace({ t, pid, rid, target, version }: ViewProps) {
  const [tab, setTab] = useState('screen');
  const quotaKey = 'mars:memory:quotas:' + pid;
  const [quotas, setQuotas] = useState(() => savedQuotas(quotaKey));
  const [criteria, setCriteria] = useState<Criteria>(() => ({
    stage: 'proposal', budget: quotas.proposal ?? 800, query: target ?? '', include_ids: [], exclude_ids: [],
  }));
  const tabs = [
    ['screen', t('条件核对与预览', 'Screen & preview')],
    ['library', t('项目经验总览', 'Project library')],
    ['snapshot', t('本轮冻结快照', 'Run snapshot')],
  ];
  function applyQuotas(next: Quotas) {
    localStorage.setItem(quotaKey, JSON.stringify(next));
    setQuotas(next);
    setCriteria(current => ({ ...current, budget: next[current.stage] ?? 800 }));
  }
  return <div className="memory-view">
    <header className="view-head">
      <h1>{t('经验库', 'Memory')}</h1>
      <div className="segmented">
        {tabs.map(([id, label]) => <button key={id} className={tab === id ? 'active' : ''}
          aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}
      </div>
    </header>
    {tab === 'screen' && <ScreeningPanel {...{ t, pid, version, quotas, criteria, setCriteria }} />}
    {tab === 'library' && <Library {...{ t, pid, version, quotas, applyQuotas }} />}
    {tab === 'snapshot' && <Snapshot {...{ pid, rid, version, t }} />}
  </div>;
}

export default function MemoryView(props: ViewProps) {
  return <MemoryWorkspace key={JSON.stringify([props.pid, props.rid, props.target])} {...props} />;
}
