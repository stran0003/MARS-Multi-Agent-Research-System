import { runPath, useQuery } from '../../api';
import { stageLabel, stages, type Translate, type Stage } from './model';

interface Receipt {
  kind: 'library' | 'context';
  configured?: boolean;
  tag?: string;
  package?: { stage?: string; quota?: number; chars?: number; text?: string };
  entries?: { kind: string; precision: string }[];
}

interface Props {
  t: Translate;
  pid: string;
  rid: string;
  version: number;
}

export function Snapshot({ t, pid, rid, version }: Props) {
  const { data, loading, error, refresh } = useQuery<{ snapshots: Receipt[] }>(
    rid ? runPath(pid, rid) + '/memory-snapshot' : '', version);
  const library = data?.snapshots.find(row => row.kind === 'library');
  const receipts = data?.snapshots.filter(row => row.kind === 'context') ?? [];
  if (error) return <div className="panel empty">
    {t('读取冻结快照失败', 'Could not load the snapshot')}
    <button className="btn" onClick={refresh}>{t('重试', 'Retry')}</button>
  </div>;
  if (!data?.snapshots.length) return <div className="panel empty">
    {loading ? t('读取中…', 'Loading…') : t('当前研究没有保存经验快照', 'No memory snapshot was saved for this run.')}
  </div>;
  return <section className="panel">
    <div className="mem-pad mem-record">
      <h2>{t('启动时的经验库', 'Library at launch')}</h2>
      <p className="muted">{t('只读快照与实际调用回执，后续的项目修订不会改变这里的内容。', 'These frozen records and call receipts are unaffected by later changes to project memory.')}</p>
      {library ? <details>
        <summary>{library.configured === false ? t('启动时未配置经验库', 'Library was not configured at launch')
          : t('查看启动清单', 'View launch manifest')}</summary>
        <pre className="mem-raw">{JSON.stringify(library, null, 2)}</pre>
      </details> : <span className="muted">{t('未保存启动清单', 'No launch manifest saved')}</span>}
    </div>
    <div className="mem-heading">
      <h2>{t('调用回执', 'Call receipts')} <span>{receipts.length}</span></h2>
    </div>
    {receipts.map((row, index) => {
      const pack = row.package;
      const stage = pack?.stage;
      const title = stage && Object.hasOwn(stages, stage)
        ? stageLabel(stage as Stage, t) : t('调用记录', 'Call record');
      return <details key={index} className="mem-receipt">
        <summary>
          <b>{index + 1} · {title}</b>
          <span className="muted">{pack?.chars != null
            ? [pack.chars, pack.quota].filter(n => n != null).join(' / ') + t(' 字', ' chars')
            : (row.entries?.length ?? 0) + t(' 条记录', ' entries')}</span>
        </summary>
        <div className="mem-pad">
          {pack?.text ? <p>{pack.text}</p> : <span className="muted">{t('回执中未保留正文', 'No context text in this receipt')}</span>}
          <details><summary>{t('原始回执', 'Source receipt')}</summary>
            <pre className="mem-raw">{JSON.stringify(row, null, 2)}</pre>
          </details>
        </div>
      </details>;
    })}
  </section>;
}
