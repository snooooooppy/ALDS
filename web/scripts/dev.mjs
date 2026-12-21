import { createServer, loadEnv } from 'vite';

const env = loadEnv('development', process.cwd(), 'ALDS_');
const proxy = {
  '/commercial/api': {
    target: 'http://127.0.0.1:18766',
    rewrite: (path) => path.replace(/^\/commercial/, ''),
  },
  '/api': { target: 'http://127.0.0.1:' + (env.ALDS_PORT || 18765), changeOrigin: true },
};
for (const [app, port] of [
  ['clinical', 5174],
  ['commercial', 5175],
]) {
  const server = await createServer({
    root: 'apps/' + app + '/web',
    server: { host: '127.0.0.1', port, strictPort: true, hmr: { clientPort: 5173 } },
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
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
});
await portal.listen();
portal.printUrls();
