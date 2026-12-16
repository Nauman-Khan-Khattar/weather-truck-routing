import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the API runs on Django at :8000. In production Django serves
// the built files itself, under /static/.
export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: command === 'build' ? '/static/' : '/',
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
}));
