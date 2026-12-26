import { ask } from '@/shared/components/decision';
import { ArrowRightOutlined, InfoCircleOutlined } from '@ant-design/icons';
import { Button, Modal, Select } from 'antd';
import { useRef, useState } from 'react';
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

function isValid(value: string) {
  return /^\d+(\.\d{1,2})?$/.test(value) && Number(value) > 0 && Number(value) <= 100000;
}

type Props = {
  source: OrderListResponse;
  initialSap?: string;
  maintain: boolean;
  workspace: string;
  zones: string[];
  onClose: () => void;
  onSaved: (orders: OrderListResponse, message: string, next?: string) => void;
};
type Action = 'temporary' | 'clear' | 'publish' | 'next';

export function DimensionDialog({
  source,
  workspace,
  zones,
  initialSap,
  maintain,
  onClose,
  onSaved,
}: Props) {
  const items = source.dimension_items ?? [];
  const [sap, setSap] = useState(
    initialSap || (items.find((i) => !i.temporary) ?? items[0])?.sap_code,
  );
  const selected = items.find((i) => i.sap_code === sap) ?? items[0];
  const [dims, setDims] = useState(() => form(selected));
  const [name, setName] = useState(selected.name);
  const [temperature, setTemperature] = useState(selected.temperature);
  const [error, setError] = useState('');
  const [validate, setValidate] = useState(false);
  const inputs = useRef<HTMLDivElement>(null);
  const hasNext = items.some((item) => item !== selected && !item.temporary && !item.conflict);
  const invalid = fields.filter(([key]) => !isValid(dims[key]));
  const [pending, setPending] = useState<Action>();
  const busy = !!pending;
  const [publishing, setPublishing] = useState(false);
  const changed = fields.some(([k]) => dims[k] !== form(selected)[k]);
  async function select(item: DimensionItem) {
    if (changed && !(await ask('放弃当前物料未保存的尺寸？'))) return;
    setError('');
    setPublishing(false);
    setValidate(false);
    setSap(item.sap_code);
    setDims(form(item));
    setName(item.name);
    setTemperature(item.temperature);
  }
  async function submit(choice: Action) {
    const action = choice === 'next' ? 'temporary' : choice;
    if (action === 'temporary' && invalid.length) {
      setValidate(true);
      inputs.current
        ?.querySelector<HTMLInputElement>('input[name="' + invalid[0][0] + '"]')
        ?.focus();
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
            : '已应用到本任务的 ' + selected.ticket_count + ' 票订单，未写入主数据';
      const list = saved.dimension_items ?? [];
      const start = list.findIndex((item) => item.sap_code === selected.sap_code) + 1;
      const next =
        choice === 'next'
          ? [...list.slice(start), ...list.slice(0, start)].find(
              (item) => !item.temporary && !item.conflict,
            )
          : undefined;
      onSaved(saved, message, next?.sap_code);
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
      width={610}
      centered
      footer={null}
      mask={{ closable: false }}
      closable={!busy}
      onCancel={async () => {
        if (!busy && (!changed || (await ask('放弃未保存的尺寸？')))) onClose();
      }}
    >
      <section>
        <div className="size-position">
          <strong>补录物料</strong>
          <span>
            第 {items.indexOf(selected) + 1} 项，共 {items.length} 个物料
          </span>
        </div>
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
          <span title={selected.line_numbers.join('、')}>
            原订单行 {selected.line_numbers.slice(0, 12).join('、')}
            {selected.line_numbers.length > 12 ? '…' : ''}
          </span>
          <span>最小包装单位 {selected.unit || '未填写'}</span>
          <span>
            涉及 {selected.ticket_count} 票 · {selected.line_numbers.length} 行
          </span>
        </div>
        {selected.conflict ? (
          <p role="alert">包装单位缺失或不一致，请先在订单明细中统一单位。</p>
        ) : (
          <>
            <div className="size-inputs" ref={inputs}>
              {fields.map(([key, label]) => (
                <label key={key}>
                  {label}
                  <span className="size-measure">
                    <input
                      name={key}
                      aria-invalid={validate && !isValid(dims[key])}
                      aria-describedby={
                        validate && !isValid(dims[key]) ? 'dimension-error' : undefined
                      }
                      aria-label={'包装' + label + '（mm）'}
                      inputMode="decimal"
                      maxLength={20}
                      value={dims[key]}
                      disabled={busy || publishing}
                      placeholder={'填写' + label + '度'}
                      onChange={(e) => {
                        setDims({ ...dims, [key]: e.target.value.trim() });
                        setError('');
                      }}
                    />
                    <span aria-hidden>mm</span>
                  </span>
                </label>
              ))}
            </div>
            {validate && invalid.length > 0 && (
              <p role="alert" id="dimension-error">
                请填写大于 0 且不超过 100000 毫米的长、宽、高，最多保留两位小数。
              </p>
            )}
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
                <InfoCircleOutlined aria-hidden />
                <span>
                  仅用于当前任务中物料和包装单位相同的订单行。
                  {maintain && (
                    <>
                      <br />
                      保存临时尺寸后，如需写入产品主数据，请另行确认。
                    </>
                  )}
                </span>
              </p>
            )}
          </>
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
                {maintain && (
                  <Button disabled={busy || changed} onClick={() => setPublishing(true)}>
                    写入产品主数据
                  </Button>
                )}
              </>
            )}
            {(!selected.temporary || changed) && (
              <Button type={hasNext ? 'default' : 'primary'} {...actionProps('temporary')}>
                保存临时尺寸
              </Button>
            )}
            {hasNext && (
              <Button type="primary" {...actionProps('next')}>
                保存并补录下一项 <ArrowRightOutlined aria-hidden />
              </Button>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
