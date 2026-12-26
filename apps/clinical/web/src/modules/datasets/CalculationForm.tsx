import { Button, Form, Select, InputNumber, Switch, type FormInstance } from 'antd';
import { PackingRulesForm } from '@/modules/orders/PackingRulesForm';
import type { ImpactSource } from './impact';
import { ImpactPreview } from './DurationImpact';
import { isInterval, type SettingsDraft } from '@/modules/orders/packingRules';
import { Icon } from './CenterGrid';
import { active, type Tables, type BoxOption } from './center';

const blankRule = () => ({ enabled: true, operator: 'gt', hours: '', boxes: [] });
export function CalculationForm({
  form,
  initial,
  data,
  suppliers,
  impact,
  options,
  busy,
  changed,
}: {
  form: FormInstance<SettingsDraft>;
  initial: SettingsDraft;
  data: Tables;
  suppliers: string[];
  impact?: ImpactSource;
  options: BoxOption[];
  busy: boolean;
  changed: () => void;
}) {
  const alpha = Number(Form.useWatch('alpha', form) ?? initial.alpha);
  const mode = Form.useWatch('mode', form) ?? initial.mode;
  const enabled = Form.useWatch('durationEnabled', form) ?? initial.durationEnabled;
  const rows = Form.useWatch('durationRules', form) ?? initial.durationRules ?? [];
  const models = new Map<string, string>();
  for (const { supplier, box } of options) {
    models.set(JSON.stringify([supplier, box]), supplier + ' · ' + box);
  }
  for (const value of initial.durationRules?.flatMap((row) => row.boxes) ?? []) {
    if (!models.has(value))
      models.set(value, (JSON.parse(value) as string[]).join(' · ') + '（已移除）');
  }
  return (
    <Form
      className="mc-calculation"
      form={form}
      layout="vertical"
      disabled={busy}
      initialValues={initial}
      onValuesChange={changed}
    >
      <div className="mc-edit-settings">
        <h2>装箱参数</h2>
        <div className="parameter-fields">
          <Form.Item
            name="alpha"
            extra={
              alpha > 0 && alpha <= 1
                ? '当前可装体积上限为箱型有效容积的 ' + Number((alpha * 100).toFixed(8)) + '%。'
                : undefined
            }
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
            <InputNumber
              stringMode
              step="0.01"
              changeOnBlur={false}
              style={{ width: 230, maxWidth: '100%' }}
              addonAfter="0 < α ≤ 1"
            />
          </Form.Item>
          <Form.Item
            name="mode"
            label="预览与校验方式"
            extra={
              '所有模式都按三维规则自动选箱。' +
              (mode === 'enforce_3d'
                ? '人工调整和提交也须通过三维校验。'
                : '正式发运建议启用三维强校验。')
            }
          >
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
        <div className="mc-duration">
          <div className="mc-duration-head">
            <strong>箱型时效限制</strong>
            <Form.Item name="durationEnabled" valuePropName="checked" noStyle>
              <Switch
                aria-label="箱型时效限制"
                onChange={(checked) => {
                  const rows = form.getFieldsValue().durationRules ?? [];
                  if (checked && !rows.length) form.setFieldValue('durationRules', [blankRule()]);
                  if (!checked)
                    form.setFieldValue(
                      'durationRules',
                      rows.filter((row) => row.hours || row.upper || row.boxes?.length),
                    );
                  changed();
                }}
              />
            </Form.Item>
            <span>{enabled ? '已开启' : '已关闭'}</span>
            <Button
              type="link"
              disabled={!enabled || busy}
              onClick={() => {
                form.setFieldValue('durationRules', [
                  ...(form.getFieldsValue().durationRules ?? []),
                  blankRule(),
                ]);
                changed();
              }}
            >
              ＋ 添加规则
            </Button>
          </div>
          <p className="hint">
            按各供应商的报价线路时效判断，适用于所有温区。
            {!enabled
              ? '当前已关闭，已保存的规则不参与测算。'
              : '命中任一规则，自动装箱和手动调箱均排除对应箱型。'}
          </p>
          <Form.List name="durationRules">
            {(fields, { remove }) => (
              <>
                {fields.map(({ key, name }) => {
                  const title = '规则 ' + (name + 1);
                  return (
                    <div className="mc-condition" key={key}>
                      <div className="mc-rule-index">
                        <Form.Item name={[name, 'enabled']} valuePropName="checked" noStyle>
                          <Switch
                            size="small"
                            disabled={busy || !enabled}
                            aria-label={'启用' + title}
                          />
                        </Form.Item>
                        {title}
                      </div>
                      <Form.Item name={[name, 'operator']}>
                        <Select
                          disabled={busy}
                          aria-label={title + '时效条件'}
                          options={[
                            { value: 'gt', label: '超过 >' },
                            { value: 'ge', label: '不低于 ≥' },
                            { value: 'eq', label: '等于 =' },
                            { value: 'lt', label: '低于 <' },
                            { value: 'le', label: '不超过 ≤' },
                            { value: 'ne', label: '不等于 ≠' },
                            { value: 'between', label: '区间 · 含两端' },
                            { value: 'left_open', label: '区间 · 仅含上限' },
                            { value: 'right_open', label: '区间 · 仅含下限' },
                            { value: 'open', label: '区间 · 不含两端' },
                          ]}
                        />
                      </Form.Item>
                      <div className="mc-hours">
                        <Form.Item
                          name={[name, 'hours']}
                          rules={[
                            {
                              validator: (_, value) =>
                                Number(value) > 0
                                  ? Promise.resolve()
                                  : Promise.reject(new Error('请输入正数')),
                            },
                          ]}
                        >
                          <InputNumber
                            disabled={busy}
                            aria-label={title + '时效小时数'}
                            stringMode
                            controls={false}
                            suffix="小时"
                            placeholder={isInterval(rows[name]?.operator) ? '下限' : '时效'}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                        {isInterval(rows[name]?.operator) && (
                          <>
                            <span>至</span>
                            <Form.Item
                              name={[name, 'upper']}
                              dependencies={[['durationRules', name, 'hours']]}
                              rules={[
                                {
                                  validator: (_, v) =>
                                    Number(v) >
                                    Number(form.getFieldValue(['durationRules', name, 'hours']))
                                      ? Promise.resolve()
                                      : Promise.reject(new Error('须大于下限')),
                                },
                              ]}
                            >
                              <InputNumber
                                stringMode
                                disabled={busy}
                                controls={false}
                                aria-label={title + '上限小时数'}
                                placeholder="上限"
                                suffix="小时"
                                style={{ width: '100%' }}
                              />
                            </Form.Item>
                          </>
                        )}
                      </div>
                      <span>排除</span>
                      <Form.Item
                        name={[name, 'boxes']}
                        rules={[
                          {
                            type: 'array',
                            required: true,
                            min: 1,
                            message: '请至少选择一个受限箱型',
                          },
                        ]}
                      >
                        <Select
                          className="mc-box-picker"
                          mode="multiple"
                          aria-label={title + '受限箱型'}
                          showSearch
                          optionFilterProp="label"
                          placeholder="搜索供应商或箱型，可多选"
                          allowClear
                          disabled={busy}
                          options={Array.from(models, ([value, label]) => ({ value, label }))}
                        />
                      </Form.Item>
                      <Button
                        type="text"
                        disabled={busy}
                        aria-label={'移除' + title}
                        onClick={() => {
                          remove(name);
                          if (fields.length === 1) {
                            form.setFieldValue('durationEnabled', false);
                            changed();
                          }
                        }}
                      >
                        移除
                      </Button>
                    </div>
                  );
                })}
              </>
            )}
          </Form.List>
          {enabled && impact && <ImpactPreview rows={rows} source={impact} />}
        </div>
        <div>
          <details className="adv">
            <summary>
              高级三维规则 <span>按药品、供应商、箱型或温区设置</span>
            </summary>
            <PackingRulesForm
              zones={active(data)}
              boxOptions={options}
              changed={changed}
              suppliers={suppliers}
              saps={[...new Set(data.pv.map((r) => r.sap_code).filter(Boolean))]}
            />
          </details>
        </div>
      </div>
      <aside className="mc-rule-guide">
        <h2>装箱与比价规则</h2>
        <h3>
          <Icon name="quotes" />
          整票成本优先
        </h3>
        <p>
          按温区同时比较单箱和多箱方案。每票由一家供应商承运，在参选供应商中推荐整票有效报价最低的一家。
        </p>
        <h3>
          <Icon name="geo" />
          摆放与堆叠
        </h3>
        <p>
          商品默认可平放或侧放，均可转向。不同 SAP
          可叠放，上下接触面须等大、对齐，并由单件完整承托。
        </p>
        <h3>
          <Icon name="pv" />
          手动调箱
        </h3>
        <p>手动指定的箱数必须全部使用。查看布局时，柱顶高差和重心高度仅供参考。</p>
      </aside>
    </Form>
  );
}
