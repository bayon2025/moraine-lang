import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { recordsBridge } from './bridge.mjs'

const port = 5173
export default defineConfig({
  plugins: [
    vue(),
    {
      name: 'moraine-local-records',
      configureServer(server) {
        server.middlewares.use(recordsBridge({ frontendPort: port, backendPort: 8765 }))
      }
    }
  ],
  server: { host: '127.0.0.1', port, strictPort: true, cors: false }
})
