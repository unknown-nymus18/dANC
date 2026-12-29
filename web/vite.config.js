import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";

/** Passes /api/ on to the Django backend, so that the browser sees one website. */
const proxy = {
  "/api": {
    target: backend,
    changeOrigin: true,
    configure: (server) => {
      // No cookies, so that a login to the admin site does not interfere. No origin, because this is not a cross-site call.
      server.on("proxyReq", (request) => ["cookie", "origin", "referer"].forEach((name) => request.removeHeader(name)));
      server.on("error", (_error, _request, reply) => {
        if (reply.headersSent || !reply.writeHead) return;
        reply.writeHead(502, { "Content-Type": "application/json" });
        reply.end(JSON.stringify({ detail: `No answer from the backend at ${backend}. Is it running?` }));
      });
    },
  },
};

// Without cors: false, Vite answers OPTIONS itself. The forms need the answer of the backend, which describes the fields.
const server = { cors: false, host: "127.0.0.1", port: 5600, strictPort: true, proxy };

export default defineConfig({ plugins: [react()], server, preview: server });
