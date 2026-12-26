import { Modal } from 'antd';
import { useState } from 'react';
import { warehouse } from '@/config/warehouse';
import { ask } from '@/shared/components/decision';

export function DispatchSettings({
  origin,
  suppliers,
  available,
  origins,
  onApply,
  onClose,
}: {
  origin: string;
  suppliers: string[];
  available: string[];
  origins: string[];
  onApply: (origin: string, suppliers: string[]) => void;
  onClose: () => void;
}) {
  const [city, setCity] = useState(origin);
  const [chosen, setChosen] = useState(() => suppliers.filter((s) => available.includes(s)));
  const dirty =
    city !== origin ||
    suppliers.length !== chosen.length ||
    chosen.some((s) => !suppliers.includes(s));
  return (
    <Modal
      open
      title="修改始发地 / 供应商"
      centered
      okText="应用并重新核对"
      cancelText="返回"
      okButtonProps={{ disabled: !chosen.length || !dirty }}
      onOk={() => onApply(city, chosen)}
      onCancel={async () => {
        if (!dirty || (await ask('放弃尚未应用的发运配置？'))) onClose();
      }}
    >
      <div className="review-settings">
        <label>
          始发仓
          <select className="compact-select" value={city} onChange={(e) => setCity(e.target.value)}>
            {[...new Set(['苏州', '上海', '北京', '广州', ...origins, origin])].map((id) => (
              <option key={id} value={id}>
                {warehouse(id)}
              </option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend>参选供应商 · 至少选择一家</legend>
          {available.map((id) => (
            <label key={id}>
              <input
                type="checkbox"
                checked={chosen.includes(id)}
                onChange={(e) =>
                  setChosen(e.target.checked ? [...chosen, id] : chosen.filter((s) => s !== id))
                }
              />
              {id}
            </label>
          ))}
        </fieldset>
        <p>仅修改本任务。应用后请保存订单，已编辑的商品行及有效临时尺寸将保留。</p>
      </div>
    </Modal>
  );
}
