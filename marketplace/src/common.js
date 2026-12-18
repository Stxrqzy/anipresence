export const ORIGIN = "https://anipresence-marketplace.tnahexy.workers.dev";
export const DAY = 86400;
export const now = () => Math.floor(Date.now() / 1000);
export const ok = () => Response.json({ok: true});

export class ApiError extends Error {
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}

export function check(condition, status = 400, message = "Invalid request") {
    if (!condition) throw new ApiError(status, message);
}

export function sql(ctx, query, ...values) {
    const statement = ctx.db.prepare(query);
    return values.length ? statement.bind(...values) : statement;
}

export async function jsonBody(request, native = false) {
    const headers = request.headers;
    if (native) {
        check(!["Origin", "Cookie", "Authorization", "Sec-Fetch-Site"]
            .some(name => headers.has(name)), 403, "Native client only");
    } else {
        check(headers.get("Origin") === ORIGIN && headers.get("X-Marketplace") === "1",
            403, "Same-origin request required");
    }
    check(headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() === "application/json",
        415, "Expected JSON");
    const max = 16384;
    check(Number(headers.get("Content-Length")) <= max, 413, "Request too large");
    check(request.body);
    const bytes = new Uint8Array(max);
    let size = 0;
    for await (const chunk of request.body) {
        check(size + chunk.length <= max, 413, "Request too large");
        bytes.set(chunk, size);
        size += chunk.length;
    }
    let body;
    try {
        body = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(bytes.subarray(0, size)));
    } catch {
        throw new ApiError(400, "Invalid JSON");
    }
    check(body && typeof body === "object" && !Array.isArray(body));
    return body;
}

const encode = value => new TextEncoder().encode(value);
export const hex = bytes => Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
export const digest = async value => hex(await crypto.subtle.digest("SHA-256",
    typeof value === "string" ? encode(value) : value));

// Cloudflare supplies CF-Connecting-IP. Ignore forwarded/client-supplied identifiers.
export async function fingerprint(ctx, purpose, actor = ctx.request.headers.get("CF-Connecting-IP")) {
    const secret = ctx.env.MARKETPLACE_SECRET;
    check(typeof secret === "string" && secret.length >= 32, 503, "Abuse protection unavailable");
    ctx.key ??= crypto.subtle.importKey("raw", encode(secret), {name: "HMAC", hash: "SHA-256"},
        false, ["sign"]);
    return hex(await crypto.subtle.sign("HMAC", await ctx.key, encode(JSON.stringify([purpose, actor]))));
}

export async function limit(ctx, scope, maximum, seconds, actor) {
    const window = Math.floor(now() / seconds);
    const bucket = await fingerprint(ctx, [scope, window], actor);
    const hit = await sql(ctx, `INSERT INTO limits(bucket,hits,expires) VALUES (?,1,?)
        ON CONFLICT(bucket) DO UPDATE SET hits=hits+1 WHERE hits < ? RETURNING hits`,
        bucket, (window + 1) * seconds, maximum).first();
    check(hit, 429, "Too many requests; try again later");
    if (hit.hits === 1) await sweep(ctx, "limits").run();
}

// Bounded opportunistic sweeps avoid a cron binding or an unbounded delete.
export function sweep(ctx, table) {
    return sql(ctx, `DELETE FROM ${table} WHERE rowid IN
        (SELECT rowid FROM ${table} WHERE expires <= ? LIMIT 100)`, now());
}
