import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
  },
  build: {
    rolldownOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/react') || id.includes('node_modules/react-dom')) {
            return 'react-vendor'
          }
          if (id.includes('node_modules/katex')) {
            return 'katex-vendor'
          }
          if (id.includes('node_modules/lucide-react') || id.includes('node_modules/three')) {
            return 'ui-vendor'
          }
        },
      },
    },
  },
})
