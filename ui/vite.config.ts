import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// 作った画面は Python のパッケージに入れる（Mac では Node なしで動かせるように）。CI で作り直して食い違いを検査する
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "../src/application_creator/server/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
