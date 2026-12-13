import { createBrowserRouter, Navigate } from 'react-router-dom';
import { WorkbenchLayout } from '@/app/layouts/WorkbenchLayout';
import { DataPreparationPage } from '@/pages/DataPreparationPage';

export const router = createBrowserRouter([
  {
    path: '/',
    element: <WorkbenchLayout />,
    children: [
      { index: true, element: <Navigate to="/data-preparation" replace /> },
      {
        path: 'master-data',
        lazy: async () => ({ Component: (await import('@/pages/MasterDataPage')).MasterDataPage }),
      },
      { path: 'data-preparation', element: <DataPreparationPage /> },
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
]);
