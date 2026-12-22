import { createServer, loadEnv } from 'vite';

const env = loadEnv('development', process.cwd(), 'ALDS_');
const port = Number(env.ALDS_VITE_PORT || 5183);
if (!Number.isInteger(port) || port < 1 || port > 65534) {
  throw new Error('ALDS_VITE_PORT 须为 1 到 65534 的整数，下一端口供临床前端使用');
}
const clinical = await createServer({
  root: 'apps/clinical/web',
  server: { host: '127.0.0.1', port: port + 1, strictPort: true, hmr: { clientPort: port } },
});
await clinical.listen();
// The launcher checks Streamlit readiness and redirects the browser to its local port.
const backend = { target: 'http://127.0.0.1:' + (env.ALDS_PORT || 18765), changeOrigin: true };
const proxy = {
  '/api': backend,
  '/commercial/': backend,
  '/clinical': { target: 'http://127.0.0.1:' + (port + 1), ws: true },
};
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
  server: { host: '127.0.0.1', port, strictPort: true, proxy },
});
await portal.listen();
portal.printUrls();
