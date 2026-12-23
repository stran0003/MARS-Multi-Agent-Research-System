import { useEffect, useRef, useState } from 'react'
import type { Translate, ViewProps } from '../../types'
import { Drawer, Icon, Raw } from '../../ui'
import type { EvoNode } from './model'

const simple = (value: unknown) => typeof value === 'string' || typeof value === 'number' ? String(value) : '—'

function Diff({ files }: { files: NonNullable<EvoNode['diff']> }) {
  return <>{files.map((file, i) => <div className="evo-file" key={i}>
    <strong><Icon name="file" size={15} />{file.path}</strong>
    <code>{file.patch.split('\n').map((line, j) =>
      <span className={line.startsWith('+') ? 'good' : 'bad'} key={j}>{line}</span>
    )}</code>
  </div>)}</>
}

function CodeDialog({ files, title, close, t }: {
  files: NonNullable<EvoNode['diff']>; title: string; close: () => void; t: Translate
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.showModal?.()
    return () => el.close?.()
  }, [])
  return <dialog ref={ref} className="evo-code-dialog" aria-label={title}
    onCancel={e => { e.preventDefault(); close() }}
    onClick={e => { if (e.target === ref.current) close() }}>
    <header>
      <h2>{title}</h2>
      <button type="button" className="icon-btn" aria-label={t('退出全屏', 'Exit full screen')}
        title={t('退出全屏', 'Exit full screen')} onClick={close}><Icon name="close" /></button>
    </header>
    <div className="evo-code-body"><Diff files={files} /></div>
  </dialog>
}

interface Props {
  node: EvoNode
  t: Translate
  navigate: ViewProps['navigate']
}

export function Changes({ node, navigate, t }: Props) {
  const [expanded, setExpanded] = useState(false)
  const [codeFull, setCodeFull] = useState(false)
  const { origin, attempts = [], diff = [], precheck, route_id, iteration } = node
  const repairs = node.repairs ?? attempts.length
  const issue = attempts.at(-1)?.mismatches?.[0]
  return <section className="evo-changes">
    <div className="evo-row">
      <h2>{t('代码变更与修复记录', 'Code & repairs')}</h2>
      {origin && <button className="evo-link" onClick={() =>
        navigate('proposals', `${origin.round_id}:${origin.proposal_id}`)}>
        {t('提案', 'Proposal')} {origin.proposal_id} <Icon name="arrow" size={14} />
      </button>}
    </div>
    {(node.decision_summary || node.decision_detail) && <div className="evo-verdict">
      <strong>{t('评审结论', 'Evaluation verdict')}</strong>
      {node.decision_summary && <p>{node.decision_summary}</p>}
      {node.decision_detail && node.decision_detail !== node.decision_summary && <p>{node.decision_detail}</p>}
    </div>}
    {(node.task || origin?.title) && <p className="evo-summary">{node.task || origin?.title}</p>}
    {diff.length > 0 ? <>
      <div className="evo-code-bar">
        <span className="muted">{t(`已改动 ${diff.length} 个文件`, `${diff.length} file${diff.length === 1 ? '' : 's'} changed`)}</span>
        <button type="button" className="evo-link" onClick={() => setCodeFull(true)}>
          <Icon name="expand" size={14} />{t('全屏看代码', 'Full screen code')}
        </button>
      </div>
      <div className="evo-preview"><Diff files={diff} /></div>
    </>
      : <p className="muted">{t('未记录可核对的代码差异', 'No verified code changes available')}</p>}
    {codeFull && <CodeDialog files={diff}
      title={`${route_id || ''} · ${t(`第 ${iteration ?? ''} 代代码变更`, `Gen ${iteration ?? ''} code changes`)}`}
      close={() => setCodeFull(false)} t={t} />}
    <div className="evo-check">
      <span>{t('预检退回', 'Precheck returns')} <b>{node.repairs == null && !attempts.length ? '—' :
        t(`${repairs} 次`, String(repairs))}</b></span>
      {typeof precheck === 'boolean' && <span className={precheck ? 'good' : 'bad'}>
        {precheck ? (repairs ? t('修复后通过', 'Passed after repair') : t('预检通过', 'Passed'))
          : t('预检未通过', 'Failed')}
      </span>}
    </div>
    {issue?.field && <div className="evo-issue">{simple(issue.field)} · {t('声明', 'Declared')} {simple(issue.declared)}
      {' → '}{t('实测', 'Measured')} {Array.isArray(issue.measured)
        ? issue.measured.slice(0, 5).map(simple).join(', ') : simple(issue.measured)}</div>}
    <div className="evo-row">
      <button className="evo-link" onClick={() => setExpanded(true)}>{t('查看提交记录', 'View commits')}</button>
      <button className="btn" onClick={() => navigate('trace', `coding:${route_id}:${iteration}`)}>
        <Icon name="trace" size={15} />{t('编码轨迹', 'Coding trace')}
      </button>
    </div>
    {expanded && <Drawer title={t('提交与修复记录', 'Commits & repairs')} close={() => setExpanded(false)} t={t}>
      <div className="evo-history">
        <p>{t('起始版本', 'Base commit')} <code>{node.base_commit || '—'}</code></p>
        {attempts.map((attempt, i) => <div key={i}>
          <h3>{t(`第 ${i + 1} 次退回`, `Return ${i + 1}`)}</h3>
          <code>{attempt.repair_from}</code>
          <p>{attempt.task}</p>
          <Raw t={t} title={t('检查详情', 'Check details')} value={attempt} />
        </div>)}
        <p>{t('提交版本', 'Submitted commit')} <code>{node.commit || '—'}</code></p>
        {diff.length > 0 && <><h3>{t('代码差异预览', 'Code change preview')}</h3><Diff files={diff} /></>}
      </div>
    </Drawer>}
  </section>
}
