import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

type WorkbenchState = {
  sample?: boolean;
  setDispatch: (origin: string, suppliers: string[]) => void;
  simulationId: string | null;
  suppliers: string[];
  origin: string;
  setSimulation: (id: string, suppliers: string[], origin: string) => void;
  reset: () => void;
};

export const useWorkbenchStore = create<WorkbenchState>()(
  persist(
    (set) => ({
      setDispatch: (origin, suppliers) => set({ origin, suppliers }),
      simulationId: null,
      suppliers: [],
      origin: '苏州',
      setSimulation: (id, suppliers, origin) => set({ simulationId: id, suppliers, origin }),
      reset: () =>
        set({
          simulationId: null,
          suppliers: [],
          origin: '苏州',
        }),
    }),
    {
      name: 'alds-workbench',
      storage: createJSONStorage(() => sessionStorage),
    },
  ),
);
