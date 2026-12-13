import type { SimulationParameters } from '@/services/api';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

type WorkbenchState = {
  sample?: boolean;
  setDispatch: (origin: string, suppliers: string[]) => void;
  simulationId: string | null;
  suppliers: string[];
  origin: string;
  alpha: string;
  strategy: SimulationParameters['strategy'];
  setSimulation: (
    id: string,
    suppliers: string[],
    origin: string,
    alpha: string,
    strategy: SimulationParameters['strategy'],
  ) => void;
  reset: () => void;
};

export const useWorkbenchStore = create<WorkbenchState>()(
  persist(
    (set) => ({
      setDispatch: (origin, suppliers) => set({ origin, suppliers }),
      simulationId: null,
      suppliers: [],
      origin: '苏州',
      alpha: '0.80',
      strategy: 'boxes',
      setSimulation: (id, suppliers, origin, alpha, strategy) =>
        set({ simulationId: id, suppliers, origin, alpha, strategy }),
      reset: () =>
        set({
          simulationId: null,
          suppliers: [],
          origin: '苏州',
          alpha: '0.80',
          strategy: 'boxes',
        }),
    }),
    {
      name: 'alds-workbench',
      storage: createJSONStorage(() => sessionStorage),
    },
  ),
);
