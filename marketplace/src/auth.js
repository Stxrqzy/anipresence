import {check, DAY, digest, hex, limit, now, ok, sql, sweep} from "./common.js";

const MODERATOR_ID = 115488180; // GitHub: Stxrqzy. Never grant privileges by login.
const COOKIE = "__Host-marketplace";
const PROOF_TTL = 600;
const SESSION_TTL = 7 * DAY;
const FILENAME = "anipresence-verification.txt";
const random = () => hex(crypto.getRandomValues(new Uint8Array(32)));

export function githubLogin(login) {
    check(typeof login === "string" && /^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?$/i.test(login),
        400, "Invalid GitHub username");
    return login.toLowerCase();
}

export function user({id, login, banned}) {
    return {
        id, login: login ?? "[renamed]", banned: Boolean(banned), moderator: id === MODERATOR_ID,
        avatar: `https://avatars.githubusercontent.com/${id ? `u/${id}` : login}?s=96`,
    };
}

function withCookie(response, token, ttl) {
    response.headers.set("Set-Cookie",
        `${COOKIE}=${token}; Max-Age=${ttl}; Path=/; Secure; HttpOnly; SameSite=Strict`);
    return response;
}

async function tokenHash(ctx) {
    const cookies = ctx.request.headers.get("Cookie")?.split(/;\s*/) ?? [];
    const token = cookies.find(pair => pair.startsWith(`${COOKIE}=`))?.slice(COOKIE.length + 1);
    return token && /^[0-9a-f]{64}$/.test(token) ? digest(token) : null;
}

export async function viewer(ctx) {
    const key = await tokenHash(ctx);
    if (!key) return null;
    const row = await sql(ctx, `SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
        WHERE s.token_hash=? AND s.expires>? AND u.login IS NOT NULL`, key, now()).first();
    return row && user(row);
}

export async function member(ctx) {
    const account = await viewer(ctx);
    check(account, 401, "Sign in with GitHub");
    check(!account.banned, 403, "Community access suspended");
    return account;
}

async function challenge(ctx, body) {
    const login = githubLogin(body.login);
    await limit(ctx, "challenge", 6, 600);
    check(!await viewer(ctx), 409, "Sign out before switching accounts");
    const token = random();
    const code = `AniPresence Marketplace: verify ${login} ${random()}`;
    const expiresAt = now() + PROOF_TTL;
    await ctx.db.batch([
        sweep(ctx, "sessions"), sweep(ctx, "challenges"),
        sql(ctx, "DELETE FROM challenges WHERE token_hash=?", await tokenHash(ctx)),
        sql(ctx, "INSERT INTO challenges(token_hash,login,code_hash,expires) VALUES (?,?,?,?)",
            await digest(token), login, await digest(code), expiresAt),
    ]);
    return withCookie(Response.json({code, filename: FILENAME, expiresAt}), token, PROOF_TTL);
}

async function bounded(response, max) {
    const parts = [];
    let size = 0;
    for await (const part of response.body) {
        size += part.length;
        check(size <= max, 400, "Use a small verification-only gist");
        parts.push(part);
    }
    return new Blob(parts).text();
}

// Cloudflare's shared outbound addresses can exhaust GitHub's anonymous REST
// quota. Use the canonical GitHub Gist page and its revision-pinned raw file
// in that case. Neither a submitted URL nor a redirect target is followed.
async function webProof(id, login, signal) {
    const get = url => fetch(url, {redirect: "manual", signal,
        headers: {"User-Agent": "AniPresence-Marketplace"}});
    const redirect = await get(`https://gist.github.com/${id}`);
    const canonical = redirect.headers.get("Location") || "";
    await redirect.body?.cancel();
    check(redirect.status !== 404, 400, "Gist not found");
    check([301, 302].includes(redirect.status), 503, "GitHub Gist unavailable; try again later");
    check(canonical.toLowerCase() === `https://gist.github.com/${login}/${id}`, 403,
        "Create the verification gist using the specified GitHub account");
    const name = canonical.split("/")[3];
    const page = await get(`https://gist.github.com/${name}/${id}`);
    check(page.status === 200 && !page.redirected, 503, "GitHub Gist page unavailable");
    const html = await bounded(page, 512000);
    // Read the GitHub-generated owner header only. Never match avatar-like
    // markup in file contents, comments, forks or other users' profile cards.
    const start = html.indexOf('<div class="gisthead pagehead ');
    const end = html.indexOf('<div class="repository-content gist-content"');
    check(start > 0 && end > start && html.slice(0, start).includes(
        `<meta property="og:url" content="${canonical}"`), 503, "Cannot confirm GitHub Gist identity");
    const author = html.slice(start, end).match(
        /<a [^>]*data-hovercard-type="user"[^>]*href="\/([a-z0-9-]+)"><img class="avatar avatar-user" src="https:\/\/avatars\.githubusercontent\.com\/u\/([0-9]+)\?/i);
    check(author && author[1] === name, 503, "Cannot confirm GitHub Gist owner");
    const raw = html.slice(end).match(/href="\/([a-z0-9-]+)\/([0-9a-f]+)\/raw\/([0-9a-f]{40})\/anipresence-verification\.txt"/i);
    check(raw && raw[1] === name && raw[2] === id, 403, "Check the verification filename");
    const file = await get(`https://gist.githubusercontent.com/${name}/${id}/raw/${raw[3]}/${FILENAME}`);
    check(file.status === 200 && !file.redirected, 503, "Cannot read the verification file");
    return {id, owner: {type: "User", login: name, id: Number(author[2])},
        files: {[FILENAME]: {content: await bounded(file, 256)}}};
}

async function verify(ctx, body) {
    const match = typeof body.gist === "string" && body.gist.trim().match(
        /^(?:https:\/\/gist\.github\.com\/(?:[a-z0-9-]{1,39}\/)?)?([0-9a-f]{5,64})\/?$/i);
    check(match, 400, "Enter a GitHub gist URL or ID");
    const token = await tokenHash(ctx);
    const expired = "Challenge expired or used; start again";
    check(token, 401, expired);
    const proof = await sql(ctx, "SELECT * FROM challenges WHERE token_hash=? AND expires>?",
        token, now()).first();
    check(proof, 401, expired);
    await limit(ctx, "verify", 12, 600);
    await limit(ctx, "proof", 5, PROOF_TTL, token);

    // Never fetch a supplied URL, raw file link, redirect, or user-provided avatar.
    const id = match[1].toLowerCase();
    const signal = AbortSignal.timeout(12000);
    const response = await fetch(`https://api.github.com/gists/${id}`, {
        redirect: "manual", signal,
        headers: {"User-Agent": "AniPresence-Marketplace", Accept: "application/vnd.github+json"},
    });
    check(response.status !== 404, 400, "Gist not found");
    const limited = [403, 429].includes(response.status);
    check((limited || response.status === 200) && !response.redirected, 503, "GitHub verification unavailable; try again later");
    if (limited) await response.body?.cancel();
    const gist = limited ? await webProof(id, proof.login, signal) : JSON.parse(await bounded(response, 512000));
    const owner = gist.owner;
    const file = gist.files?.[FILENAME];
    check(gist.id === id && owner?.type === "User" && Number.isSafeInteger(owner.id) && owner.id > 0
        && githubLogin(owner.login) === proof.login && !file?.truncated
        && typeof file?.content === "string" && await digest(file.content.trim()) === proof.code_hash,
        403, "Check the GitHub account, gist filename and verification code");

    // Claim exactly once, including two in-flight verifications of the same gist.
    const claimed = await sql(ctx, `DELETE FROM challenges WHERE token_hash=? AND expires>?
        RETURNING token_hash`, token, now()).first();
    check(claimed, 401, expired);
    const session = random();
    const [, , , account] = await ctx.db.batch([
        // GitHub logins can change hands. Preserve historical authorship by numeric ID.
        sql(ctx, `DELETE FROM sessions WHERE user_id IN
            (SELECT id FROM users WHERE login=? AND id<>?)`, owner.login, owner.id),
        sql(ctx, "UPDATE users SET login=NULL WHERE login=? AND id<>?", owner.login, owner.id),
        sql(ctx, `INSERT INTO users(id,login) VALUES (?,?)
            ON CONFLICT(id) DO UPDATE SET login=excluded.login`, owner.id, owner.login),
        sql(ctx, "SELECT * FROM users WHERE id=?", owner.id),
        sql(ctx, "INSERT INTO sessions(token_hash,user_id,expires) VALUES (?,?,?)",
            await digest(session), owner.id, now() + SESSION_TTL),
    ]);
    return withCookie(Response.json({user: user(account.results[0])}), session, SESSION_TTL);
}

export async function auth(ctx, action, body) {
    if (action === "challenge") return challenge(ctx, body);
    if (action === "verify") return verify(ctx, body);
    const token = await tokenHash(ctx);
    if (token) await ctx.db.batch([
        sql(ctx, "DELETE FROM sessions WHERE token_hash=?", token),
        sql(ctx, "DELETE FROM challenges WHERE token_hash=?", token),
    ]);
    return withCookie(ok(), "", 0);
}
