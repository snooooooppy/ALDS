import { useEffect, useRef } from 'react';
import { CloseOutlined } from '@ant-design/icons';
import { LoadInspector } from './LoadView';
import './preview.css';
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
const bin = { inner_size_mm: vector(source.inner_size_mm), placements };
export default function PalletPreview({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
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
            车厢净尺寸 {bin.inner_size_mm.join(' × ')} mm · {placements.length} 托单层装载
          </p>
        </div>
        <button className="plain" aria-label="关闭" onClick={onClose}>
          <CloseOutlined aria-hidden />
        </button>
      </div>
      <LoadInspector trip={bin} sample />
    </dialog>
  );
}
