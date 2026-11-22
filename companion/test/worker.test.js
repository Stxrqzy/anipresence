import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import worker, { digest, preferences, rank } from "../src/worker.js";

function database() {
  const db = new DatabaseSync(":memory:");
  db.exec("PRAGMA foreign_keys=ON");
  for (const file of ["0001_accounts.sql", "0002_sync_lease.sql"])
    db.exec(readFileSync(new URL(`../migrations/${file}`, import.meta.url), "utf8"));
  return {
    prepare(sql) {
      const stmt = db.prepare(sql); let values = [];
      return {
        bind(...args) { values = args; return this; },
        async first() { return stmt.get(...values) || null; },
        async run() { return stmt.run(...values); }
      };
    },
    async batch(statements) {
      db.exec("BEGIN");
      try { const results = await Promise.all(statements.map(s => s.run())); db.exec("COMMIT"); return results; }
      catch (error) { db.exec("ROLLBACK"); throw error; }
    },
    close() { db.close(); }
  };
}

function harness(t) {
  const env = { DB: database(), TOKEN_KEY: "test-only-secret-key-with-at-least-32-characters" };
  t.after(() => env.DB.close());
  const lists = { alpha: { progress: 3, status: "CURRENT" }, beta: { progress: 1, status: "CURRENT" } };
  const media = { id: 1, title: { english: "Example" }, episodes: 12, genres: ["Fantasy"], meanScore: 85 };
  const calls = [];
  let failMutation = false, beforeMutation = null;
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "https://graphql.anilist.co");
    const { query, variables } = JSON.parse(init.body);
    const name = init.headers.Authorization?.includes("beta") ? "beta" : "alpha";
    calls.push({ query, variables, name });
    let data;
    if (query.includes("Viewer")) data = { Viewer: { id: name === "alpha" ? 10 : 20, name } };
    else if (query.includes("MediaListCollection")) data = { MediaListCollection: { lists: [{ entries: [{ ...lists[name], score: 90, media }] }] } };
    else if (query.includes("SaveMediaListEntry")) {
      if (beforeMutation) await beforeMutation();
      if (failMutation) return Response.json({ errors: [{ message: "private upstream details" }] });
      lists[name] = { progress: variables.progress, status: variables.status };
      data = { SaveMediaListEntry: lists[name] };
    } else if (query.includes("mediaListEntry")) data = { Media: { episodes: 12, mediaListEntry: { ...lists[name] } } };
    else data = { Page: { media: [{ ...media, id: 2 }], pageInfo: { hasNextPage: false } } };
    return Response.json({ data });
  });
  async function request(path, token, data, headers = {}) {
    return worker.fetch(new Request(`https://companion.example/api/${path}`, {
      method: data === undefined ? "GET" : "POST",
      headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(data !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: data === undefined ? undefined : JSON.stringify(data)
    }), env);
  }
  async function connect(name = "alpha") {
    const response = await request("connect", "", { token: `${name}-anilist-secret`, account: name });
    assert.equal(response.status, 200); return (await response.json()).token;
  }
  return { env, request, connect, calls, lists, fail: () => failMutation = true,
    hold: callback => beforeMutation = callback };
}

test("pairing is one-time, expiring, cookie-only, and keeps account tokens encrypted", async t => {
  const h = harness(t), token = await h.connect();
  const account = await h.env.DB.prepare("SELECT * FROM accounts WHERE id=10").first();
  assert.ok(!account.token.includes("alpha-anilist-secret"));
  const response = await h.request("pairing", token, {});
  const { url } = await response.json(), code = new URLSearchParams(new URL(url).hash.slice(1)).get("pair");
  const paired = await h.request("pair", "", { code });
  assert.equal(paired.status, 200);
  const cookie = paired.headers.get("Set-Cookie");
  assert.match(cookie, /HttpOnly; Secure; SameSite=Strict/);
  assert.deepEqual(await paired.json(), { paired: true });
  const state = await h.request("state", "", undefined, { Cookie: cookie.split(";")[0] });
  assert.equal((await state.json()).account, "alpha");
  assert.equal((await h.request("pair", "", { code })).status, 401);
  const next = await (await h.request("pairing", token, {})).json();
  await h.env.DB.prepare("UPDATE pairings SET expires=0").run();
  assert.equal((await h.request("pair", "", { code: new URL(next.url).hash.slice(6) })).status, 401);
  assert.equal((await h.request("state", "f".repeat(64))).status, 401);
});

test("preferences use optimistic revisions and remain isolated between accounts", async t => {
  const h = harness(t), alpha = await h.connect(), beta = await h.connect("beta");
  assert.equal((await h.request("preferences", alpha, { version: 0, preferences: { favorite_genres: ["Fantasy"] } })).status, 200);
  assert.equal((await h.request("preferences", alpha, { version: 0, preferences: { favorite_genres: ["Drama"] } })).status, 409);
  const state = await (await h.request("state", alpha)).json();
  assert.deepEqual(state.preferences.favorite_genres, ["Fantasy"]);
  assert.equal(state.version, 1);
  assert.deepEqual((await (await h.request("state", beta)).json()).preferences, {});
  assert.equal((await h.request("preferences", alpha, { version: "1", preferences: {} })).status, 400);
  assert.equal((await h.request("connect", "", { token: "alpha-anilist-secret", account: "beta" })).status, 409);
});

test("confirmed progress supports completion/regression and rejects stale or failed changes", async t => {
  const h = harness(t), token = await h.connect();
  assert.equal((await h.request("progress", token, { id: 1, expected: 2, progress: 4 })).status, 409);
  assert.equal(h.calls.filter(c => c.query.includes("mutation")).length, 0);
  assert.equal((await h.request("progress", token, { id: 1, expected: 3, progress: 13 })).status, 400);
  const done = await h.request("progress", token, { id: 1, expected: 3, progress: 12 });
  assert.equal((await done.json()).status, "COMPLETED");
  assert.equal((await h.request("progress", token, { id: 1, expected: 12, progress: 4 })).status, 200);
  assert.equal(h.lists.alpha.status, "CURRENT");
  h.fail();
  const failed = await h.request("progress", token, { id: 1, expected: 4, progress: 5 });
  assert.equal(failed.status, 502);
  assert.ok(!(await failed.text()).includes("private upstream details"));
  assert.equal((await (await h.request("state", token)).json()).library[0].progress, 4);
});

test("concurrent device mutations are serialized and failed operations release the lease", async t => {
  const h = harness(t), token = await h.connect();
  let release, entered;
  const gate = new Promise(resolve => release = resolve), ready = new Promise(resolve => entered = resolve);
  h.hold(async () => { entered(); await gate; });
  const first = h.request("progress", token, { id: 1, expected: 3, progress: 4 });
  await ready;
  const second = await h.request("progress", token, { id: 1, expected: 3, progress: 5 });
  assert.equal(second.status, 409);
  release();
  assert.equal((await first).status, 200);
  assert.equal((await h.request("refresh", token, {})).status, 200);
});

test("origin checks, logout, and account deletion revoke access without touching other accounts", async t => {
  const h = harness(t), alpha = await h.connect(), beta = await h.connect("beta");
  assert.equal((await h.request("preferences", alpha, { version: 0, preferences: {} }, { Origin: "https://unrelated.example" })).status, 403);
  assert.equal((await h.request("logout", alpha, {})).status, 200);
  assert.equal((await h.request("state", alpha)).status, 401);
  const again = await h.connect();
  assert.equal((await h.request("revoke", again, {})).status, 200);
  assert.equal((await h.request("state", again)).status, 401);
  assert.equal((await h.request("state", beta)).status, 200);
  assert.equal(await h.env.DB.prepare("SELECT * FROM accounts WHERE id=10").first(), null);
});

test("recommendations respond to ratings, drops, feedback and exclusions", () => {
  const prefs = preferences({ favorite_genres: ["Fantasy", "Fantasy"], avoid_genres: ["Horror"],
    feedback: { "4": { vote: "hide", genres: ["Fantasy"] } }, token: "must not persist" });
  assert.equal(prefs.token, undefined);
  const entries = [1, 2, 3, 4, 5].map(id => ({ anilist_id: id, genres: [id === 3 ? "Horror" : id === 5 ? "Drama" : "Fantasy"] }));
  const result = rank(entries, [{ anilist_id: 1, score: 100, genres: ["Fantasy"] },
    { anilist_id: 9, status: "DROPPED", genres: ["Drama"] }], prefs);
  assert.deepEqual(result.map(e => e.anilist_id), [2, 5]);
  assert.match(result[0].suggestion_reason, /Fantasy/);
});

test("expired sessions and oversize bodies fail before account writes", async t => {
  const h = harness(t), token = await h.connect();
  await h.env.DB.prepare("UPDATE sessions SET expires=0 WHERE hash=?").bind(await digest(token)).run();
  assert.equal((await h.request("state", token)).status, 401);
  assert.equal((await h.request("connect", "", { token: "x".repeat(70000), account: "alpha" })).status, 413);
});
