import type { RunSummary, Translate } from './types';

export function isRunning(run: Pick<RunSummary, 'running' | 'state'>) {
  return run.running || ['running', 'step1', 'step2', 'starting', 'waiting_model', 'queued', 'implementing'].includes(run.state);
}

export function completionReason(run: RunSummary, t: Translate) {
  if (!['completed', 'success', 'finished'].includes(run.state)) return '';
  const reason = run.stop_reason?.trim();
  const budget = reason?.startsWith('budget:');
  const unmet = run.result_level === 'not_reached';
  if (!budget && !unmet) return run.stop_detail ? t('研究已结束', 'Study completed') : '';
  const limit = reason === 'budget:families'
    ? t('已达到家族总数上限', 'The study reached its family limit')
    : t('已达到预算上限', 'The study reached its budget limit');
  const message = budget
    ? limit + (unmet ? t('，研究结果尚未达标', ' before meeting the target') : '')
    : t('研究已结束，结果尚未达标', 'The study ended before meeting the target');
  return reason ? message + ' (' + reason + ')' : message;
}
