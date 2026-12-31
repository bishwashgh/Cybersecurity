import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In local development Vite runs on port 5173 and forwards API and CAPTCHA
// calls to the Flask service on port 5000. The browser sees one site, so the
// session cookie and CSRF token work as they do in production.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:5000",
      "/captcha": "http://127.0.0.1:5000",
    },
  },
});
