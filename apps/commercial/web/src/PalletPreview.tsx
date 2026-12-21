import { useEffect, useRef, useState } from 'react';
import Scene from '@alds/packing';
import { materialColors } from '@alds/packing/colors';
import type { Vec } from '@alds/packing/model';
import source from './examples/pallets.json';

function vector(values: number[]): Vec {
  if (values.length !== 3 || !values.every(Number.isFinite)) throw new Error('场景坐标无效');
  return [values[0], values[1], values[2]];
}
const placements = source.placements.map((p) => ({
  ...p,
  position_mm: vector(p.position_mm),
  oriented_size_mm: vector(p.oriented_size_mm),
}));
const bin = { inner_size_mm: vector(source.inner_size_mm), placements, metrics: {} };
const colors = materialColors(placements.map((p) => p.group));

export default function PalletPreview({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, pick] = useState('');
  const [view, setView] = useState('等轴');
  const pallet = placements.find((p) => p.instance_id === selected);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog ref={dialog} onCancel={onClose} aria-label="托盘装车示例" className="truck">
      <div className="mc-head">
        <div>
          <h1>托盘装车示例</h1>
          <p>
            车厢净尺寸 {bin.inner_size_mm.join(' × ')} mm · {placements.length} 托 · 单层装载
          </p>
        </div>
        <button className="plain" aria-label="关闭" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="truck-stage">
        <Scene
          bin={bin}
          colors={colors}
          step={placements.length}
          selected={selected}
          pick={pick}
          playing={false}
          duration={500}
          walls={true}
          cog={false}
          highlight=""
          isolate={false}
          layer=""
          cut={100}
          view={view}
        />
      </div>
      <div className="truck-controls">
        <select aria-label="选择托盘" value={selected} onChange={(e) => pick(e.target.value)}>
          <option value="">全部托盘</option>
          {placements.map((p) => (
            <option value={p.instance_id} key={p.instance_id}>
              {p.instance_id} · 订单 {p.group}
            </option>
          ))}
        </select>
        {['等轴', '俯视', '侧视'].map((v) => (
          <button
            key={v}
            aria-pressed={view === v}
            className={view === v ? 'primary' : 'plain'}
            onClick={() => setView(v)}
          >
            {v}
          </button>
        ))}
      </div>
      <p role="status">
        {pallet ? (
          <>
            订单 {pallet.group} · {pallet.instance_id} · {pallet.weight_g / 1000} kg · 含托尺寸{' '}
            {pallet.oriented_size_mm.join(' × ')} mm · 坐标 ({pallet.position_mm.join(', ')}) mm
          </>
        ) : (
          '颜色区分订单。选择托盘查看含托尺寸、重量和坐标。'
        )}
      </p>
    </dialog>
  );
}
