/**
 * Vite copies every VITE_ variable into the browser bundle, so a production
 * build must not start with the API's bearer in one of them.
 */
import { readFileSync } from "node:fs";
import { build } from "vite";
import { describe, expect, it } from "vitest";

import { refusePublicToken } from "./refuse-public-token";

const entry = {
  name: "entry",
  resolveId: (id: string) => (id === "entry" ? id : null),
  load: (id: string) => (id === "entry" ? "console.log(import.meta.env)" : null),
};

async function bundle(env: Record<string, string>, plugins = [refusePublicToken()]) {
  const saved = { ...process.env };
  Object.assign(process.env, env);
  try {
    const out = await build({
      configFile: false,
      logLevel: "silent",
      plugins: [entry, ...plugins],
      build: { write: false, rollupOptions: { input: "entry" } },
    });
    return JSON.stringify(out);
  } finally {
    process.env = saved;
  }
}

const TOKEN = { VITE_REMORA_API_TOKEN: "bearer-canary" };

describe("a production build", () => {
  it("would ship the token without the guard", async () => {
    expect(await bundle(TOKEN, [])).toContain("bearer-canary");
  });

  it("is refused while the token is set, without printing it", async () => {
    const failure = await bundle(TOKEN).then(
      () => "built",
      (e: Error) => e.message,
    );
    expect(failure).toContain("VITE_REMORA_API_TOKEN");
    expect(failure).not.toContain("bearer-canary");
  });

  it("goes ahead with the URL alone, or with an empty token", async () => {
    const env = { VITE_REMORA_API_URL: "https://api.example", VITE_REMORA_API_TOKEN: " " };
    expect(await bundle(env)).toContain("https://api.example");
  });
});

describe("the application's own config", () => {
  it("has the guard", () => {
    expect(readFileSync("vite.config.ts", "utf-8")).toMatch(
      /plugins: \[[^\]]*refusePublicToken\(\)/,
    );
  });
});
