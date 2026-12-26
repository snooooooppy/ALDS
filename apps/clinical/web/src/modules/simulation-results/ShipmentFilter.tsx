export type ShipmentScope = 'all' | 'selected' | 'excluded';

type Props = {
  locked: boolean;
  value: ShipmentScope;
  count: number;
  selected: number;
  onChange: (scope: ShipmentScope) => void;
};

export function ShipmentFilter({ locked, value, count, selected, onChange }: Props) {
  const options = [
    ['all', '全部', count],
    ['selected', locked ? '已发运' : '已勾选', selected],
    ['excluded', locked ? '未发运' : '未勾选', count - selected],
  ] as const;
  const label = locked ? '发运结果' : '勾选范围';
  return (
    <div>
      {label}
      <div className="shipment-scope" role="radiogroup" aria-label={label}>
        {options.map(([key, name, total]) => (
          <label key={key}>
            <input
              type="radio"
              name="shipment-scope"
              value={key}
              checked={value === key}
              tabIndex={value === key ? 0 : undefined}
              onChange={() => onChange(key)}
            />
            {name} {total}
          </label>
        ))}
      </div>
    </div>
  );
}
