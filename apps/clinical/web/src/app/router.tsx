import { createBrowserRouter, Navigate } from 'react-router-dom';
import { WorkbenchLayout } from '@/app/layouts/WorkbenchLayout';
import { LoadingState } from '@/shared/components/AsyncState';

export const router = createBrowserRouter(
  [
    {
      path: '/',
      element: <WorkbenchLayout />,
      hydrateFallbackElement: (
        <div className="packing-boot">
          <LoadingState label="正在打开工作台…" />
        </div>
      ),
      children: [
        {
          path: 'history',
          lazy: async () => ({ Component: (await import('@/pages/HistoryPage')).HistoryPage }),
        },
        { index: true, element: <Navigate to="/data-preparation" replace /> },
        {
          path: 'master-data',
          lazy: async () => ({
            Component: (await import('@/pages/MasterDataPage')).MasterDataPage,
          }),
        },
        {
          path: 'data-preparation',
          lazy: async () => ({
            Component: (await import('@/pages/DataPreparationPage')).DataPreparationPage,
          }),
        },
        {
          path: 'order-verification',
          lazy: async () => ({
            Component: (await import('@/pages/SimulationSettingsPage')).SimulationSettingsPage,
          }),
        },
        { path: 'simulation-settings', element: <Navigate to="/order-verification" replace /> },
        {
          path: 'simulation-results',
          lazy: async () => ({
            Component: (await import('@/pages/SimulationResultsPage')).SimulationResultsPage,
          }),
        },
        { path: 'validation-export', element: <Navigate to="/simulation-results" replace /> },
        { path: '*', element: <Navigate to="/data-preparation" replace /> },
      ],
    },
  ],
  { basename: '/clinical' },
);
