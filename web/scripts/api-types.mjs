import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import openapiTS, { astToString } from 'openapi-typescript';

const check = process.argv.includes('--check');
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));
execFileSync('uv', ['run', 'python', 'scripts/export_openapi.py', ...(check ? ['--check'] : [])], {
  cwd: repoRoot,
  stdio: 'inherit',
});

for (const app of ['clinical', 'commercial']) {
  const dir = join(repoRoot, 'apps', app, 'web/src/services/generated');
  const typesPath = join(dir, 'api-types.ts');
  const schema = JSON.parse(readFileSync(join(dir, 'openapi.json'), 'utf8'));
  const generated = astToString(await openapiTS(schema));
  if (check) {
    if (readFileSync(typesPath, 'utf8') !== generated) {
      throw new Error(app + ' API 类型与 OpenAPI 不一致，请运行 npm run api:types');
    }
    console.log(app + ' API 类型无漂移。');
  } else {
    writeFileSync(typesPath, generated);
  }
}
