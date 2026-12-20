import type { EvoNode } from './evolution/model';
import type { Proposal, Source, ViewProps, ViewId } from '../types';
import type { IconName } from '../ui';
import { stateLabel } from '../ui';

export type Observation = {id: string; label: string; state: string; events?: number; round_id?: string};
export interface Stage {
  title: string;
  icon: IconName;
  fact: string;
  input: string;
  output: string;
  rows: Observation[];
  tone: string;
  link: ViewId;
}

export function buildStages({t,run}: ViewProps, nodes: Observation[], sources?: Source[], proposals?: Proposal[], candidates?: EvoNode[]) {
  const outcome = stateLabel(run?.state ?? '', t);
  const files = candidates?.filter(n => n.kind === 'candidate');
  const fixes = files?.reduce((total,n) => total + (n.repairs ?? 0), 0);
  const checks = files?.flatMap(n => n.measurements ?? []).filter(row => row.stage === 'confirm');
  const datasets = new Set(checks?.map(row => row.dataset).filter(Boolean));
  const chosen = proposals?.filter(p => p.handoff).map(p => p.proposal_id);
  const count = (n: number | undefined, zh: string, en: string) => n ? n + t(zh, en) : '';
  const evidence = count(sources?.length, ' 条资料', ' sources');
  const ideas = count(proposals?.length, ' 份提案', ' proposals');
  const handoff = chosen?.length ? chosen.slice(0, 2).join(' / ') + t(' 入选',' selected') : '';
  const changes = count(fixes,' 次修复',' repairs') || count(files?.length, ' 个候选', ' candidates');
  const pairs = checks?.filter(row => row.status === 'matched').flatMap(row => row.pairs) ?? [];
  const seeds = new Set(pairs.map(row => row.seed));
  const validation = count(seeds.size,' 个配对种子',' paired seeds') || count(datasets.size,' 组确认记录',' confirmation sets');
  const metric = run?.metric || t('项目指标', 'Project metrics');
  const step = (title: string, icon: IconName, names: string[], link: ViewId, input: string, output: string, summary = ''): Stage => {
    const rows = nodes.filter(n => names.includes(n.label) && n.state !== 'unknown');
    const events = rows.reduce((n,r) => n + (r.events ?? 0), 0);
    const last = rows.at(-1)?.state ?? '';
    const waiting = rows.some(n => n.state === 'awaiting_approval');
    const tone = waiting ? 'amber' : ['error','failed'].includes(last) ? 'rose' :
      ['running','started'].includes(last) ? 'blue' : rows.length || summary ? 'green' : 'muted';
    const fact = waiting ? t('等待确认','Awaiting review') : tone === 'muted' ? t('暂无记录','No records') :
      summary || count(events,' 条记录',' events') || t('已有记录','Recorded');
    return {title, icon, fact, rows, tone, link, input, output: tone === 'muted' ? fact : output};
  };
  const stages = [
    step(t('校验任务','Task checks'), 'shield', ['step2.checks'], 'trace', run?.title ?? '', t('项目约束与预检记录','Project constraints and preflight checks')),
    step(t('问题分析','Analysis'), 'search', ['step1.analyze','gate.analysis'], 'trace', metric, t('研究问题与检索方向','Research questions and search terms')),
    step(t('资料检索','Retrieval'), 'literature', ['literature','step1.research'], 'literature', t('研究问题','Research questions'), evidence || t('检索记录','Retrieval records'), evidence),
    step(t('独立提案','Proposals'), 'proposals', ['proposals','step1.propose'], 'proposals', evidence || run?.title || '', ideas || t('提案原稿','Original proposals'), ideas),
    step(t('质询修订','Revision'), 'chat', ['step1.critique','step1.revise','step1.predict'], 'proposals', ideas || t('提案原稿','Original proposals'), t('评审意见与修订记录','Review feedback and revisions')),
    step(t('评审选择','Selection'), 'table', ['step1.judge','gate.ranking','handoff'], 'proposals', t('修订稿与评分','Revised proposals and scores'), handoff || t('评审记录','Review records'), handoff),
    step(t('编码修复','Coding'), 'code', ['step2.implement','gate.code','step2.pretrain'], 'evolution', handoff || t('交接稿','Handoff'), changes || t('候选版本','Candidate revisions'), changes),
    step(t('多组验证','Validation'), 'lab', ['step2.screen','step2.verify','step2.confirm','gate.reverify'], 'evolution', metric, [...datasets].join(' · ') || t('逐种子实测','Seed measurements'), validation),
    step(t('结论归档','Conclusion'), 'flag', ['step2.decide','gate.evaluation','gate.conclusion'], 'evolution', validation || metric, outcome[0]),
  ];
  const final = stages[8];
  if (final.rows.length && final.tone === 'green' && outcome[1] === 'green') {
    final.fact = final.rows.some(row => row.label === 'gate.conclusion' && row.state === 'pass')
      ? t('结论已通过','Conclusion approved') : outcome[0];
    final.output = final.fact;
  }
  if (run?.approval?.kind === 'proposals') {
    stages[5].tone = 'amber';
    stages[5].fact = stages[5].output = t('等待确认','Awaiting review');
  }
  return stages;
}
