import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";

export default defineConfig(() => {
  const target = process.env.MECHDEX_API_PORT ?? "8001";
  if (
    !/^[1-9]\d{0,4}$/.test(target) ||
    Number(target) > 65535 ||
    target === "8000"
  )
    throw Error("Invalid protected API port");
  const options = {
    host: "127.0.0.1",
    port: 5174,
    strictPort: true,
    cors: false as const,
    proxy: {
      "^/api(?:/|$|[?])": {
        target: "http://127.0.0.1:" + target,
        changeOrigin: false,
      },
    },
  };
  return {
    root: "protected",
    plugins: [tailwind()],
    server: options,
    preview: options,
    build: { outDir: "../dist-protected", emptyOutDir: true },
  };
});
