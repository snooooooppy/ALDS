// P1 keeps one local launcher. Each workspace also ships its own standalone dist.
import { cpSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const output = root + 'web/dist';
rmSync(output, { recursive: true, force: true });
cpSync(root + 'apps/portal/dist', output, { recursive: true });
for (const app of ['clinical', 'commercial']) {
  cpSync(root + 'apps/' + app + '/web/dist', output + '/' + app, { recursive: true });
}
