import { createBrowserRouter, Navigate } from 'react-router-dom';
import { WorkbenchLayout } from '@/app/layouts/WorkbenchLayout';
import { PortalPage } from '@/pages/portal/PortalPage';
import { LoadingState } from '@/shared/components/AsyncState';

const clinical =
  import.meta.env.BASE_URL === '/clinical/' && window.location.pathname.startsWith('/clinical/');
const preparation = async () => ({
  Component: (await import('@/pages/DataPreparationPage')).DataPreparationPage,
});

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
        clinical ? { index: true, lazy: preparation } : { index: true, element: <PortalPage /> },
        {
          path: 'master-data',
          lazy: async () => ({
            Component: (await import('@/pages/MasterDataPage')).MasterDataPage,
          }),
        },
        {
          path: 'data-preparation',
          lazy: preparation,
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
  { basename: clinical ? '/clinical' : '/' },
);
