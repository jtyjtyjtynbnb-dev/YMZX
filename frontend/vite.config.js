import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  base: '/',
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }
  },
  build: {
    outDir: '../backend/web/app',
    emptyOutDir: true,
    assetsDir: 'ui',
    sourcemap: false
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8003',
      '/dashboard': 'http://127.0.0.1:8003',
      '/analyze': 'http://127.0.0.1:8003',
      '/analysis': 'http://127.0.0.1:8003',
      '/sensor_readings': 'http://127.0.0.1:8003',
      '/alerts': 'http://127.0.0.1:8003',
      '/health': 'http://127.0.0.1:8003'
    }
  }
})
