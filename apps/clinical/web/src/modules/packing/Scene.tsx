import { useMemo } from 'react';
import Scene from '@alds/packing';
import type { Props } from '@alds/packing/model';
import { LoadingState } from '@/shared/components/AsyncState';
import { toScene, type Bin } from './sceneModel';
export type { Bin };
export default function ClinicalScene({
  bin,
  sku,
  ...props
}: Omit<Props, 'bin' | 'highlight'> & { bin: Bin; sku: string }) {
  const container = useMemo(() => toScene(bin), [bin]);
  return (
    <Scene
      {...props}
      bin={container}
      highlight={sku}
      loading={<LoadingState label="正在加载三维视图…" />}
    />
  );
}
