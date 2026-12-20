import { useState } from 'react';
import { style, layout } from 'virtual:mars-panorama';
import { usePrefs } from '../../prefs';
import type { Translate } from '../types';

// Reuse the original SVG layout and assembly legend without mounting the
// standalone viewer's run selector, replay engine or network client.
export default function Panorama({t}: {t: Translate}) {
  const [scale, setScale] = useState(100);
  const {lang, theme} = usePrefs();
  const html = '<!doctype html><meta charset="utf-8">' +
    style.replace('(prefers-color-scheme:dark)', theme === 'dark' ? 'all' : 'not all') +
    'body{margin:0;padding:0}#stage{width:100%;overflow:visible}#stage svg{display:block;width:100%;height:auto;min-width:0;pointer-events:none}</style>' +
    '<div id="stage"></div><script>const FLOW=null,RUN=\'\',T=null,LANG="' + lang + '";' + layout + '\ndraw();</script>';
  return <section className="panel panorama">
    <div className="wb-row">
      <button className="btn" aria-label={t('缩小','Zoom out')} disabled={scale === 100} onClick={() => setScale(scale - 50)}>−</button>
      <button className="btn" title={t('适应窗口','Fit to window')} onClick={() => setScale(100)}>{scale}%</button>
      <button className="btn" aria-label={t('放大','Zoom in')} disabled={scale >= 500} onClick={() => setScale(scale + 50)}>+</button>
    </div>
    <div><iframe sandbox="allow-scripts" title={t('原版全景架构图','Original architecture')} style={{width: scale + '%'}} srcDoc={html} /></div>
  </section>;
}
