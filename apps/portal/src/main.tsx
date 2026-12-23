import { createRoot } from 'react-dom/client';
import { PortalPage } from './PortalPage';

import { PortalSession } from './PortalSession';
createRoot(document.getElementById('root')!).render(
  import.meta.env.VITE_ALDS_SERVER === '1' ? <PortalSession /> : <PortalPage />,
);
