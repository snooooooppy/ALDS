import { ColumnResize, useColumnSizing } from '@alds/workbench/column-sizing';
import { ResizeHeader } from '@alds/workbench/resizable-table';
import { useEffect, useState } from 'react';
import { Alert, Button, Modal, Select, Space, Table } from 'antd';
import { API_PREFIX, request } from '@/services/httpClient';
import { useToast } from '@/shared/hooks/useToast';
import { snapshot, type Snapshot } from './center';
import { fieldLabel, masterValue, tableNames as names } from './masterChanges';

type Kind = keyof typeof names;
type Action = 'disable' | 'enable' | 'restore';
type RecordsByKey = Record<string, Record<string, unknown>>;
type History = {
  revision: string;
  versions: { id: string; created: string; username: string | null; source: string }[];
  active: RecordsByKey;
  disabled: RecordsByKey;
};
type Diff = {
  identity: string;
  before: RecordsByKey[string] | null;
  after: RecordsByKey[string] | null;
};
type Preview = { changes: Diff[]; blocked?: string; preview?: string };
const actions = { disable: '移出主表', enable: '恢复到主表', restore: '恢复历史版本' };
const keyLabel = (key: string) =>
  key === 'settings' ? names.settings : JSON.parse(key).join(' · ');

export function MasterRecovery({
  initial,
  disabled,
  saved,
}: {
  initial: Kind;
  disabled: boolean;
  saved: (s: Snapshot) => void;
}) {
  const [kind, setKind] = useState<Kind>();
  return (
    <>
      <button
        className="portal-btn"
        disabled={disabled}
        title={disabled ? '请先保存或撤销更改' : undefined}
        onClick={() => setKind(initial)}
      >
        记录与版本管理
      </button>
      {kind && <RecoveryDialog key={kind} kind={kind} select={setKind} saved={saved} />}
    </>
  );
}
function RecoveryDialog({
  kind,
  select,
  saved,
}: {
  kind: Kind;
  select: (k?: Kind) => void;
  saved: (s: Snapshot) => void;
}) {
  const url = API_PREFIX + '/governance/master/' + kind;
  const { widths, total, resize: resizeColumns } = useColumnSizing(kind);
  const [history, setHistory] = useState<History>();
  const [target, setTarget] = useState<string>();
  const [action, setAction] = useState<Action>('restore');
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const { showToast } = useToast();
  useEffect(() => {
    let current = true;
    request<History>(url)
      .then((h) => {
        if (current) setHistory(h);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, [url]);
  const options = !history
    ? []
    : action === 'restore'
      ? history.versions.map((v) => ({
          value: v.id,
          label:
            new Date(v.created).toLocaleString() +
            ' · ' +
            (v.username || '系统') +
            ' · ' +
            v.id.slice(0, 8),
        }))
      : Object.keys(action === 'disable' ? history.active : history.disabled).map((value) => ({
          value,
          label: keyLabel(value),
        }));
  async function submit(step: 'publish' | 'preview') {
    setBusy(true);
    setError('');
    try {
      const result = await request<Preview>(url + '/' + step, {
        method: 'POST',
        body: { action, target, revision: history?.revision, preview: preview?.preview },
      });
      if (step === 'preview') setPreview(result);
      else {
        select();
        showToast('主数据已保存，将用于后续测算', 'success');
        try {
          saved(await snapshot());
        } catch {
          showToast('已发布，请刷新页面获取最新主数据', 'error');
        }
      }
    } catch (e) {
      setPreview((p) => (p ? { ...p, preview: undefined } : undefined));
      setError(e instanceof Error ? e.message : '操作失败');
    } finally {
      setBusy(false);
    }
  }
  function values(row: Diff, side: 'before' | 'after') {
    const data = row[side];
    if (!data) return '—';
    return Object.keys(data)
      .filter((k) => JSON.stringify(row.before?.[k]) !== JSON.stringify(row.after?.[k]))
      .map((k) => (
        <div key={k}>
          {fieldLabel(kind, k)} · {masterValue(k, data[k])}
        </div>
      ));
  }
  return (
    <Modal
      open
      title="记录与版本管理"
      className="mc-recovery"
      centered
      width={preview ? 820 : 650}
      closable={!busy}
      maskClosable={!busy}
      onCancel={() => {
        if (!busy) select();
      }}
      footer={
        <Space className="mc-recovery-footer">
          <Button disabled={busy} onClick={() => select()}>
            取消
          </Button>
          <span>
            {preview
              ? '第 2 步　核对差异'
              : '第 1 步　选择' +
                (action === 'restore' ? '版本' : '记录') +
                '　 / 　第 2 步　核对差异'}
          </span>
          {preview ? (
            <Button
              type="primary"
              loading={busy}
              disabled={!preview.preview || !!preview.blocked || !preview.changes.length}
              onClick={() => void submit('publish')}
            >
              确认发布
            </Button>
          ) : (
            <Button
              type="primary"
              loading={busy}
              disabled={!target}
              onClick={() => void submit('preview')}
            >
              预览变更
            </Button>
          )}
        </Space>
      }
    >
      <Space direction="vertical" style={{ width: '100%' }}>
        <p>先预览变更，确认后再发布。已保存的历史方案保持原样。</p>
        <div className="mc-recovery-fields">
          <div>
            <b>主数据表</b>
            <Select
              aria-label="主数据表"
              style={{ width: '100%' }}
              disabled={busy}
              value={kind}
              onChange={select}
              options={Object.entries(names).map(([value, label]) => ({ value, label }))}
            />
          </div>
          <div>
            <b>操作</b>
            <Select
              aria-label="变更方式"
              style={{ width: '100%' }}
              disabled={busy || kind === 'zones' || kind === 'settings'}
              value={action}
              options={Object.entries(actions).map(([value, label]) => ({ value, label }))}
              onChange={(v: Action) => {
                setAction(v);
                setTarget(undefined);
                setPreview(undefined);
                setError('');
              }}
            />
          </div>
        </div>
        <b>{action === 'restore' ? '目标版本' : '目标记录'}</b>
        <Select
          aria-label="记录或版本"
          style={{ width: '100%' }}
          showSearch
          optionFilterProp="label"
          disabled={busy}
          loading={!history && !error}
          placeholder={action === 'restore' ? '选择要恢复的版本' : '输入物料、供应商或箱型查找记录'}
          notFoundContent="暂无可选记录或版本"
          options={options}
          value={target}
          onChange={(v) => {
            setTarget(v);
            setPreview(undefined);
            setError('');
          }}
        />
        <p className="mc-recovery-note">
          {action === 'restore'
            ? '恢复将替换当前的' + names[kind] + (kind === 'settings' ? '。' : '表。')
            : action === 'disable'
              ? '移出后，记录将从主表中移除，可在这里恢复。'
              : '恢复后，记录将重新出现在主表中。'}
          {kind === 'geo' &&
            (action === 'enable'
              ? '恢复记录会沿用原启用状态。'
              : '若只想临时停用某个箱型，请返回表格，关闭该行的启用开关。')}
          {kind === 'zones' && '请在温区表格中切换启用状态。'}
        </p>
        {(error || preview?.blocked) && <Alert type="error" message={error || preview?.blocked} />}
        {preview && (
          <>
            <strong>
              {preview.changes.length
                ? '共 ' + preview.changes.length + ' 条变更'
                : '与当前版本一致'}
            </strong>
            <Button
              type="link"
              disabled={busy}
              onClick={() => {
                setPreview(undefined);
                setError('');
              }}
            >
              返回选择
            </Button>
            <ColumnResize.Provider value={resizeColumns}>
              <Table
                size="small"
                pagination={{ pageSize: 6 }}
                rowKey="identity"
                dataSource={preview.changes}
                components={{ header: { cell: ResizeHeader } }}
                style={total ? { width: total, maxWidth: '100%' } : undefined}
                scroll={{ x: total, y: 300 }}
                columns={[
                  {
                    title: '记录',
                    width: widths?.[0],
                    render: (_, r: Diff) => (
                      <>
                        {!r.before ? '新增' : !r.after ? '移除' : '修改'} · {keyLabel(r.identity)}
                      </>
                    ),
                  },
                  {
                    title: '当前值',
                    width: widths?.[1],
                    render: (_, r: Diff) => values(r, 'before'),
                  },
                  {
                    title: '发布后',
                    width: widths?.[2],
                    render: (_, r: Diff) => values(r, 'after'),
                  },
                ]}
              />
            </ColumnResize.Provider>
          </>
        )}
      </Space>
    </Modal>
  );
}
