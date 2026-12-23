import { useEffect, useId, useRef, useState } from 'react';
import { api } from '../api';
import { EN } from '../en';
import './constraint-field.css';

type Props = {
  value: string;
  onChange: (text: string) => void;
  t: (zh: string, en: string) => string;
  disabled?: boolean;
  files?: string[] | string;
  projectId?: string;
};

export function ConstraintField({ value, onChange, t, disabled, files, projectId }: Props) {
  const id = useId();
  const input = useRef<HTMLTextAreaElement>(null);
  const [declared, setDeclared] = useState<string[] | string>([]);
  useEffect(() => {
    if (!projectId) return;
    let active = true;
    setDeclared([]);
    api.projects().then(({ projects }) => {
      const project = projects.find(p => p.id === projectId);
      if (active) setDeclared(project?.config?.repo?.editable_files ?? []);
    }, () => {});
    return () => { active = false; };
  }, [projectId]);

  const tr = (zh: string) => t(zh, EN[zh]);
  const paths = files ?? declared;
  const names = (Array.isArray(paths) ? paths : paths.split('\n')).map(s => s.trim()).filter(Boolean);
  const template = [
    tr('仅修改项目声明的可编辑源码文件，保持与基线输入输出接口完全兼容'),
    ...(names.length ? [tr('可编辑文件') + ' · ' + names.join(', ')] : []),
    tr('保持纯静态前馈与数值稳定，禁用不合规的动态或重开销算子'),
    tr('严禁仅靠调超参、精度降级或作弊输出刷分，必须做结构/算法级改进'),
    tr('优先单随机种子快速验证，确保结果可复现'),
  ].join('\n');
  const canFill = !disabled && !value;
  return <div className="constraint-field">
    <div className="constraint-heading">
      <label htmlFor={id}>{tr(projectId ? '硬约束（选填）' : '硬约束')}</label>
      {canFill && <button type="button" onClick={() => {
        onChange(template);
        input.current?.focus();
      }}>{tr('Tab 补全模板')}</button>}
    </div>
    <textarea ref={input} id={id} rows={6} value={value} disabled={disabled} placeholder={template}
      onChange={e => onChange(e.target.value)}
      onKeyDown={e => {
        if (canFill && e.key === 'Tab' && !e.shiftKey && !e.altKey && !e.ctrlKey && !e.metaKey) {
          e.preventDefault();
          onChange(template);
        }
      }} />
  </div>;
}
