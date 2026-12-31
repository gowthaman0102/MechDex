import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  plugins: [tailwind()],
  build: {
    outDir: "../backend/web",
    emptyOutDir: true,
    rollupOptions: { output: { manualChunks: { three: ["three"] } } },
  },
  server: {
    proxy: Object.fromEntries(
      ["/api", "/samples", "/legacy", "/history", "/review"].map((path) => [
        path,
        { target: "http://127.0.0.1:8000" },
      ]),
    ),
  },
});
