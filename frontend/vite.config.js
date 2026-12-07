import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

// VITE_BASE=/g1-app/ al compilar para la plataforma multiagente; en standalone sigue siendo '/'.
export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/auth': 'http://127.0.0.1:8000',
      '/chat': {
        target: 'http://127.0.0.1:8000',
        bypass(req) {
          if (req.method === 'GET' && req.headers.accept && req.headers.accept.includes('text/html')) {
            return '/index.html';
          }
        },
      },
      '/dashboard': 'http://127.0.0.1:8000',
      '/admin': 'http://127.0.0.1:8000',
      '/formularios': 'http://127.0.0.1:8000',
      '/mis-evaluaciones': 'http://127.0.0.1:8000',
      '/eventos': 'http://127.0.0.1:8000',
      '/exportar': 'http://127.0.0.1:8000',
      '/evidencias': 'http://127.0.0.1:8000',
      '/integracion': 'http://127.0.0.1:8000',
      '/health': 'http://127.0.0.1:8000',
    }
  }
});
