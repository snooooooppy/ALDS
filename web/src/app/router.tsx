import { MasterDataPage } from '@/pages/MasterDataPage';
import { createBrowserRouter, Navigate } from 'react-router-dom';
import { WorkbenchLayout } from '@/app/layouts/WorkbenchLayout';
import { DataPreparationPage } from '@/pages/DataPreparationPage';
import { SimulationResultsPage } from '@/pages/SimulationResultsPage';
import { SimulationSettingsPage } from '@/pages/SimulationSettingsPage';
import { ValidationExportPage } from '@/pages/ValidationExportPage';

export const router = createBrowserRouter([
  {
    path: '/',
    element: <WorkbenchLayout />,
    children: [
      { index: true, element: <Navigate to="/data-preparation" replace /> },
      { path: 'master-data', element: <MasterDataPage /> },
      { path: 'data-preparation', element: <DataPreparationPage /> },
      { path: 'simulation-settings', element: <SimulationSettingsPage /> },
      { path: 'simulation-results', element: <SimulationResultsPage /> },
      { path: 'validation-export', element: <ValidationExportPage /> },
      { path: '*', element: <Navigate to="/data-preparation" replace /> },
    ],
  },
]);
