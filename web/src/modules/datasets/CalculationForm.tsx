import { Form, Select, InputNumber, type FormInstance } from 'antd';
import type { CalculationSettings } from '@/services/api';
import { PackingRulesForm } from '@/modules/orders/PackingRulesForm';
import type { SettingsDraft } from '@/modules/orders/packingRules';
import { strategies } from '@/modules/simulation-results/strategies';
import { active, type Tables, type BoxOption } from './center';

export function CalculationForm({
  form,
  initial,
  data,
  suppliers,
  options,
  busy,
  changed,
}: {
  form: FormInstance<SettingsDraft>;
  initial: SettingsDraft;
  data: Tables;
  suppliers: string[];
  options: BoxOption[];
  busy: boolean;
  changed: () => void;
}) {
  const mode = Form.useWatch('mode', form) ?? initial.mode;
  const strategy: CalculationSettings['strategy'] =
    Form.useWatch('strategy', form) ?? initial.strategy;
  return (
    <Form
      className="mc-calculation"
      form={form}
      layout="vertical"
      disabled={busy}
      initialValues={initial}
      onValuesChange={changed}
    >
      <div className="parameter-fields">
        <Form.Item
          name="alpha"
          label="容积折减系数 α"
          rules={[
            {
              validator: (_, v) =>
                Number(v) > 0 && Number(v) <= 1
                  ? Promise.resolve()
                  : Promise.reject(new Error('请填写大于 0 且不超过 1 的系数')),
            },
          ]}
        >
          <InputNumber stringMode step="0.01" changeOnBlur={false} style={{ width: '100%' }} />
        </Form.Item>
        <Form.Item name="strategy" label="推荐策略">
          <Select
            options={Object.entries(strategies).map(([value, item]) => ({
              value,
              label: item.name,
            }))}
          />
        </Form.Item>
        <Form.Item name="mode" label="装箱计算方式">
          <Select
            options={[
              { value: 'preview_3d', label: '三维预览 · 按需计算，不改变推荐' },
              { value: 'shadow_3d', label: '双引擎对照 · 全部方案自动检查' },
              { value: 'enforce_3d', label: '三维强校验 · 正式发运推荐' },
              { value: 'scalar', label: '标量模式 · 容积与单品数量校验' },
            ]}
          />
        </Form.Item>
      </div>
      <div>
        <p className="hint">{strategies[strategy].hint}</p>
        <p className="hint">
          {mode === 'enforce_3d'
            ? '仅推荐通过三维校验的方案。'
            : '此模式允许未通过三维校验的方案，正式发运建议切换到三维强校验。'}
          运费按箱型计价容积匹配报价闭区间。α
          仅限制可装体积。正式选箱和预览默认允许六种朝向，均要求完整底面支撑。需保持直立时，请在产品规则中仅勾选
          XYZ 和 YXZ。
        </p>
      </div>
      <div>
        {mode === 'scalar' && (
          <p className="hint">标量模式下保留三维规则，切换至三维模式后使用。</p>
        )}
        <details className="adv">
          <summary>高级三维规则（可选）</summary>
          <PackingRulesForm
            zones={active(data)}
            boxOptions={options}
            changed={changed}
            suppliers={suppliers}
            saps={[...new Set(data.pv.map((r) => r.sap_code).filter(Boolean))]}
          />
        </details>
      </div>
    </Form>
  );
}
