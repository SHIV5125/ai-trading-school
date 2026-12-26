import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// While developing, API calls go to the Python backend.
export default defineConfig({
  plugins: [react()],
  server: { host: 'localhost', port: 5173, proxy: { '/api': 'http://localhost:8000' } },
})
