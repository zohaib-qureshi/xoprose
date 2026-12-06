import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import fs from 'node:fs';
import path from 'node:path';

// Optional local-only HTTPS for real phones (getUserMedia needs a secure context).
// Enable with XOPROSE_HTTPS=1 after running scripts/generate_lan_cert.ps1.
const certDir = path.resolve(__dirname, '..', 'certs');
const certFile = process.env.XOPROSE_SSL_CERTFILE ?? path.join(certDir, 'xoprose-lan.pem');
const keyFile = process.env.XOPROSE_SSL_KEYFILE ?? path.join(certDir, 'xoprose-lan-key.pem');
const useHttps =
  ['1', 'true', 'yes', 'on'].includes((process.env.XOPROSE_HTTPS ?? '').toLowerCase()) &&
  fs.existsSync(certFile) &&
  fs.existsSync(keyFile);
const apiTls = useHttps && ['1', 'true'].includes((process.env.XOPROSE_API_TLS ?? '').toLowerCase());
const frontendPort = Number(process.env.XOPROSE_FRONTEND_PORT ?? 5173);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: frontendPort,
    https: useHttps
      ? { cert: fs.readFileSync(certFile), key: fs.readFileSync(keyFile) }
      : undefined,
    proxy: {
      '/api': {
        target: `${apiTls ? 'https' : 'http'}://127.0.0.1:8765`,
        changeOrigin: true,
        secure: false,
      },
      '/ws': {
        target: `${apiTls ? 'wss' : 'ws'}://127.0.0.1:8765`,
        ws: true,
        changeOrigin: true,
        secure: false,
      },
    },
  },
});
