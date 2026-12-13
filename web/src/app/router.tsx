import { MasterDataPage } from '@/pages/MasterDataPage';
import { createBrowserRouter, Navigate } from 'react-router-dom';
import { WorkbenchLayout } from '@/app/layouts/WorkbenchLayout';
import { DataPreparationPage } from '@/pages/DataPreparationPage';
import { SimulationResultsPage } from '@/pages/SimulationResultsPage';
import { SimulationSettingsPage } from '@/pages/SimulationSettingsPage';

export const router = createBrowserRouter([
  {
    path: '/',
    element: <WorkbenchLayout />,
    children: [
      { index: true, element: <Navigate to="/data-preparation" replace /> },
      { path: 'master-data', element: <MasterDataPage /> },
      { path: 'data-preparation', element: <DataPreparationPage /> },
      { path: 'order-verification', element: <SimulationSettingsPage /> },
      { path: 'simulation-settings', element: <Navigate to="/order-verification" replace /> },
      { path: 'simulation-results', element: <SimulationResultsPage /> },
      { path: 'validation-export', element: <Navigate to="/simulation-results" replace /> },
      { path: '*', element: <Navigate to="/data-preparation" replace /> },
    ],
  },
]);
