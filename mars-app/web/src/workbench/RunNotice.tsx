import type { ViewId, ViewProps } from './types';
import { Icon } from './ui';

type Props = Pick<ViewProps, 'run' | 't' | 'navigate'> & { view: ViewId; openModels: () => void };

export function RunNotice({run, view, t, navigate, openModels}: Props) {
  if (!run) return null;
  if (run.approval && ['awaiting_approval', 'waiting_approval'].includes(run.state)) {
    if (view === 'proposals') return null;
    return <div className="pending-strip"><span className="wb-ellipsis">{t('研究已暂停，等待你确认下一步', 'Research paused for your review')}</span>
      <button className="wb-row" onClick={() => navigate('proposals')}>{t('前往确认', 'Review')} <Icon name="arrow" size={16} /></button></div>;
  }
  const reason = run.pause_reason?.trim();
  const detail = run.error_detail?.trim();
  if (!['interrupted', 'stopped', 'paused'].includes(run.state) || (!reason && !detail)) return null;
  const modelError = reason === 'model_configuration_error';
  return <section className="wb-pause" role="alert">
    <div>
      <strong>{modelError ? t('模型配置错误，研究已暂停', 'Research paused due to a model configuration error')
        : t('研究已暂停', 'Research paused')}</strong>
      {!modelError && reason && reason !== detail && <span> · {reason}</span>}
      {detail && <p>{detail}</p>}
      <p className="muted">{modelError
        ? t('请核对模型名称、接口地址和密钥，测试连接后再恢复研究。', 'Check the model name, endpoint and API key, then test the connection before resuming.')
        : t('请在调用轨迹中检查最近的失败记录，排除问题后再恢复研究。', 'Check recent failures in the call trace and resolve them before resuming.')}</p>
    </div>
    {modelError ? <button className="btn" onClick={openModels}>{t('模型连接', 'Model connections')}</button>
      : view !== 'trace' && <button className="btn" onClick={() => navigate('trace')}>{t('查看调用轨迹', 'View call trace')}</button>}
  </section>;
}
