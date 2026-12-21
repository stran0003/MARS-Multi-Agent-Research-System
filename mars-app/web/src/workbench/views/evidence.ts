import type { Proposal, Source, SourceRef, Translate, RunSummary } from '../types';

export const sourceKey = (row: SourceRef) => row.round_id + ':' + row.source_id;
export const proposalKey = (row: Pick<Proposal, 'round_id' | 'proposal_id'>) => row.round_id + ':' + row.proposal_id;

export function citedBy(row: Source, plans: Proposal[]) {
  return plans.flatMap(plan => {
    const citation = [...(plan.citations ?? []), ...(plan.original_citations ?? [])].find(({source}) =>
      source && source.project_id === row.project_id && source.run_id === row.run_id && sourceKey(source) === sourceKey(row));
    return citation ? [{plan, usage: citation.how_used}] : [];
  });
}

export function decision(row: Source) {
  if (typeof row.kept === 'boolean') return row.kept ? 'kept' : 'excluded';
  if (row.selected === false) return 'excluded';
  return 'unknown';
}

export function sourceStatus(row: Source, cited: boolean, t: Translate) {
  switch (decision(row)) {
    case 'kept': return [t('已采纳','Adopted'), 'green'];
    case 'excluded': return [t('已排除','Excluded'), ''];
    default: return cited ? [t('已引用','Cited'), 'blue'] : [t('已检索','Retrieved'), ''];
  }
}

export function excerpt(row: Source) {
  const card = row.cards?.[0];
  const text = [card?.mechanism, card?.quote, row.abstract, row.text]
    .find((value): value is string => typeof value === 'string' && Boolean(value.trim()));
  return text?.trim() ?? '';
}

export function approvalRound(run: RunSummary) {
  const pending = run.approval;
  const number = pending?.round ?? pending?.payload?.round ?? pending?.id?.match(/(?:^|:)proposals-(\d+)(?::|$)/)?.[1];
  return number != null ? 'r' + number : run.rounds.at(-1) ?? 'r0';
}

export function pendingChoices(run: RunSummary | null): Proposal[] {
  if (!run?.approval || run.approval.kind !== 'proposals') return [];
  const choices = run.approval.payload?.choices;
  if (!Array.isArray(choices)) return [];
  return choices.flatMap(value => {
    const choice = typeof value === 'string' ? {id: value} : value;
    return choice?.id ? [{round_id: approvalRound(run), proposal_id: choice.id,
      title: choice.title || choice.id, original: {one_sentence: choice.one_sentence}, citations: []}] : [];
  });
}
