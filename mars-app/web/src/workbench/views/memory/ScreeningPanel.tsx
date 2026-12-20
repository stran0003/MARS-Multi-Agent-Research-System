import { useEffect, useState } from 'react';
import { projectPath, request } from '../../api';
import { Icon } from '../../ui';
import { useWarnings } from '../../Warnings';
import {
  stageLabel, stages, validBudget, type Criteria, type Memory, type Quotas, type Stage, type Translate,
} from './model';
import { Results } from './Results';

interface Props {
  t: Translate;
  pid: string;
  version: number;
  quotas: Quotas;
  criteria: Criteria;
  setCriteria: (next: Criteria) => void;
}

interface Response {
  criteria: Criteria;
  memory?: Memory;
  warnings?: string[];
  error?: string;
}

export function ScreeningPanel({ t, pid, version, quotas, criteria, setCriteria }: Props) {
  const [response, setResponse] = useState<Response>();
  const { query, stage, budget } = criteria;
  const [debounce, setDebounce] = useState(false);
  const isValid = validBudget(budget);
  function change(next: Criteria, wait = false) {
    setDebounce(wait);
    setCriteria(next);
  }
  function search(value: string, phase: Stage) {
    change({
      query: value, stage: phase, budget: phase === stage ? budget : quotas[phase] ?? 800,
      include_ids: [], exclude_ids: [],
    }, phase === stage);
  }

  useEffect(() => {
    if (!isValid) return;
    const controller = new AbortController();
    async function screen() {
      try {
        const result = await request<Memory>(projectPath(pid) + '/memory/screen', criteria, controller.signal);
        if (!controller.signal.aborted) setResponse({
          criteria, memory: result.data,
          warnings: result.warnings,
        });
      } catch (error) {
        if (!controller.signal.aborted) setResponse({ criteria, error: String(error) });
      }
    }
    const timer = debounce ? setTimeout(screen, 300) : undefined;
    if (!debounce) void screen();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [pid, criteria, isValid, debounce, version]);

  // Bind the rendered preview and both exports to the exact same request.
  const current = criteria === response?.criteria ? response : undefined;
  useWarnings(current?.warnings);
  const pending = isValid && !current;
  const result = current?.memory?.screening;
  const used = result?.used ?? 0;
  const percent = budget > 0 ? Math.round(used / budget * 100) : 0;
  const empty = !isValid ? t('预算应为 0 至 100000 的整数', 'Use a whole number from 0 to 100,000')
    : pending ? t('正在核对…', 'Checking…')
    : current?.error ? t('核对失败，请重试', 'Screening failed. Try again.')
    : current?.warnings?.some(w => w.startsWith('memory_projection_')) ? t('暂时无法读取项目经验', 'Project memory is unavailable')
    : !current?.memory?.entries.length ? t('项目还没有经验记录', 'No project memory yet')
    : result?.skipped.some(row => row.reason === 'over_budget')
      ? t('当前预算不足以容纳完整记录', 'Increase the budget to include a complete record')
      : t('没有符合当前条件的记录', 'No records match these conditions');

  return <>
    <form className="panel mem-filters" onSubmit={e => { e.preventDefault(); change({ ...criteria }); }}>
      <label className="mem-query">{t('检索条件', 'Search conditions')}
        <input type="search" placeholder={t('关键词、指标或条件，如 seed=1', 'Keywords, metrics or seed=1')}
          value={query} maxLength={4000} onChange={e => search(e.target.value, stage)} />
      </label>
      <label>{t('研究阶段', 'Stage')}
        <select value={stage} onChange={e => search(query, e.target.value as Stage)}>
          {(Object.keys(stages) as Stage[]).map(key => <option key={key} value={key}>{stageLabel(key, t)}</option>)}
        </select>
      </label>
      <label>{t('字符预算', 'Character limit')}
        <input type="number" min={0} max={100000} step={1} aria-invalid={!isValid}
          value={Number.isNaN(budget) ? '' : budget}
          onChange={e => change({ ...criteria, budget: e.target.valueAsNumber }, true)} />
      </label>
      <button className="btn primary" disabled={!isValid} type="submit">
        <Icon name="search" size={16} />{t('核对', 'Check')}
      </button>
      <div className="mem-meter" role="status">
        {isValid ? <>
          <span>{t('预算使用', 'Budget used')}</span>
          <progress aria-label={t('预算使用', 'Budget used')} value={used} max={budget || 1} />
          <span>{pending ? '—' : used} / {budget} {t('字', 'chars')}</span>
          <b>{pending ? '—' : percent + '%'}</b>
        </> : <span className="mem-error">{empty}</span>}
      </div>
    </form>
    {current?.error && <details className="mem-error">
      <summary>{empty}</summary>{current.error}
    </details>}
    <Results t={t} criteria={criteria} select={change} result={result}
      entries={current?.memory?.entries ?? []} empty={empty} pending={pending} />
  </>;
}
