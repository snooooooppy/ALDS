import { ask } from '@/shared/components/decision';
import { account } from '@/services/httpClient';
import { Button, Modal, Select } from 'antd';
import { useState } from 'react';
import { saveDimensions, type DimensionItem, type OrderListResponse } from '@/services/api';
import { PackingLoader } from '@/shared/components/AsyncState';
import './dimensions.css';

const fields = [
  ['length_mm', '长'],
  ['width_mm', '宽'],
  ['height_mm', '高'],
] as const;

function form(item: DimensionItem) {
  const input = (value: string) => (Number(value) > 0 ? value : '');
  return {
    length_mm: input(item.length_mm),
    width_mm: input(item.width_mm),
    height_mm: input(item.height_mm),
  };
}

type Props = {
  source: OrderListResponse;
  hasSimulation: boolean;
  workspace: string;
  zones: string[];
  onClose: () => void;
  onSaved: (orders: OrderListResponse, message: string, run: boolean) => void;
};
type Action = 'temporary' | 'clear' | 'publish' | 'simulate';

export function DimensionDialog({
  source,
  workspace,
  zones,
  hasSimulation,
  onClose,
  onSaved,
}: Props) {
  const items = source.dimension_items ?? [];
  const [sap, setSap] = useState((items.find((i) => !i.temporary) ?? items[0])?.sap_code);
  const selected = items.find((i) => i.sap_code === sap) ?? items[0];
  const [dims, setDims] = useState(() => form(selected));
  const [name, setName] = useState(selected.name);
  const [temperature, setTemperature] = useState(selected.temperature);
  const [error, setError] = useState('');
  const [pending, setPending] = useState<Action>();
  const busy = !!pending;
  const [publishing, setPublishing] = useState(false);
  const changed = fields.some(([k]) => dims[k] !== form(selected)[k]);
  async function select(item: DimensionItem) {
    if (changed && !(await ask('放弃当前物料未保存的尺寸？'))) return;
    setError('');
    setPublishing(false);
    setSap(item.sap_code);
    setDims(form(item));
    setName(item.name);
    setTemperature(item.temperature);
  }
  async function submit(choice: Action) {
    const action = choice === 'simulate' ? 'temporary' : choice;
    if (
      action === 'temporary' &&
      fields.some(
        ([k]) =>
          !/^\d+(\.\d{1,2})?$/.test(dims[k]) || Number(dims[k]) <= 0 || Number(dims[k]) > 100000,
      )
    ) {
      setError('请填写大于 0 且不超过 100000 毫米的长、宽、高，最多保留两位小数。');
      return;
    }
    if (action === 'publish' && (!name.trim() || !temperature)) {
      setError('请确认药品名称和产品默认存储温区。');
      return;
    }
    if (action === 'clear' && !(await ask('撤销后，该物料涉及的订单将重新标记为待补尺寸。继续？')))
      return;
    setPending(choice);
    setError('');
    try {
      const saved = await saveDimensions(
        {
          action,
          sap_code: selected.sap_code,
          revision: source.revision ?? 0,
          product_version: source.product_version ?? 0,
          dimensions: action === 'temporary' ? dims : undefined,
          name: action === 'publish' ? name : '',
          temperature: action === 'publish' ? temperature : '',
        },
        workspace,
      );
      const message =
        action === 'publish'
          ? '尺寸已写入产品主数据'
          : action === 'clear'
            ? '已撤销临时尺寸'
            : '已应用到本批次的 ' + selected.ticket_count + ' 票订单，未写入主数据';
      onSaved(saved, message, choice === 'simulate');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setPending(undefined);
    }
  }
  function actionProps(choice: Action) {
    const active = pending === choice;
    return {
      disabled: selected.conflict || (busy && !active),
      'aria-busy': active,
      loading: active && { icon: <PackingLoader /> },
      onClick: () => void submit(choice),
    };
  }
  return (
    <Modal
      className="size-correction"
      title={publishing ? '确认写入产品主数据' : '临时补录包装尺寸'}
      open
      width={590}
      footer={null}
      maskClosable={false}
      closable={!busy}
      onCancel={async () => {
        if (!busy && (!changed || (await ask('放弃未保存的尺寸？')))) onClose();
      }}
    >
      <section>
        <label>物料编码 · {items.length} 个物料</label>
        <Select
          aria-label="选择补录物料"
          showSearch={{ optionFilterProp: 'label' }}
          disabled={busy || publishing}
          style={{ width: '100%' }}
          value={selected.sap_code}
          options={items.map((i) => ({
            value: i.sap_code,
            label: i.sap_code + ' · ' + i.name + (i.temporary ? '（已临时补录）' : ''),
          }))}
          onChange={(id) => select(items.find((i) => i.sap_code === id)!)}
        />
        <div className="size-impact">
          <b>
            {selected.ticket_count} 票 · {selected.line_numbers.length} 行
          </b>
          <span>
            订单行 {selected.line_numbers.slice(0, 12).join('、')}
            {selected.line_numbers.length > 12 ? '…' : ''}
          </span>
          <span>最小包装单位 {selected.unit}</span>
        </div>
        {selected.conflict ? (
          <p role="alert">该编码存在多种包装单位，请先在订单明细中统一单位。</p>
        ) : (
          <>
            <div className="size-inputs">
              {fields.map(([key, label]) => (
                <label key={key}>
                  {label}（mm）
                  <input
                    aria-label={'包装' + label + '（mm）'}
                    inputMode="decimal"
                    maxLength={20}
                    value={dims[key]}
                    disabled={busy || publishing}
                    placeholder="填写尺寸"
                    onChange={(e) => {
                      setDims({ ...dims, [key]: e.target.value.trim() });
                      setError('');
                    }}
                  />
                </label>
              ))}
            </div>
            {publishing ? (
              <div className="size-publish">
                {selected.known ? (
                  <span>保留当前物料名称和默认存储温区，仅更新上述尺寸。</span>
                ) : (
                  <>
                    <label>
                      药品/物料名称
                      <input
                        value={name}
                        disabled={busy}
                        maxLength={256}
                        onChange={(e) => setName(e.target.value)}
                      />
                    </label>
                    <label>
                      默认存储温区
                      <select
                        value={temperature}
                        disabled={busy}
                        onChange={(e) => setTemperature(e.target.value)}
                      >
                        <option value="">请选择存储温区</option>
                        {zones.map((t) => (
                          <option key={t}>{t}</option>
                        ))}
                      </select>
                    </label>
                  </>
                )}
                <p>确认后将用于后续订单，并记录在主数据操作日志中。</p>
              </div>
            ) : (
              <p className="size-note">
                仅用于本批次相同物料的整票测算。重新导入订单或退出应用后清除。需要长期保留时，请先保存临时尺寸，再单独确认写入主数据。
              </p>
            )}
          </>
        )}
        {hasSimulation && !selected.conflict && (
          <div className="notice notice--warn">
            修改尺寸或写入主数据后，当前方案会失效。重新测算将重置本批次的人工调整和发运勾选。
          </div>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
      <div className="size-actions">
        {publishing ? (
          <>
            <Button
              disabled={busy}
              onClick={() => {
                setError('');
                setPublishing(false);
              }}
            >
              返回
            </Button>
            <Button type="primary" {...actionProps('publish')}>
              确认写入产品主数据
            </Button>
          </>
        ) : selected.conflict ? (
          <Button onClick={onClose}>返回核对</Button>
        ) : (
          <>
            {selected.temporary && (
              <>
                <Button type="link" danger {...actionProps('clear')}>
                  撤销补录
                </Button>
                <Button
                  disabled={!account.maintain || busy || changed}
                  onClick={() => setPublishing(true)}
                >
                  写入产品主数据
                </Button>
              </>
            )}
            {(!selected.temporary || changed) && (
              <Button {...actionProps('temporary')}>保存临时尺寸</Button>
            )}
            <Button type="primary" {...actionProps('simulate')}>
              {selected.temporary && !changed ? '重新测算' : '保存并测算'}
            </Button>
          </>
        )}
      </div>
    </Modal>
  );
}
