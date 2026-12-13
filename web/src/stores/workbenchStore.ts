import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

type WorkbenchState = {
  simulationId: string | null;
  suppliers: string[];
  origin: string;
  alpha: string;
  pendingOrders: string[];
  setSimulation: (id: string, suppliers: string[], origin: string, alpha: string) => void;
  setPending: (orderId: string, pending: boolean) => void;
  clearAllPending: () => void;
  reset: () => void;
};

export const useWorkbenchStore = create<WorkbenchState>()(
  persist(
    (set) => ({
      simulationId: null,
      suppliers: [],
      origin: '苏州',
      alpha: '0.80',
      pendingOrders: [],
      setSimulation: (id, suppliers, origin, alpha) =>
        set({ simulationId: id, suppliers, origin, alpha, pendingOrders: [] }),
      setPending: (orderId, pending) =>
        set((state) => ({
          pendingOrders: pending
            ? Array.from(new Set([...state.pendingOrders, orderId]))
            : state.pendingOrders.filter((id) => id !== orderId),
        })),
      clearAllPending: () => set({ pendingOrders: [] }),
      reset: () =>
        set({
          simulationId: null,
          suppliers: [],
          origin: '苏州',
          alpha: '0.80',
          pendingOrders: [],
        }),
    }),
    {
      name: 'alds-workbench',
      storage: createJSONStorage(() => sessionStorage),
    },
  ),
);
