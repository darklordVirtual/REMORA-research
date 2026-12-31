/**
 * GET /envelopes/verify compares the chain with the stored head.
 *
 * The rows alone cannot show that the newest ones were deleted: what is left
 * still links from the genesis hash. The head cursor knew better and was not
 * consulted, so a chain cut short, or emptied, verified as valid.
 */
import { describe, expect, it } from "vitest";

import { appendEnvelope } from "./envelope";
import worker from "./index";
import { SCHEMA, testD1, type TestD1 } from "./testing_d1";

const KEY = "signing-key";
/** A database created before the head was signed. */
const LEGACY_SCHEMA = SCHEMA.replace(
  /CREATE TABLE IF NOT EXISTS envelope_chain_head_signature \([\s\S]*?\);/, "");

let n = 0;
async function append(d1: TestD1, count: number, signingKey?: string) {
  for (let i = 0; i < count; i++) {
    n += 1;
    await appendEnvelope(d1.db, {
      tenantId: "default", sessionId: "S", requestId: `r${n}`,
      envelope: { audit: { tenant_id: "default" }, n }, auditId: null, signingKey,
    });
  }
}

async function verify(d1: TestD1, signingKey?: string) {
  const res = await worker.fetch(
    new Request("https://a/envelopes/verify", { headers: { Authorization: "Bearer s" } }),
    { AUDIT_DB: d1.db, CONTROL_SECRET: "s", ENVELOPE_SIGNING_KEY: signingKey } as never);
  expect(res.status).toBe(200);
  return await res.json() as {
    chain_valid: boolean; records_checked: number; breaks: string[]; note: string;
    head: { status: string; sequence: number | null; signed_from_sequence: number | null };
  };
}

const rewind = (d1: TestD1, to: number) => {
  d1.exec(`DELETE FROM decision_envelopes WHERE sequence_no > ${to}`);
  d1.exec(`UPDATE envelope_chain_head SET head_sequence = ${to}, head_hash =
           (SELECT entry_hash FROM decision_envelopes WHERE sequence_no = ${to})`);
};

describe("the chain against its head", () => {
  for (const key of [undefined, KEY]) {
    const label = key ? "signed" : "unsigned";

    it(`${label}: an intact chain is valid`, async () => {
      const d1 = testD1();
      await append(d1, 4, key);
      expect(await verify(d1, key)).toMatchObject({
        chain_valid: true, records_checked: 4, breaks: [],
        head: { sequence: 3, status: key ? "matches_signed" : "matches_unsigned",
                signed_from_sequence: key ? 0 : null } });
    });

    it(`${label}: deleting the newest entries is a break`, async () => {
      const d1 = testD1();
      await append(d1, 4, key);
      d1.exec("DELETE FROM decision_envelopes WHERE sequence_no >= 2");
      const v = await verify(d1, key);
      expect(v.chain_valid).toBe(false);
      expect(v.head.status).toBe("mismatch");
      expect(v.breaks.join()).toMatch(/head/);
    });

    it(`${label}: deleting every entry is a break`, async () => {
      const d1 = testD1();
      await append(d1, 4, key);
      d1.exec("DELETE FROM decision_envelopes");
      expect(await verify(d1, key)).toMatchObject({
        chain_valid: false, records_checked: 0, head: { status: "mismatch" } });
    });

    it(`${label}: entries without a head are a break`, async () => {
      const d1 = testD1();
      await append(d1, 2, key);
      d1.exec("DELETE FROM envelope_chain_head");
      expect(await verify(d1, key)).toMatchObject({
        chain_valid: false, head: { status: "mismatch" } });
    });
  }

  it("a tenant with no entries and no head is empty, not broken", async () => {
    expect(await verify(testD1(), KEY)).toMatchObject({
      chain_valid: true, records_checked: 0, head: { status: "empty" } });
  });
});

describe("the signed head", () => {
  it("catches a cut chain whose head was rewound to match", async () => {
    const d1 = testD1();
    await append(d1, 4, KEY);
    rewind(d1, 1);
    const v = await verify(d1, KEY);
    expect(v).toMatchObject({ chain_valid: false, head: { status: "signature_invalid" } });
  });

  it("does not catch that without a key, and says so", async () => {
    const d1 = testD1();
    await append(d1, 4);
    rewind(d1, 1);
    const v = await verify(d1);
    expect(v).toMatchObject({ chain_valid: true, head: { status: "matches_unsigned" } });
    expect(v.note).toMatch(/removed .*not detectable/i);
  });

  it("a removed head signature is reported as unsigned, never as signed", async () => {
    const d1 = testD1();
    await append(d1, 4, KEY);
    d1.exec("DELETE FROM envelope_chain_head_signature");
    const v = await verify(d1, KEY);
    expect(v.head.status).toBe("matches_unsigned");
    expect(v.note).toMatch(/head is not signed/i);
  });

  it("an append on a stripped head does not vouch for what came before", async () => {
    const d1 = testD1();
    await append(d1, 4, KEY);
    rewind(d1, 1);
    d1.exec("DELETE FROM envelope_chain_head_signature");
    await append(d1, 1, KEY);
    const v = await verify(d1, KEY);
    expect(v.head).toMatchObject({ status: "matches_signed", signed_from_sequence: 2 });
    expect(v.note).toMatch(/before sequence 2/);
  });

  it("later appends do not clear the break", async () => {
    const d1 = testD1();
    await append(d1, 4, KEY);
    rewind(d1, 1);
    // Past the sequence the stored signature was made for, and at it.
    for (let i = 0; i < 4; i++) {
      await append(d1, 1, KEY);
      expect(await verify(d1, KEY)).toMatchObject({
        chain_valid: false, head: { status: "signature_invalid" } });
    }
  });

  it("nor when every entry and the head were removed", async () => {
    const d1 = testD1();
    await append(d1, 4, KEY);
    d1.exec("DELETE FROM decision_envelopes");
    d1.exec("DELETE FROM envelope_chain_head");
    await append(d1, 1, KEY);
    expect(await verify(d1, KEY)).toMatchObject({
      chain_valid: false, records_checked: 1, head: { status: "signature_invalid" } });
  });

  it("an operator who deletes the signature starts it again from there", async () => {
    const d1 = testD1();
    await append(d1, 4, KEY);
    rewind(d1, 1);
    await append(d1, 1, KEY);
    d1.exec("DELETE FROM envelope_chain_head_signature");
    await append(d1, 1, KEY);
    expect((await verify(d1, KEY)).head).toMatchObject({
      status: "matches_signed", signed_from_sequence: 3 });
  });

  it("the starting sequence cannot be edited", async () => {
    const d1 = testD1(LEGACY_SCHEMA);
    await append(d1, 2, KEY);
    d1.exec("DELETE FROM envelope_chain_head_signature");
    await append(d1, 1, KEY);
    d1.exec("UPDATE envelope_chain_head_signature SET signed_from_sequence = 0");
    expect((await verify(d1, KEY)).head.status).toBe("signature_invalid");
  });
});

describe("a database from before the head was signed", () => {
  // Rows were signed, the head was not, and the signature table does not exist.
  async function legacy() {
    const d1 = testD1(LEGACY_SCHEMA);
    await append(d1, 3, KEY);
    d1.exec("DROP TABLE IF EXISTS envelope_chain_head_signature");
    return d1;
  }

  it("is neither broken nor proven", async () => {
    const v = await verify(await legacy(), KEY);
    expect(v).toMatchObject({ chain_valid: true, breaks: [],
      head: { status: "matches_unsigned", signed_from_sequence: null } });
    expect(v.note).toMatch(/head is not signed/i);
  });

  it("keeps accepting entries, and signs from the next one on", async () => {
    const d1 = await legacy();
    await append(d1, 2, KEY);
    const v = await verify(d1, KEY);
    expect(v).toMatchObject({ chain_valid: true, records_checked: 5,
      head: { status: "matches_signed", signed_from_sequence: 3 } });
    expect(v.note).toMatch(/before sequence 3/);
  });

  it("a cut tail is still a break against the unsigned head", async () => {
    const d1 = await legacy();
    d1.exec("DELETE FROM decision_envelopes WHERE sequence_no = 2");
    expect((await verify(d1, KEY)).chain_valid).toBe(false);
  });
});
