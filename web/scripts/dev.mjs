import { createServer, loadEnv } from 'vite';

const env = loadEnv('development', process.cwd(), 'ALDS_');
const portalPort = Number(env.ALDS_VITE_PORT || 5173);
if (!Number.isInteger(portalPort) || portalPort < 1 || portalPort > 65533) {
  throw new Error('ALDS_VITE_PORT 须为 1 到 65533 的整数，后两个端口供临床和商业化前端使用');
}
const proxy = {
  '/commercial/api': {
    target: 'http://127.0.0.1:18766',
    rewrite: (path) => path.replace(/^\/commercial/, ''),
  },
  '/api': { target: 'http://127.0.0.1:' + (env.ALDS_PORT || 18765), changeOrigin: true },
};
for (const [app, port] of [
  ['clinical', portalPort + 1],
  ['commercial', portalPort + 2],
]) {
  const server = await createServer({
    root: 'apps/' + app + '/web',
    server: { host: '127.0.0.1', port, strictPort: true, hmr: { clientPort: portalPort } },
  });
  await server.listen();
  proxy['/' + app] = { target: 'http://127.0.0.1:' + port, ws: true };
}
const legacy = new Set([
  '/master-data',
  '/data-preparation',
  '/order-verification',
  '/simulation-settings',
  '/simulation-results',
  '/validation-export',
]);
const portal = await createServer({
  plugins: [
    {
      name: 'clinical-bookmarks',
      configureServer(server) {
        server.middlewares.use((req, res, next) => {
          if (!legacy.has(req.url?.split('?')[0])) return next();
          res.writeHead(307, { Location: '/clinical' + req.url }).end();
        });
      },
    },
  ],
  root: 'apps/portal',
  server: { host: '127.0.0.1', port: portalPort, strictPort: true, proxy },
});
await portal.listen();
portal.printUrls();
