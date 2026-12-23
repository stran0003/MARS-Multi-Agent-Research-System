import { useEffect, useRef, useState } from 'react';
import { api, request, type MetricMeta } from '../api';
import './constraint-field.css';

export type GateBound = 'max_worse' | 'max' | 'min';

export interface StudyGateRow {
  metric: string;
  bound: GateBound;
  value: string;
  placeholder: string;
}

export interface ContractGate {
  metric: string;
  max_worse?: number;
  max?: number;
  min?: number;
}

type ExperimentRow = {
  status?: string;
  candidate?: string | null;
  metrics?: Record<string, number>;
};

const COMPUTE_RE = /mac|flop|bop|mul|ops/i;
const PARAMS_RE = /param|coeff|weight/i;

function suggestUpper(baseline: number | undefined, fallback: number): string {
  if (typeof baseline === 'number' && Number.isFinite(baseline) && baseline > 0) {
    const target = baseline * 0.7;
    const step = target >= 10000 ? 1000 : target >= 1000 ? 100 : target >= 100 ? 10 : 1;
    return String(Math.max(step, Math.round(target / step) * step));
  }
  return String(fallback);
}

function buildDefaultRows(
  primary: string,
  fields: Record<string, MetricMeta>,
  baseline: Record<string, number>,
): StudyGateRow[] {
  const keys = Object.keys(fields);
  const head = primary || keys[0] || '';
  const rows: StudyGateRow[] = [{
    metric: head,
    bound: 'max_worse',
    value: '',
    placeholder: '0.3',
  }];
  const others = keys.filter(key => key !== head);
  const computeKey = others.find(key => COMPUTE_RE.test(key));
  if (computeKey) {
    rows.push({
      metric: computeKey,
      bound: 'max',
      value: '',
      placeholder: suggestUpper(baseline[computeKey], 40000),
    });
  }
  const paramsKey = others.find(key => key !== computeKey && PARAMS_RE.test(key));
  if (paramsKey) {
    rows.push({
      metric: paramsKey,
      bound: 'max',
      value: '',
      placeholder: suggestUpper(baseline[paramsKey], 24000),
    });
  }
  return rows;
}

export function buildContractGates(rows: StudyGateRow[]): ContractGate[] {
  const result: ContractGate[] = [];
  rows.forEach((row, index) => {
    const metric = row.metric.trim();
    if (!metric) return;
    const raw = row.value.trim();
    const effective = raw !== '' ? raw : (index === 0 && row.placeholder ? row.placeholder : '');
    if (effective === '') return;
    const num = Number(effective);
    if (!Number.isFinite(num)) return;
    result.push({ metric, [row.bound]: num });
  });
  return result;
}

export function formatGateSummary(
  gate: ContractGate,
  t: (zh: string, en: string) => string,
  labels: Record<string, string> = {},
): string {
  const name = labels[gate.metric] ? `${labels[gate.metric]} (${gate.metric})` : gate.metric;
  if (gate.max_worse !== undefined) return `${name} · ${t('最大退化', 'Max degradation')} ≤ ${gate.max_worse}`;
  if (gate.max !== undefined) return `${name} · ${t('上限', 'Upper')} ≤ ${gate.max}`;
  if (gate.min !== undefined) return `${name} · ${t('下限', 'Lower')} ≥ ${gate.min}`;
  return name;
}

type Props = {
  projectId: string;
  fallbackMetric?: string;
  rows: StudyGateRow[];
  onChange: (rows: StudyGateRow[]) => void;
  onLabels?: (labels: Record<string, string>) => void;
  t: (zh: string, en: string) => string;
};

export function StudyGates({ projectId, fallbackMetric = '', rows, onChange, onLabels, t }: Props) {
  const [fields, setFields] = useState<Record<string, MetricMeta>>({});
  const edited = useRef(false);
  const onChangeRef = useRef(onChange);
  const onLabelsRef = useRef(onLabels);
  onChangeRef.current = onChange;
  onLabelsRef.current = onLabels;

  useEffect(() => {
    edited.current = false;
    let active = true;
    setFields({});
    const headers = projectId ? { 'X-Mars-Project': projectId } : undefined;
    Promise.all([
      api.declaration(projectId || undefined).catch(() => null),
      request<ExperimentRow[]>('/api/experiments?limit=50', headers ? { headers } : undefined).catch(() => []),
    ]).then(([decl, exps]) => {
      if (!active) return;
      const declaredFields = decl?.metrics?.fields ?? {};
      setFields(declaredFields);
      const labelMap: Record<string, string> = {};
      for (const [k, meta] of Object.entries(declaredFields)) {
        if (meta?.label) labelMap[k] = meta.label;
      }
      onLabelsRef.current?.(labelMap);
      const list = Array.isArray(exps) ? exps : [];
      const baseRow = [...list].reverse().find(r => r?.status === 'completed' && !r.candidate && r.metrics);
      const baselineMetrics = baseRow?.metrics ?? {};
      if (!edited.current) {
        const primary = decl?.metrics?.primary || fallbackMetric;
        onChangeRef.current(buildDefaultRows(primary, declaredFields, baselineMetrics));
      }
    });
    return () => { active = false; };
  }, [projectId, fallbackMetric]);

  const fieldKeys = Object.keys(fields);
  const hasUnfilled = rows.some(row => !row.value.trim() && Boolean(row.placeholder));

  function updateRow(index: number, patch: Partial<StudyGateRow>) {
    edited.current = true;
    onChange(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  }

  function fillAllDefaults() {
    edited.current = true;
    onChange(rows.map(row => (!row.value.trim() && row.placeholder ? { ...row, value: row.placeholder } : row)));
  }

  function addRow() {
    edited.current = true;
    const used = new Set(rows.map(r => r.metric));
    const nextMetric = fieldKeys.find(k => !used.has(k)) ?? '';
    const nextPlaceholder = COMPUTE_RE.test(nextMetric) ? '40000' : PARAMS_RE.test(nextMetric) ? '24000' : '';
    onChange([...rows, { metric: nextMetric, bound: 'max', value: '', placeholder: nextPlaceholder }]);
  }

  function removeRow(index: number) {
    edited.current = true;
    onChange(rows.filter((_, i) => i !== index));
  }

  return (
    <section className="wb-gates">
      <div className="constraint-heading">
        <h3>{t('验收指标与约束', 'Acceptance gates')}</h3>
        {hasUnfilled && (
          <button type="button" onClick={fillAllDefaults}>
            {t('Tab 补全默认数值', 'Tab to fill defaults')}
          </button>
        )}
      </div>
      <div className="wb-gate-list">
        {rows.map((row, index) => (
          <div className="wb-gate-row" key={index}>
            <label>
              <span>{t('指标', 'Metric')}</span>
              {fieldKeys.length > 0 ? (
                <select
                  aria-label={t('指标', 'Metric') + ' ' + (index + 1)}
                  value={row.metric}
                  onChange={e => updateRow(index, { metric: e.target.value })}
                >
                  {!fieldKeys.includes(row.metric) && (
                    <option value={row.metric}>{row.metric || t('选择指标', 'Select metric')}</option>
                  )}
                  {fieldKeys.map(key => (
                    <option key={key} value={key}>
                      {fields[key]?.label ? `${fields[key].label} (${key})` : key}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  aria-label={t('指标', 'Metric') + ' ' + (index + 1)}
                  placeholder={t('默认采用项目主指标', 'Defaults to project metric')}
                  value={row.metric}
                  onChange={e => updateRow(index, { metric: e.target.value })}
                />
              )}
            </label>
            <label>
              <span>{t('约束方式', 'Rule')}</span>
              <select
                aria-label={t('约束方式', 'Rule') + ' ' + (index + 1)}
                value={row.bound}
                onChange={e => {
                  const bound = e.target.value as GateBound;
                  const placeholder = bound === 'max_worse' ? '0.3' : row.placeholder === '0.3' ? '' : row.placeholder;
                  updateRow(index, { bound, placeholder });
                }}
              >
                <option value="max_worse">{t('最大退化', 'Max degradation')}</option>
                <option value="max">{t('上限 (≤)', 'Upper (≤)')}</option>
                <option value="min">{t('下限 (≥)', 'Lower (≥)')}</option>
              </select>
            </label>
            <label>
              <span>{row.bound === 'max_worse' ? t('最大退化', 'Max degradation') : t('阈值', 'Threshold')}</span>
              <input
                type="number"
                step="any"
                aria-label={(row.bound === 'max_worse' ? t('最大退化', 'Max degradation') : t('阈值', 'Threshold')) + ' ' + (index + 1)}
                value={row.value}
                placeholder={row.placeholder}
                onChange={e => updateRow(index, { value: e.target.value })}
                onKeyDown={e => {
                  if (!row.value.trim() && row.placeholder && e.key === 'Tab' && !e.shiftKey && !e.altKey && !e.ctrlKey && !e.metaKey) {
                    e.preventDefault();
                    updateRow(index, { value: row.placeholder });
                  }
                }}
              />
            </label>
            {rows.length > 1 && (
              <button
                type="button"
                className="wb-gate-remove"
                aria-label={t('移除约束', 'Remove gate') + ' ' + (index + 1)}
                onClick={() => removeRow(index)}
              >
                ×
              </button>
            )}
          </div>
        ))}
      </div>
      <div className="wb-row">
        <button type="button" className="btn" onClick={addRow}>
          + {t('添加约束指标', 'Add metric gate')}
        </button>
      </div>
      <small>
        {t(
          '灰字为建议默认值，光标在空数值框内按 Tab 可补全当前项，点右上角可一键补全；主指标留空默认最大退化 0.3，其余留空不设硬上限。',
          'Gray text shows suggested defaults. Press Tab in an empty field or click above to fill. Blank primary defaults to 0.3; blank extra rows are ignored.',
        )}
      </small>
    </section>
  );
}
