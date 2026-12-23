import type { ViewId, ViewProps } from './types';
import { completionReason, isRunning } from './studyStatus';
import { Icon } from './ui';

type Props = Pick<ViewProps, 'run' | 't' | 'navigate' | 'readOnly' | 'startStudy'> & {
  view: ViewId; openModels: () => void; openControls: (action?: 'resume') => void;
};

export function RunNotice({run, view, t, navigate, openModels, readOnly, openControls, startStudy}: Props) {
  if (!run) return null;
  if (run.approval && ['awaiting_approval', 'waiting_approval'].includes(run.state)) {
    if (view === 'proposals') return null;
    return <div className="pending-strip"><span className="wb-ellipsis">{t('研究已暂停，等待你确认下一步', 'Research paused for your review')}</span>
      <button className="wb-row" onClick={() => navigate('proposals')}>{t('前往确认', 'Review')} <Icon name="arrow" size={16} /></button></div>;
  }
  const end = completionReason(run, t);
  if (end) return <section className="wb-pause wb-ended" role="status">
    <div><strong>{end}</strong>
      {run.stop_detail && <details open>
        <summary>{t('最终停止原因', 'Final stop reason')}</summary>
        <p>{run.stop_detail}</p>
      </details>}
      <p>{t('已结束的研究无法原地继续。可新建研究并调整预算。', 'Completed studies cannot resume. Start a new study to adjust the budget.')}</p>
    </div>
    {!readOnly && <button className="primary" onClick={startStudy}>+ {t('新建研究', 'New research')}</button>}
  </section>;
  const reason = run.pause_reason?.trim();
  const detail = run.error_detail?.trim();
  if (!['interrupted', 'stopped'].includes(run.state) && !(run.state === 'paused' && (reason || detail))) return null;
  const modelError = reason === 'model_configuration_error';
  return <section className="wb-pause" role="alert">
    <div>
      <strong>{modelError ? t('模型配置错误，研究已暂停', 'Research paused due to a model configuration error')
        : t('研究已暂停', 'Research paused')}</strong>
      {!modelError && reason && reason !== detail && <span> · {reason}</span>}
      {detail && <p>{detail}</p>}
      {(detail || reason) && <p className="muted">{modelError
        ? t('请核对模型名称、接口地址和密钥，测试连接后再恢复研究。', 'Check the model name, endpoint and API key, then test the connection before resuming.')
        : t('请在调用轨迹中检查最近的失败记录，排除问题后再恢复研究。', 'Check recent failures in the call trace and resolve them before resuming.')}</p>}
    </div>
    {modelError ? <button className="btn" onClick={openModels}>{t('模型连接', 'Model connections')}</button>
      : (reason || detail) && view !== 'trace' && <button className="btn" onClick={() => navigate('trace')}>{t('查看调用轨迹', 'View call trace')}</button>}
    <button className="btn" onClick={() => openControls()}>{t('查看状态', 'View status')}</button>
    {!readOnly && !isRunning(run) && !run.approval &&
      <button className="primary" onClick={() => openControls('resume')}>{t('继续研究', 'Resume')}</button>}
  </section>;
}
