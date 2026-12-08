import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the screens run on Vite's server (port 5173) and the API on uvicorn
// (port 8000). The proxy makes /api look like the same origin, as it is in production,
// where FastAPI serves the built files itself (app/spec.md UT-2).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
