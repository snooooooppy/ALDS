// The local launcher serves the portal and clinical app. Streamlit runs separately.
import { cpSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const output = root + 'web/dist';
rmSync(output, { recursive: true, force: true });
cpSync(root + 'apps/portal/dist', output, { recursive: true });
cpSync(root + 'apps/clinical/web/dist', output + '/clinical', { recursive: true });
