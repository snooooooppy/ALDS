import { account, selection } from '@/services/httpClient';
import { adoptLegacyKey, storageKey } from '@alds/workbench/storage';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

type WorkbenchState = {
  sample?: boolean;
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

const sessionKey = storageKey(
  'clinical',
  'workbench' + (account.id ? '.' + account.id + '.' + selection.batch : ''),
);

export const useWorkbenchStore = create<WorkbenchState>()(
  persist(
    (set) => ({
      setDispatch: (origin, suppliers) => set({ origin, suppliers }),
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
