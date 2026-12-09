import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Port 5173 for both dev and preview: the API allows only http://localhost:5173.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true },
  preview: { port: 5173, strictPort: true },
});
