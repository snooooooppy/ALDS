import { useState } from 'react';
import type { Shipment } from '@/services/api';
import { request, API_PREFIX, selectBatch } from '@/services/httpClient';
import { useToast } from '@/shared/hooks/useToast';

export function RelatedBatches({ batch, later }: { batch: Shipment; later?: () => void }) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  if (!batch.report_id || !batch.remaining) return null;
  async function create() {
    setBusy(true);
    try {
      const data = await request<{ batch_id: string }>(
        API_PREFIX + '/reports/' + batch.simulation_id + '/batches/remaining',
        { method: 'POST' },
      );
      selectBatch(data.batch_id);
    } catch (error) {
      showToast(error instanceof Error ? error.message : '创建批次失败', 'error');
      setBusy(false);
    }
  }
  return (
    <div className="prep-downloads">
      {batch.remaining > 0 && (
        <button type="button" className="plain" disabled={busy} onClick={() => void create()}>
          继续处理剩余 {batch.remaining} 票
        </button>
      )}
      {batch.remaining > 0 && later && (
        <button type="button" className="plain" disabled={busy} onClick={later}>
          稍后处理
        </button>
      )}
    </div>
  );
}
