import { useState, type ReactNode } from 'react'
import type { Translate } from '../../types'

type Props = { title: string; t: Translate; controls: ReactNode; children: ReactNode }

export function VisualCard({title, t, controls, children}: Props) {
  const [full, setFull] = useState(false)
  const card = <section className="viz-card">
    <header>
      <h2>{title}</h2>
      {controls}
      <button onClick={() => setFull(!full)}>{full ? t('关闭', 'Close') : t('全屏', 'Fullscreen')}</button>
    </header>
    {children}
  </section>
  return full ? <dialog className="viz-dialog" aria-label={title} onClose={() => setFull(false)}
    ref={el => { if (el && !el.open) el.showModal() }}>{card}</dialog> : card
}
