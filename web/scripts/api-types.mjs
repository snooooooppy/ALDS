import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import openapiTS, { astToString } from 'openapi-typescript';

const check = process.argv.includes('--check');
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));
const schemaPath = fileURLToPath(
  new URL('../src/services/generated/openapi.json', import.meta.url),
);
const typesPath = fileURLToPath(new URL('../src/services/generated/api-types.ts', import.meta.url));

execFileSync('uv', ['run', 'python', 'scripts/export_openapi.py'], {
  cwd: repoRoot,
  stdio: 'inherit',
});

const schema = JSON.parse(readFileSync(schemaPath, 'utf8'));
const generated = astToString(await openapiTS(schema));

if (check) {
  const current = readFileSync(typesPath, 'utf8');
  if (current !== generated) {
    console.error('api-types.ts 与 OpenAPI 不一致，请运行 npm run api:types 并提交。');
    process.exit(1);
  }
  console.log('API 类型无漂移。');
} else {
  mkdirSync(dirname(typesPath), { recursive: true });
  writeFileSync(typesPath, generated);
  console.log(`api-types: ${typesPath}`);
}
