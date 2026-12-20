import { usePrefs } from '../../prefs';
import { sysviewUrl } from '../../sysviewBridge';
import type { ViewProps } from '../types';

export default function Panorama({pid, rid, t}: Pick<ViewProps, 'pid' | 'rid' | 't'>) {
  const {lang, theme} = usePrefs();
  const src = sysviewUrl(pid, rid, lang, theme);
  return <section className="panel panorama">
    <iframe key={src} src={src} title={t('原版全景架构图','Original architecture')} />
  </section>;
}
