import type { BoxOption } from '@/modules/datasets/center';
import { Form, Button, Checkbox, AutoComplete, InputNumber, Select } from 'antd';
import { defaultRotations, rotations } from './packingRules';
const options = (items: string[]) => items.map((value) => ({ value, label: value }));
function numeric(i: number, key: string, label: string, min = 0) {
  return (
    <Form.Item
      name={[i, key]}
      label={label}
      normalize={(v) => v ?? ''}
      rules={[
        {
          validator: (_, v) =>
            !v || (Number.isSafeInteger(Number(v)) && Number(v) >= min)
              ? Promise.resolve()
              : Promise.reject(new Error('请输入不小于 ' + min + ' 的整数')),
        },
      ]}
    >
      <InputNumber stringMode changeOnBlur={false} style={{ width: '100%' }} />
    </Form.Item>
  );
}
export function PackingRulesForm({
  boxOptions,
  changed,
  saps,
  suppliers,
  zones,
}: {
  boxOptions: BoxOption[];
  changed: () => void;
  saps: string[];
  suppliers: string[];
  zones: string[];
}) {
  const form = Form.useFormInstance();
  return (
    <div className="body">
      <p>保存后对所有新测算生效。最大层位按产品设置，留空时不额外限制层数。</p>
      <p>默认允许水平摆放（XYZ、YXZ）和侧放（XZY、ZXY）。仅在允许竖放时勾选 YZX、ZYX。</p>
      <Form.List name="products">
        {(fields, { add, remove }) => (
          <>
            {fields.map(({ key, name: i }) => (
              <div key={key} className="rule-row">
                <Form.Item
                  name={[i, 'sap']}
                  label="药品 SAP"
                  rules={[{ required: true, message: '请选择药品' }]}
                >
                  <Select showSearch options={options(saps)} />
                </Form.Item>
                {numeric(i, 'weight', '单重 (g)', 1)}
                {numeric(i, 'above', '上方载荷 (g)')}
                {numeric(i, 'layers', '最大层位', 1)}
                <Button type="link" danger onClick={() => remove(i)}>
                  移除产品规则
                </Button>
                <Form.Item
                  className="directions"
                  name={[i, 'directions']}
                  label="允许方向"
                  rules={[
                    { required: true, type: 'array', min: 1, message: '请至少选择一个允许方向' },
                  ]}
                >
                  <Checkbox.Group options={[...rotations]} />
                </Form.Item>
              </div>
            ))}
            <Button
              onClick={() =>
                add({
                  sap: undefined,
                  directions: [...defaultRotations],
                  weight: '',
                  above: '',
                  layers: '',
                })
              }
            >
              添加产品规则
            </Button>
          </>
        )}
      </Form.List>
      <Form.List name="boxes">
        {(fields, { add, remove }) => (
          <>
            {fields.map(({ key, name: i }) => (
              <div key={key} className="rule-row">
                <Form.Item
                  name={[i, 'supplier']}
                  label="承运商"
                  rules={[{ required: true, message: '请选择承运商' }]}
                >
                  <Select options={options(suppliers)} />
                </Form.Item>
                <Form.Item
                  name={[i, 'box']}
                  label="箱型编码"
                  rules={[{ required: true, whitespace: true, message: '请输入箱型编码' }]}
                >
                  <AutoComplete
                    options={options([...new Set(boxOptions.map((o) => o.box))])}
                    placeholder="选择或输入编码"
                  />
                </Form.Item>
                <Form.Item
                  name={[i, 'zone']}
                  label="运输温区"
                  rules={[{ required: true, message: '请选择温区' }]}
                >
                  <Select options={options(zones)} />
                </Form.Item>
                {numeric(i, 'payload', '最大载重 (g)', 1)}
                {numeric(i, 'height', '顶部预留 (mm)')}
                {numeric(i, 'offset', '重心偏移 (mm)')}
                <Button type="link" danger onClick={() => remove(i)}>
                  移除箱型规则
                </Button>
              </div>
            ))}
            <Button
              disabled={!suppliers.length || !zones.length}
              onClick={() =>
                add({
                  supplier: suppliers[0],
                  zone: zones[0],
                  box: '',
                  payload: '',
                  height: '',
                  offset: '',
                })
              }
            >
              添加箱型规则
            </Button>
          </>
        )}
      </Form.List>
      <Button
        type="link"
        onClick={() => {
          form.setFieldsValue({ products: [], boxes: [] });
          changed();
        }}
      >
        恢复默认规则
      </Button>
    </div>
  );
}
