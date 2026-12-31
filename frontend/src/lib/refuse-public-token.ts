import type { Plugin } from "vite";

const NAME = "VITE_REMORA_API_TOKEN";

/**
 * Refuse a production build while the governance API's bearer is configured.
 *
 * src/lib/api/execution.ts reads it from import.meta.env, which Vite replaces
 * with every VITE_ variable, so the built bundle hands the bearer to anyone
 * who opens the site. `vite dev` is left alone: that is one developer's
 * machine. A deployed console needs a server function that holds the bearer
 * (see src/lib/remora.functions.ts).
 */
export function refusePublicToken(): Plugin {
  return {
    name: "remora-refuse-public-token",
    apply: "build",
    configResolved(config) {
      if (String(config.env[NAME] ?? "").trim()) {
        throw new Error(
          `${NAME} is set. Every VITE_ variable is copied into the browser bundle, so this ` +
            "build would publish the API bearer. Unset it to build; use it with `vite dev` only.",
        );
      }
    },
  };
}
