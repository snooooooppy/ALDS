import { fileURLToPath, URL } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, fileURLToPath(new URL('..', import.meta.url)), 'ALDS_');
  const port = Number(env.ALDS_PORT || 18765);
  const backend = { target: `http://127.0.0.1:${port}`, changeOrigin: true };
  return {
    plugins: [react()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': backend,
        '/commercial/': backend,
      },
    },
    build: {
      outDir: 'dist',
      sourcemap: false,
    },
  };
});
