import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/health": "http://127.0.0.1:8000",
      "/settings": "http://127.0.0.1:8000",
      "/captions": "http://127.0.0.1:8000",
      "/read": "http://127.0.0.1:8000",
      "/plan": "http://127.0.0.1:8000",
      "/pick": "http://127.0.0.1:8000",
      "/models": "http://127.0.0.1:8000",
      "/folder": "http://127.0.0.1:8000",
    },
  },
});
