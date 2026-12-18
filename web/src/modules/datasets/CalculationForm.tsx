import { Checkbox, Form, Select, InputNumber, type FormInstance } from 'antd';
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
  const compareMultiBox =
    Form.useWatch('compare_multi_box_cost', form) ?? initial.compare_multi_box_cost;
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
        <Form.Item name="mode" label="预览与校验方式">
          <Select
            options={[
              { value: 'preview_3d', label: '三维预览 · 按需查看布局' },
              { value: 'shadow_3d', label: '三维检查 · 记录各方案的校验状态' },
              { value: 'enforce_3d', label: '三维强校验 · 正式发运推荐' },
              { value: 'scalar', label: '标量模式 · 关闭三维预览' },
            ]}
          />
        </Form.Item>
      </div>
      <div>
        <Form.Item
          name="compare_multi_box_cost"
          valuePropName="checked"
          hidden={strategy !== 'cost'}
          style={{ marginBottom: 0 }}
        >
          <Checkbox>允许多箱比价</Checkbox>
        </Form.Item>
        <p className="hint">
          {strategy === 'cost' && compareMultiBox
            ? strategies.cost.multiBoxHint
            : strategies[strategy].hint}
        </p>
        <p className="hint">
          所有模式均由 Packvium 按三维规则自动选箱。
          {mode === 'enforce_3d'
            ? '人工调整和提交也须通过三维校验。'
            : '人工调整的方案即使未通过三维校验也可提交，正式发运建议启用三维强校验。'}
          按供应商、线路、运输温区和箱型匹配报价。α 仅限制可装体积。
        </p>
        <p className="hint">
          正式选箱和预览默认直立摆放，同款包装（相同 SAP）可分别水平转向。
          每个上层包装须由下方一个同款包装完整承托。优先选择堆放较低、柱顶高差小、重心低的摆法。
        </p>
      </div>
      <div>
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
