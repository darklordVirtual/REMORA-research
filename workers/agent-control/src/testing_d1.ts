/**
 * A D1Database over an in-memory SQLite, for tests only. Nothing in the Worker
 * imports it. The SQL runs for real, so UNIQUE constraints and batch rollback
 * behave as they do in D1.
 */
// @ts-expect-error node builtins have no types in this Worker's tsconfig
import { readFileSync } from "node:fs";
// @ts-expect-error node builtins have no types in this Worker's tsconfig
import { DatabaseSync } from "node:sqlite";

type Row = Record<string, unknown>;

export interface TestD1 {
  db: D1Database;
  exec(sql: string): void;
  rows(sql: string): Row[];
}

export const SCHEMA: string = readFileSync("schema.sql", "utf8");

export function testD1(schema: string = SCHEMA): TestD1 {
  const raw = new DatabaseSync(":memory:");
  raw.exec("PRAGMA foreign_keys=OFF");
  raw.exec(schema);
  const statement = (sql: string, params: unknown[] = []) => ({
    bind: (...next: unknown[]) => statement(sql, next),
    execute() {
      const st = raw.prepare(sql);
      if (/^\s*(select|with)\b|\breturning\b/i.test(sql)) {
        return { success: true, results: st.all(...params) as Row[], meta: { changes: 0 } };
      }
      const r = st.run(...params);
      return { success: true, results: [] as Row[], meta: { changes: Number(r.changes) } };
    },
    async all() { return this.execute(); },
    async run() { return this.execute(); },
    async first() { return this.execute().results[0] ?? null; },
  });
  const db = {
    prepare: (sql: string) => statement(sql),
    async batch(statements: { execute(): unknown }[]) {
      raw.exec("BEGIN");
      try {
        const out = statements.map((s) => s.execute());
        raw.exec("COMMIT");
        return out;
      } catch (e) {
        raw.exec("ROLLBACK");
        throw e;
      }
    },
  };
  return {
    db: db as unknown as D1Database,
    exec: (sql) => { raw.exec(sql); },
    rows: (sql) => raw.prepare(sql).all() as Row[],
  };
}
