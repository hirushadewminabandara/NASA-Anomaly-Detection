import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts"],
    // Phase 2 Option C: set AUTH_MODE=*** before any test imports config
    // (the production default is oidc; dev mode is the explicit test path).
    setupFiles: ["tests/setup.ts"],
    // fastify.inject() needs no HTTP listener (task R12/R13: no network at test time).
  },
});
