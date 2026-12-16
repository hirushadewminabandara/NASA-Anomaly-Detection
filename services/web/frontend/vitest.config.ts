import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./setup-tests.ts"],
    include: ["tests/**/*.test.tsx"],
    // MUI + jsdom + user-event are slow under load; the 5 s default was
    // flaky for the interaction-heavy ReviewActionBar tests.
    testTimeout: 20_000,
  },
});
