import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts"],
    // fastify.inject() needs no HTTP listener (task R12/R13: no network at test time).
  },
});
