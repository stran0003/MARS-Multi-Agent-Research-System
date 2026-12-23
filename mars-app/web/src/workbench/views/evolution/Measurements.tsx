import type { Translate } from '../../types'
import { compare, numberLabel, stageLabel, stages, verdict, type Scope, type scopeFor } from './model'

interface Props {
  metricLabels?: Record<string, string>
  selection: ReturnType<typeof scopeFor>
  onSelect: (scope: Scope) => void
  direction: string
  t: Translate
}

function changeLabel(baseline: number, delta: number) {
  const change = numberLabel(delta, true)
  const percent = delta / baseline * 100
  if (!baseline || !Number.isFinite(percent)) return change
  const sign = percent < 0 ? '−' : percent > 0 ? '+' : ''
  return `${change} (${sign}${Math.abs(percent).toFixed(1)}%)`
}

export function Measurements({ selection, onSelect, direction, t, metricLabels = {} }: Props) {
  const common = new Map([
    ['ok', t('预检通过', 'Check passed')],
    ['lookahead', t('固定前瞻样点', 'Lookahead')],
    ['elapsed_seconds', t('耗时 (秒)', 'Elapsed (s)')],
  ])
  const labelFor = (key: string) => Object.hasOwn(metricLabels, key) ? metricLabels[key] : common.get(key) ?? key
  function checkFields(fields: Record<string, string | boolean | number>) {
    const entries = Object.entries(fields)
    return entries.length > 1 ? entries.filter(([key]) => key !== 'message') : entries
  }
  function checkValue(key: string, value: string | boolean | number) {
    if (key === 'ok' && typeof value === 'boolean') return value ? t('通过', 'Pass') : t('未通过', 'Fail')
    return typeof value === 'number' ? numberLabel(value) : String(value)
  }
  const { row, stage, dataset, metric, datasets, metrics, checks = {}, errors = [] } = selection
  const result = compare(row, metric)
  const arrow = /^(lower|min|minimize)$/i.test(direction) ? '↓' : /^(higher|max|maximize)$/i.test(direction) ? '↑' : ''
  return <section className="evo-measures">
    {errors.length > 0 && <div className="evo-errors" role="alert">
      {errors.map(issue => <div key={issue.stage + ':' + issue.dataset}>
        <strong>{stageLabel(issue.stage, t)}{t('失败', ' failed')} · {issue.dataset}</strong>
        <div>{issue.error}</div>
      </div>)}
    </div>}
    {Object.entries(checks).map(([name, fields]) => <div className="evo-results evo-fields" key={name}>
      <table>
        <caption>{t('检查结果', 'Checks')} · {name}</caption>
        <tbody>{checkFields(fields).map(([key, value]) =>
          <tr key={key}><th scope="row">{labelFor(key)}</th><td>{checkValue(key, value)}</td></tr>
        )}</tbody>
      </table>
    </div>)}
    <div className="evo-row">
      <h2>{t('逐种子配对实测', 'Paired measurements')}</h2>
      <div className="segmented">
        {stages.map(s => <button key={s} className={stage === s ? 'active' : ''}
          aria-pressed={stage === s} onClick={() => onSelect({ stage: s, dataset, metric })}>
          {stageLabel(s, t)}
        </button>)}
      </div>
    </div>
    {row ? <>
      <div className="evo-selectors">
        <select aria-label={t('数据集', 'Dataset')} value={dataset}
          onChange={e => onSelect({ stage, dataset: e.target.value, metric })}>
          {datasets.map(name => <option key={name}>{name}</option>)}
        </select>
        {metrics.length > 0 && <select aria-label={t('指标', 'Metric')} value={metric}
          onChange={e => onSelect({ stage, dataset, metric: e.target.value })}>
          {metrics.map(name => <option key={name} value={name}>{name}{name === metric ? ' ' + arrow : ''}</option>)}
        </select>}
        {result && <span className="muted">{t(`${result.pairs.length} 组配对`, `${result.pairs.length} paired`)}</span>}
      </div>
      {metrics.length > 1 && <div className="evo-results evo-overview">
        <table>
          <caption>{t('全部指标对比', 'All metrics')}</caption>
          <thead><tr>
            <th>{t('指标', 'Metric')}</th><th>{t('基线', 'Baseline')}</th>
            <th>{t('候选', 'Candidate')}</th><th>{t('变化', 'Change')}</th>
          </tr></thead>
          <tbody>{metrics.map(name => {
            const paired = name === metric ? result : compare(row, name)
            const baseline = paired?.baseline ?? row.baseline_metrics[name]
            const candidate = paired?.candidate ?? row.metrics[name]
            const delta = paired?.delta ?? (Number.isFinite(baseline) && Number.isFinite(candidate)
              ? candidate - baseline : NaN)
            return <tr key={name} className={name === metric ? 'active' : ''}
              onClick={() => onSelect({ stage, dataset, metric: name })}>
              <th scope="row">
                <button type="button" title={name} aria-pressed={name === metric}>{labelFor(name)}</button>
                {!paired && <small className="muted"> {t('汇总值（未配对）', 'Summary (unpaired)')}</small>}
              </th>
              <td>{numberLabel(baseline)}</td><td>{numberLabel(candidate)}</td>
              <td>{changeLabel(baseline, delta)}</td>
            </tr>
          })}</tbody>
        </table>
      </div>}
      {result ? <div className="evo-results">
        <table aria-label={t('逐种子配对实测', 'Paired measurements')}>
          <thead><tr>
            <th>{t('种子', 'Seed')}</th><th>{t('基线', 'Baseline')}</th>
            <th>{t('候选', 'Candidate')}</th><th>{t('变化', 'Change')}</th><th>{t('判定', 'Result')}</th>
          </tr></thead>
          <tbody>
            {[{ seed: null, ...result }, ...result.pairs].map(({ seed, baseline, candidate, delta }) => {
              const { label, tone } = verdict(delta, direction, t)
              return <tr key={seed ?? 'median'}>
                <th scope="row">{seed ?? t('中位数', 'Median')}</th>
                <td title={String(baseline)}>{numberLabel(baseline)}</td>
                <td title={String(candidate)}>{numberLabel(candidate)}</td>
                <td className={tone} title={String(delta)}>{numberLabel(delta, true)}</td>
                <td className={tone}>{label}</td>
              </tr>
            })}
          </tbody>
        </table>
      </div> : <div className="evo-missing">
        <b>{t('未配对', 'Unpaired')}</b>
        <p>{row.status === 'conflict' ? t('种子或实验条件不一致，无法比较。', 'Seeds or evaluation conditions differ.')
          : t('缺少完整的逐种子记录，无法比较。', 'Complete seed-level results are unavailable.')}</p>
      </div>}
    </> : <div className="empty">{t('此阶段暂无实测记录', 'No measurements for this stage')}</div>}
  </section>
}
