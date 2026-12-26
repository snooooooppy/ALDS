import { account, selection } from '@/services/httpClient';
import { adoptLegacyKey, storageKey } from '@alds/workbench/storage';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

type WorkbenchState = {
  sample?: boolean;
  original?: Pick<WorkbenchState, 'origin' | 'suppliers' | 'simulationId' | 'shipmentDraft'>;
  enterDemo: () => void;
  exitDemo: () => void;
  setDispatch: (origin: string, suppliers: string[]) => void;
  simulationId: string | null;
  // Source positions are immutable within a simulation. Do not store order details.
  shipmentDraft?: { simulationId: string; positions: number[] };
  setShipmentDraft: (simulationId: string, positions?: number[]) => void;
  suppliers: string[];
  origin: string;
  setSimulation: (id: string, suppliers: string[], origin: string) => void;
  reset: () => void;
};

function workbenchKey(batch: string) {
  return storageKey('clinical', 'workbench' + (account.id ? '.' + account.id + '.' + batch : ''));
}
const sessionKey = workbenchKey(selection.batch);

// Carry only explicit dispatch choices across the new-batch page load.
export function seedDispatch(batch: string, origin: string, suppliers: string[]) {
  if (!account.id) return;
  const key = workbenchKey(batch);
  if (sessionStorage.getItem(key) === null)
    sessionStorage.setItem(key, JSON.stringify({ state: { origin, suppliers }, version: 0 }));
}

export const useWorkbenchStore = create<WorkbenchState>()(
  persist(
    (set) => ({
      setDispatch: (origin, suppliers) => set({ origin, suppliers }),
      enterDemo: () =>
        set((s) => ({
          original: s.sample
            ? s.original
            : {
                origin: s.origin,
                suppliers: s.suppliers,
                simulationId: s.simulationId,
                shipmentDraft: s.shipmentDraft,
              },
          sample: true,
          simulationId: null,
          shipmentDraft: undefined,
          origin: '苏州',
          suppliers: [],
        })),
      exitDemo: () => set((s) => ({ ...s.original, sample: false, original: undefined })),
      simulationId: null,
      suppliers: [],
      origin: '苏州',
      setSimulation: (id, suppliers, origin) =>
        set((state) => ({
          simulationId: id,
          suppliers,
          origin,
          shipmentDraft: state.shipmentDraft?.simulationId === id ? state.shipmentDraft : undefined,
        })),
      setShipmentDraft: (simulationId, positions) =>
        set({ shipmentDraft: positions ? { simulationId, positions } : undefined }),
      reset: () =>
        set({
          simulationId: null,
          shipmentDraft: undefined,
          suppliers: [],
          origin: '苏州',
        }),
    }),
    {
      name: sessionKey,
      storage: createJSONStorage(() => {
        if (!account.id) adoptLegacyKey(sessionStorage, sessionKey, 'alds-workbench');
        return sessionStorage;
      }),
    },
  ),
);

if (account.id) {
  const key = 'alds:clinical:batch.' + account.id + '.result';
  const id = sessionStorage.getItem(key);
  if (id) {
    sessionStorage.removeItem(key);
    useWorkbenchStore.setState({ simulationId: id, shipmentDraft: undefined });
  }
}
