import { navigation, type ViewId, type ViewProps } from './types';
import { Icon } from './ui';

export function MainNav({view,t,navigate}: Pick<ViewProps,'t' | 'navigate'> & {view: ViewId}) {
  return <nav aria-label={t('主视图','Views')}>
    {navigation.map(([id, zh, en]) => <button key={id} data-view={id} aria-label={t(zh,en)} title={t(zh,en)}
      aria-current={id === view ? 'page' : undefined} className={'side-item' + (id === view ? ' active' : '')} onClick={() => navigate(id)}>
      <Icon name={id} /><span>{t(zh,en)}</span>
    </button>)}
  </nav>;
}
