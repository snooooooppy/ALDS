import { rotations, type RuleDraft } from './packingRules';
export function PackingRulesForm({
  value,
  change,
  saps,
  suppliers,
  zones,
  busy,
}: {
  value: RuleDraft;
  change: (v: RuleDraft) => void;
  saps: string[];
  suppliers: string[];
  zones: string[];
  busy: boolean;
}) {
  const { products, boxes } = value;
  return (
    <fieldset disabled={busy} className="packing-rules">
      <p>仅对本次测算生效。单重和载荷以克计，预留和偏移以毫米计。空白使用默认值。</p>
      <datalist id="order-saps">
        {saps.map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
      {products.map((r, i) => {
        const patch = (part: Partial<typeof r>) =>
          change({ ...value, products: products.map((a, j) => (i === j ? { ...a, ...part } : a)) });
        return (
          <div key={i} className="rule-row">
            <label>
              药品 SAP
              <input
                list="order-saps"
                value={r.sap}
                onChange={(e) => patch({ sap: e.target.value })}
              />
            </label>
            <label>
              单重 (g)
              <input
                inputMode="numeric"
                value={r.weight}
                onChange={(e) => patch({ weight: e.target.value })}
              />
            </label>
            <label>
              上方载荷 (g)
              <input
                inputMode="numeric"
                value={r.above}
                onChange={(e) => patch({ above: e.target.value })}
              />
            </label>
            <label>
              最大层位
              <input
                inputMode="numeric"
                value={r.layers}
                onChange={(e) => patch({ layers: e.target.value })}
              />
            </label>
            <button
              className="plain"
              onClick={() => change({ ...value, products: products.filter((_, j) => j !== i) })}
            >
              移除产品规则
            </button>
            <div className="directions">
              允许方向{' '}
              {rotations.map((d) => (
                <label key={d}>
                  <input
                    type="checkbox"
                    checked={r.directions.includes(d)}
                    onChange={(e) =>
                      patch({
                        directions: e.target.checked
                          ? [...r.directions, d]
                          : r.directions.filter((x) => x !== d),
                      })
                    }
                  />
                  {d}
                </label>
              ))}
            </div>
          </div>
        );
      })}
      {boxes.map((r, i) => {
        const patch = (part: Partial<typeof r>) =>
          change({ ...value, boxes: boxes.map((a, j) => (i === j ? { ...a, ...part } : a)) });
        return (
          <div key={i} className="rule-row">
            <label>
              承运商
              <select value={r.supplier} onChange={(e) => patch({ supplier: e.target.value })}>
                {suppliers.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label>
              箱型编码
              <input value={r.box} onChange={(e) => patch({ box: e.target.value })} />
            </label>
            <label>
              运输温区
              <select value={r.zone} onChange={(e) => patch({ zone: e.target.value })}>
                {zones.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <label>
              最大载重 (g)
              <input
                inputMode="numeric"
                value={r.payload}
                onChange={(e) => patch({ payload: e.target.value })}
              />
            </label>
            <label>
              顶部预留 (mm)
              <input
                inputMode="numeric"
                value={r.height}
                onChange={(e) => patch({ height: e.target.value })}
              />
            </label>
            <label>
              重心偏移 (mm)
              <input
                inputMode="numeric"
                value={r.offset}
                onChange={(e) => patch({ offset: e.target.value })}
              />
            </label>
            <button
              className="plain"
              onClick={() => change({ ...value, boxes: boxes.filter((_, j) => j !== i) })}
            >
              移除箱型规则
            </button>
          </div>
        );
      })}
      <div className="field-presets">
        <button
          className="portal-btn"
          onClick={() =>
            change({
              ...value,
              products: [
                ...products,
                { sap: '', directions: ['XYZ'], weight: '', above: '', layers: '' },
              ],
            })
          }
        >
          添加产品规则
        </button>
        <button
          className="portal-btn"
          disabled={!suppliers.length || !zones.length}
          onClick={() =>
            change({
              ...value,
              boxes: [
                ...boxes,
                {
                  supplier: suppliers[0],
                  zone: zones[0],
                  box: '',
                  payload: '',
                  height: '',
                  offset: '',
                },
              ],
            })
          }
        >
          添加箱型规则
        </button>
        <button
          className="plain"
          disabled={!products.length && !boxes.length}
          onClick={() => change({ products: [], boxes: [] })}
        >
          恢复默认规则
        </button>
      </div>
    </fieldset>
  );
}
