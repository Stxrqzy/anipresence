import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import test from "node:test";
import worker from "../src/worker.js";
import {DAY, digest, now, ORIGIN} from "../src/common.js";

const migration = readFileSync(new URL("../migrations/0001_community.sql", import.meta.url), "utf8");
const packageData = "test package";
const version = {kind: "extension", id: "sample", version: "1.0.1", sha256: await digest(packageData)};
const key = "extension/sample";
const reviewURL = `/api/reviews/${key}`;
const downloadURL = `/api/download/${key}`;
const moderator = {login: "Stxrqzy", id: 115488180};
const alice = {login: "Alice", id: 101};
const bob = {login: "Bob", id: 102};
const gistId = "ab0123456789";
const gist = `https://gist.github.com/Alice/${gistId}`;
const ip = "192.0.2.5";

// Run actual migration, triggers, constraints and statements; emulate only D1's
// result envelopes and transactional batch interface.
function d1(db) {
    return {
        prepare(query) {
            const stmt = db.prepare(query);
            let args = [];
            return {
                bind(...values) { args = values; return this; },
                first() { return stmt.get(...args) ?? null; },
                all() { return {results: stmt.all(...args)}; },
                run() { return stmt.run(...args); },
            };
        },
        batch(statements) {
            db.exec("BEGIN");
            try {
                const results = statements.map(s => s.all());
                db.exec("COMMIT");
                return results;
            } catch (error) {
                db.exec("ROLLBACK");
                throw error;
            }
        },
    };
}

function fixture(t) {
    // Keep fixed rate windows and UTC activity days deterministic across boundaries.
    t.mock.method(Date, "now", () => Date.UTC(2026, 11, 13, 12, 15));
    const db = new DatabaseSync(":memory:");
    db.exec(migration);
    t.after(() => db.close());
    const registry = {expires: now() + DAY, creative: {expires: now() + DAY}};
    const item = {...version, publisher: "alice", download: "/packages/sample.apext", official: false};
    const items = [item, {...item, kind: "theme", publisher: "bob", download: null}];
    const external = {owner: alice, code: "", checksum: packageData};
    const github = t.mock.method(globalThis, "fetch", async (url, init) => {
        assert.equal(url, `https://api.github.com/gists/${gistId}`);
        assert.equal(init.redirect, "manual");
        return Response.json({
            id: gistId, owner: {type: "User", ...external.owner},
            files: {"anipresence-verification.txt": {content: external.code + "\n"}},
        });
    });
    const assets = [];
    const env = {
        DB: d1(db), MARKETPLACE_SECRET: "a".repeat(32),
        ASSETS: {fetch(request) {
            assets.push(request.url);
            assert.equal(request.headers.has("Cookie"), false);
            if (request.url === `${ORIGIN}/catalogue.json`) return Response.json({items, registry});
            if (request.url === `${ORIGIN}/packages/sample.apext`) return new Response(external.checksum);
            return new Response("site");
        }},
    };
    async function call(path, {method = "GET", cookie, body, headers, origin = ORIGIN, native} = {}) {
        const browserHeaders = method === "GET" || native ? {} : {Origin: ORIGIN, "X-Marketplace": "1"};
        const response = await worker.fetch(new Request(origin + path, {
            method, body: body === undefined ? undefined : JSON.stringify(body),
            headers: {"CF-Connecting-IP": ip, "Content-Type": "application/json",
                ...browserHeaders, ...(cookie ? {cookie} : {}), ...headers},
        }), env);
        const data = response.headers.get("Content-Type")?.startsWith("application/json")
            ? await response.json() : await response.text();
        return {data, status: response.status, headers: response.headers,
            cookie: response.headers.get("Set-Cookie")?.split(";")[0]};
    }
    const post = (path, body, cookie) => call(path, {method: "POST", body, cookie});
    const put = (cookie, rating, body = "", path = reviewURL) =>
        call(path, {method: "PUT", body: {rating, body}, cookie});
    async function begin(owner) {
        const proof = await post("/api/auth/challenge", {login: owner.login.toLowerCase()});
        assert.equal(proof.status, 200);
        external.owner = owner;
        external.code = proof.data.code;
        return proof.cookie;
    }
    const verify = cookie => post("/api/auth/verify", {gist}, cookie);
    async function signIn(owner) {
        const result = await verify(await begin(owner));
        assert.equal(result.status, 200);
        assert.equal(result.data.user.id, owner.id);
        return result.cookie;
    }
    return {call, post, put, begin, verify, signIn, github, assets, db, item, items, registry, external, env};
}

test("host, package aliases, CSP and cross-origin mutations fail closed", async t => {
    const {call, assets} = fixture(t);
    for (const path of ["/packages/sample.apext", "/%70ackages/sample.apext", "/Packages%2Fsample.apext",
        "/%2570ackages/sample.apext", "//packages/sample.apext", "/x/../PACKAGES/sample.apext"]) {
        assert.equal((await call(path)).status, 404, path);
    }
    assert.equal((await call("/", {origin: "https://preview.example"})).status, 403);
    assert.equal((await call("/", {origin: ORIGIN.replace("https:", "http:")})).status, 403);
    assert.equal(assets.length, 0);
    const page = await call("/", {cookie: "secret=abc"});
    assert.equal(page.data, "site");
    assert.match(page.headers.get("Content-Security-Policy"),
        /img-src 'self' data: https:\/\/avatars\.githubusercontent\.com;/);
    assert.equal(page.headers.get("X-Frame-Options"), "DENY");
    for (const [headers, status] of [[{Origin: "https://example.org"}, 403],
        [{"X-Marketplace": ""}, 403], [{"Content-Type": "text/plain"}, 415]]) {
        const r = await call("/api/auth/challenge", {method: "POST", body: alice, headers});
        assert.equal(r.status, status);
        assert.equal(r.headers.has("Access-Control-Allow-Origin"), false);
    }
    assert.equal((await call("/api/auth/challenge",
        {method: "POST", body: {login: "x".repeat(17000)}})).status, 413);
});

test("gist ownership, session binding, replay, expiry and logout", async t => {
    const {begin, call, post, verify, signIn, external, github, db} = fixture(t);
    const proof = await begin(alice);
    const code = external.code;
    const other = await begin(alice);
    external.code = code;
    assert.equal((await verify()).status, 401);
    assert.equal((await post("/api/auth/verify", {gist: "https://example.com/ab0123456789"}, proof)).status, 400);
    assert.equal(github.mock.callCount(), 0);
    assert.equal((await verify(other)).status, 403);
    external.owner = bob;
    assert.equal((await verify(proof)).status, 403);
    external.owner = alice;
    const attempts = await Promise.all([verify(proof), verify(proof)]);
    assert.deepEqual(attempts.map(r => r.status).sort(), [200, 401]);
    const session = attempts.find(r => r.status === 200);
    assert.notEqual(session.cookie, proof);
    assert.match(session.headers.get("Set-Cookie"), /__Host-marketplace=.*Secure; HttpOnly; SameSite=Strict/);
    assert.equal(session.headers.get("Cache-Control"), "no-store");
    assert.equal((await verify(proof)).status, 401);
    assert.equal((await call("/api/me", {cookie: session.cookie})).data.user.id, alice.id);
    assert.equal((await post("/api/auth/logout", {}, session.cookie)).status, 200);
    assert.equal((await call("/api/me", {cookie: session.cookie})).data.user, null);
    db.exec("UPDATE challenges SET expires=1");
    assert.equal((await verify(other)).status, 401);
    const cookie = await signIn(alice);
    db.exec("UPDATE sessions SET expires=1");
    assert.equal((await call("/api/me", {cookie})).data.user, null);
});

test("REST quota fallback binds canonical owner, numeric identity and revision before issuing a session", async t => {
    const {begin, verify, external, github} = fixture(t);
    const revision = "a".repeat(40);
    const url = `https://gist.github.com/Alice/${gistId}`;
    let target = url, name = "Alice", code = "invalid";
    github.mock.mockImplementation(async (address, options) => {
        assert.equal(options.redirect, "manual");
        if (address.startsWith("https://api.github.com/")) return new Response("", {status: 403});
        if (address === `https://gist.github.com/${gistId}`) return Response.redirect(target, 302);
        if (address === url) return new Response(`<meta property="og:url" content="${url}" />
            <div class="gisthead pagehead pb-0"><a data-hovercard-type="user" href="/${name}"><img class="avatar avatar-user" src="https://avatars.githubusercontent.com/u/101?s=32"></a></div>
            <div class="repository-content gist-content"><a data-hovercard-type="user" href="/Alice"><img class="avatar avatar-user" src="https://avatars.githubusercontent.com/u/115488180?s=32"></a>
            <a href="/Alice/${gistId}/raw/${revision}/anipresence-verification.txt">Raw</a></div>`);
        assert.equal(address, `https://gist.githubusercontent.com/Alice/${gistId}/raw/${revision}/anipresence-verification.txt`);
        return new Response(code);
    });
    const cookie = await begin(alice);
    target = `https://example.org/Alice/${gistId}`;
    assert.equal((await verify(cookie)).status, 403);
    target = url;
    name = "Bob";
    assert.equal((await verify(cookie)).status, 503);
    name = "Alice";
    assert.equal((await verify(cookie)).status, 403);
    code = external.code;
    const success = await verify(cookie);
    assert.equal(success.data.user.id, alice.id);
    assert.equal(success.data.user.moderator, false);
    assert.equal((await verify(cookie)).status, 401);
});

test("challenge and verification rate limits protect GitHub requests", async t => {
    const {begin, verify, external, post, github} = fixture(t);
    const token = await begin(alice);
    external.code = "wrong";
    for (let i = 0; i < 5; i++) assert.equal((await verify(token)).status, 403);
    assert.equal((await verify(token)).status, 429);
    assert.equal(github.mock.callCount(), 5);
    for (let i = 0; i < 5; i++) await begin(alice);
    assert.equal((await post("/api/auth/challenge", alice)).status, 429);
});

test("a signed-in user cannot bypass review limits by changing addresses or sessions", async t => {
    const {signIn, call, put} = fixture(t);
    const first = await signIn(alice);
    const second = await signIn(alice);
    for (let i = 0; i < 10; i++) assert.equal((await put(first, 3)).status, 200);
    const limited = await call(reviewURL, {cookie: second, method: "PUT", body: {rating: 5},
        headers: {"CF-Connecting-IP": "192.0.2.222"}});
    assert.equal(limited.status, 429);
    assert.equal((await call(reviewURL)).data.reviews[0].rating, 3);
});

test("verified attachments and native reports count once, decay, expire and store no raw addresses", async t => {
    const {call, post, db, external, item, assets} = fixture(t);
    const getStats = async () => (await call("/api/stats")).data.items[key];
    const install = (body = version, headers = {}) =>
        call("/api/installed", {method: "POST", native: true, body, headers});
    assert.equal((await call(downloadURL, {headers: {"Sec-Purpose": "prefetch"}})).status, 403);
    assert.equal((await call("/api/download/theme/sample")).status, 404);
    const original = item.download;
    for (const path of ["https://evil.example/bad", "/packages/../index.html", "/packages/a%2Fb"]) {
        item.download = path;
        assert.equal((await call(downloadURL)).status, 404);
    }
    assert.ok(assets.every(url => url === `${ORIGIN}/catalogue.json`));
    item.download = original;
    const probe = await call(downloadURL, {method: "HEAD"});
    assert.equal(probe.status, 200);
    assert.equal(probe.headers.get("X-Content-SHA256"), version.sha256);
    assert.equal(probe.data, "");
    external.checksum = "tampered";
    assert.equal((await call(downloadURL, {method: "HEAD"})).status, 503);
    assert.equal((await call(downloadURL)).status, 503);
    assert.equal((await post("/api/installed", version)).status, 403);
    assert.equal((await install(version, {"Sec-Fetch-Site": "same-origin"})).status, 403);
    assert.equal((await install({...version, username: "secret"})).status, 400);
    assert.equal((await install({...version, sha256: "0".repeat(64)})).status, 409);
    assert.equal((await install({...version, version: "0.1"})).status, 409);
    assert.equal((await install({...version, id: "missing"})).status, 404);
    assert.deepEqual(await getStats(), {downloads: 0, installs: 0, rating: 0, count: 0, trending: 0});
    external.checksum = packageData;
    const [file, duplicate, report, repeat] = await Promise.all([
        call(downloadURL), call(downloadURL), install(), install(),
    ]);
    assert.equal(file.data, packageData);
    assert.equal(duplicate.data, packageData);
    assert.equal(file.headers.get("Content-Disposition"), 'attachment; filename="sample.apext"');
    assert.deepEqual(report.data, {ok: true});
    assert.deepEqual(repeat.data, report.data);
    assert.deepEqual(await getStats(), {downloads: 1, installs: 1, rating: 0, count: 0, trending: 21});
    await install(version, {"CF-Connecting-IP": "192.0.2.22"});
    assert.equal((await getStats()).installs, 2);
    for (const table of ["limits", "activity", "receipts"]) {
        assert.ok(!JSON.stringify(db.prepare(`SELECT * FROM ${table}`).all()).includes(ip));
    }
    db.exec("UPDATE activity SET day=day-7; UPDATE receipts SET expires=1 WHERE event='download'");
    assert.equal((await getStats()).trending, 0);
    await call(downloadURL);
    assert.equal((await getStats()).downloads, 2);
    assert.ok(db.prepare("SELECT expires FROM receipts WHERE event='install'").get().expires > now() + 29 * DAY);
});

test("download and installation limits are independent and require a private secret", async t => {
    const {call, env} = fixture(t);
    const install = () => call("/api/installed", {method: "POST", native: true, body: version});
    for (let i = 0; i < 40; i++) assert.equal((await install()).status, 200);
    assert.equal((await install()).status, 429);
    for (let i = 0; i < 60; i++) assert.equal((await call(downloadURL)).status, 200);
    assert.equal((await call(downloadURL)).status, 429);
    delete env.MARKETPLACE_SECRET;
    assert.equal((await call(downloadURL)).status, 503);
});

test("community extension and creative feeds expire independently; official assets remain available", async t => {
    const {call, registry, item, items} = fixture(t);
    const creative = items[1];
    creative.download = item.download;
    const theme = "/api/download/theme/sample";
    registry.expires = now();
    assert.equal((await call(downloadURL)).status, 503);
    assert.equal((await call("/api/installed", {method: "POST", native: true, body: version})).status, 503);
    assert.equal((await call(reviewURL)).status, 200);
    assert.equal((await call(theme)).status, 200);
    registry.expires += DAY;
    registry.creative.expires = now() - 1;
    assert.equal((await call(downloadURL)).status, 200);
    assert.equal((await call(theme)).status, 503);
    delete registry.creative;
    assert.equal((await call(theme)).status, 503);
    creative.official = true;
    assert.equal((await call(theme)).status, 200);
    item.bundled = true;
    assert.equal((await call(downloadURL)).status, 404);
});

test("one editable review per item, profiles, voting, spam controls and author-only deletion", async t => {
    const {signIn, call, put, post} = fixture(t);
    assert.equal((await put(undefined, 5)).status, 401);
    assert.equal((await call("/api/profiles/Alice")).data.user.id, null);
    const a = await signIn(alice);
    const b = await signIn(bob);
    for (const score of [0, 6, 2.5, "4"]) assert.equal((await put(b, score)).status, 400);
    for (const msg of ["a".repeat(1501), "https://x https://y https://z", "hidden\u202e"]) {
        assert.equal((await put(b, 3, msg)).status, 400);
    }
    const message = "A detailed review with <b>plain text</b>.";
    const {review} = (await put(a, 5, message)).data;
    assert.equal((await put(a, 5, message, "/api/reviews/theme/sample")).status, 403);
    const path = `/api/reviews/${review.id}`;
    assert.equal((await post(`${path}/helpful`, {helpful: true}, a)).status, 403);
    assert.equal((await post(`${path}/report`, {reason: "spam"}, a)).status, 403);
    const vote = helpful => post(`${path}/helpful`, {helpful}, b);
    await vote(true);
    await vote(true);
    const profile = async () => (await call("/api/profiles/ALICE", {cookie: b})).data;
    assert.equal((await profile()).helpful, 1);
    assert.equal((await profile()).reviews[0].viewerHelpful, true);
    assert.deepEqual((await profile()).published, [key]);
    await vote(false);
    assert.equal((await profile()).helpful, 0);
    await vote(true);
    const edited = (await put(a, 4, "Updated")).data.review;
    assert.equal(edited.id, review.id);
    assert.equal(edited.helpful, 0);
    await put(b, 2);
    const page = (await call(`${reviewURL}?sort=lowest`, {cookie: a})).data;
    assert.equal(page.mine.body, "Updated");
    assert.equal(page.total, 2);
    assert.equal(page.reviews[0].rating, 2);
    assert.equal((await call("/api/stats")).data.items[key].rating, 3);
    const remove = cookie => call(path, {method: "DELETE", body: {}, cookie});
    assert.equal((await remove(b)).status, 404);
    assert.equal((await remove(a)).status, 200);
    assert.equal((await call("/api/stats")).data.items[key].count, 1);
    assert.equal((await profile()).total, 0);
});

test("only numeric moderator ID can act, and moderation affects public reviews, votes and aggregates", async t => {
    const {signIn, call, put, post, db} = fixture(t);
    const a = await signIn(alice);
    const impostor = await signIn({...bob, login: moderator.login});
    const path = "/api/moderation";
    assert.equal((await call(path, {cookie: impostor})).status, 403);
    assert.equal((await post(path, {action: "ban", userId: alice.id}, impostor)).status, 403);
    const mod = await signIn({...moderator, login: "Renamed"});
    const b = await signIn(bob);
    const reviewId = (await put(a, 4, "Test review")).data.review.id;
    const report = `/api/reviews/${reviewId}/report`;
    assert.equal((await post(report, {reason: "spam"})).status, 401);
    await post(report, {reason: "spam"}, b);
    await post(report, {reason: "spam"}, b);
    const queue = async (view = "reports") => (await call(`${path}?view=${view}`, {cookie: mod})).data[view];
    assert.equal((await queue()).length, 1);
    assert.equal((await queue())[0].review.id, reviewId);
    assert.equal((await queue())[0].reporter.id, bob.id);
    const act = async action => {
        const result = await post(path, {action, reviewId, userId: alice.id}, mod);
        assert.equal(result.status, 200);
    };
    await act("hide");
    assert.equal((await queue()).length, 0);
    assert.equal((await queue("hidden"))[0].hidden, true);
    assert.equal((await call(reviewURL)).data.total, 0);
    assert.equal((await call("/api/stats")).data.items[key].count, 0);
    assert.equal((await put(a, 5, "Bypass")).status, 403);
    assert.equal((await call(`/api/reviews/${reviewId}`, {method: "DELETE", body: {}, cookie: a})).status, 404);
    await act("restore");
    assert.equal((await call(reviewURL)).data.total, 1);
    const other = (await put(b, 3)).data.review;
    await post(`/api/reviews/${other.id}/helpful`, {helpful: true}, a);
    await act("ban");
    assert.equal((await queue("banned"))[0].id, alice.id);
    assert.equal((await put(a, 5)).status, 403);
    assert.equal((await call("/api/profiles/alice")).data.total, 0);
    assert.equal((await call("/api/profiles/bob")).data.helpful, 0);
    assert.equal((await call("/api/stats")).data.items[key].rating, 3);
    await act("unban");
    assert.equal((await call("/api/stats")).data.items[key].rating, 3.5);
    assert.equal(db.prepare("SELECT count(*) n FROM moderation_log").get().n, 4);
});
