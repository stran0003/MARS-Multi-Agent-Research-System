import type { Translate } from '../../types'
import { compare, numberLabel, stageLabel, stages, verdict, type Scope, type scopeFor } from './model'

interface Props {
  selection: ReturnType<typeof scopeFor>
  onSelect: (scope: Scope) => void
  direction: string
  t: Translate
}

export function Measurements({ selection, onSelect, direction, t }: Props) {
  const { row, stage, dataset, metric, datasets, metrics } = selection
  const result = compare(row, metric)
  const arrow = /^(lower|min|minimize)$/i.test(direction) ? '↓' : /^(higher|max|maximize)$/i.test(direction) ? '↑' : ''
  return <section className="evo-measures">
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
