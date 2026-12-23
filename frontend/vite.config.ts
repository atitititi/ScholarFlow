import { defineConfig, loadEnv } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig(({ mode }) => {
  const port = loadEnv(mode, ".").VITE_BACKEND_PORT || "8093";
  const proxy = {
    "/api": { target: "http://127.0.0.1:" + port, changeOrigin: false },
  };
  return {
    plugins: [vue()],
    server: { proxy },
    preview: { proxy },
  };
});
