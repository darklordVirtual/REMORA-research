// Author: Stian Skogbrott
// SPDX-License-Identifier: BUSL-1.1
//
// Drives the Worker's own fetch handler. The two modules only the Workers
// runtime has are replaced; REMORA and the graph database are fakes that
// record what reached them.
import { vi } from "vitest";

vi.mock("@cloudflare/containers", () => ({
  Container: class {}, ContainerProxy: class {},
  getContainer: (binding: unknown) => binding,
}));
vi.mock("cloudflare:workers", () => ({ DurableObject: class {} }));

type Json = Record<string, unknown>;

export async function gateway(opts: {
  env?: Json;
  /** Answer to a REMORA path; the default executes everything. */
  remora?: (path: string, body: Json) => Response;
} = {}) {
  const { default: worker } = await import("../src/index");
  const sent: { path: string; auth: string | null; body: Json }[] = [];
  const stored = new Map<string, string>();
  const answer = opts.remora ?? ((path: string) => path.endsWith("/assess")
    ? Response.json({ decision: "accept", reasons: [], proposal_id: "P",
        tool_call_hash: "a".repeat(64), execution_token: { jti: "J" } })
    : path.endsWith("/effect")
      ? Response.json({ status: "RECORDED" })
      : Response.json({ outcome: "executed", proposal_id: "P",
          execution_grant: { jti: "J" }, tool_execution: {
            executed: true, dispatch_began: true, state_unknown: false,
            execution_id: "E", result: { retracted: { id: "fact-9" } } } }));
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    const body = JSON.parse(await request.text()) as Json;
    sent.push({ path, auth: request.headers.get("Authorization"), body });
    return answer(path, body);
  });
  const env = {
    REMORA_API_URL: "http://remora.test", REMORA_DEPLOYMENT_PROFILE: "development",
    REMORA_AGENT_TOKEN: "agent", REMORA_KG_TENANT: "acme",
    PROPOSALS: {
      idFromName: (name: string) => name,
      get: () => ({ fetch: async (r: Request) => {
        if (r.method === "PUT") stored.set(r.url, await r.text());
        else if (r.method === "DELETE") stored.delete(r.url);
        else return new Response(stored.get(r.url) ?? null,
                                 { status: stored.has(r.url) ? 200 : 404 });
        return new Response(null, { status: 204 });
      } }),
    },
    ...opts.env,
  };
  const post = (path: string, body: BodyInit, headers: Record<string, string> = {}) =>
    worker.fetch(new Request(`https://gateway.test${path}`,
      { method: "POST", body, headers }), env as never);
  return { sent, post };
}

export const toolCall = (name: string, args: Json, id = 1) =>
  ({ jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: args } });
