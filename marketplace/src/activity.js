import {check, DAY, digest, fingerprint, limit, now, ok, ORIGIN, sql, sweep} from "./common.js";

const SHA256 = /^[a-f0-9]{64}$/;
const PACKAGE = /^\/packages\/[a-z0-9][a-z0-9._+-]{0,199}$/i;
export const itemKey = item => `${item.kind}/${item.id}`;

export async function catalogue(ctx) {
    const response = await ctx.env.ASSETS.fetch(new Request(`${ORIGIN}/catalogue.json`));
    check(response.status === 200, 503, "Catalogue unavailable");
    const data = await response.json();
    check(Array.isArray(data.items), 503, "Invalid catalogue");
    return data;
}

export async function findItem(ctx, kind, id, requirePackage = false) {
    const {items, registry} = await catalogue(ctx);
    const item = items.find(item => item.kind === kind && item.id === id);
    check(item, 404, "Item not found");
    if (requirePackage) {
        check(!item.bundled && typeof item.download === "string" && PACKAGE.test(item.download)
            && typeof item.sha256 === "string" && SHA256.test(item.sha256), 404, "No verified package available");
        if (item.official !== true) {
            const expires = kind === "extension" ? registry?.expires : registry?.creative?.expires;
            check(Number.isSafeInteger(expires) && expires > now(), 503, "Registry expired or unavailable");
        }
    }
    return item;
}

async function record(ctx, item, event, ttl) {
    const key = itemKey(item);
    const fp = await fingerprint(ctx, [event, key, item.version, item.sha256]);
    const time = now();
    // The insert trigger credits activity in this same transaction. Concurrent
    // duplicates cannot increment the aggregate or extend the deduplication window.
    await ctx.db.batch([
        sweep(ctx, "receipts"),
        sql(ctx, "DELETE FROM receipts WHERE fingerprint=? AND expires<=?", fp, time),
        sql(ctx, `INSERT INTO receipts(fingerprint,item,event,day,expires) VALUES (?,?,?,?,?)
            ON CONFLICT(fingerprint) DO NOTHING`, fp, key, event, Math.floor(time / DAY), time + ttl),
    ]);
}

export async function download(ctx, kind, id) {
    const headers = ctx.request.headers;
    check(!/prefetch/i.test(`${headers.get("Purpose")} ${headers.get("Sec-Purpose")}`) &&
        (!headers.has("Sec-Fetch-Dest") || ["empty", "document"].includes(headers.get("Sec-Fetch-Dest"))),
        403, "Direct downloads only");
    await limit(ctx, "download", 60, 600);
    const item = await findItem(ctx, kind, id, true);
    // Never forward range, conditional, authorization or cookie headers to assets.
    const asset = await ctx.env.ASSETS.fetch(new Request(ORIGIN + item.download, {redirect: "manual"}));
    check(asset.status === 200 && !asset.redirected, 503, "Package unavailable");
    const bytes = await asset.arrayBuffer();
    check(bytes.byteLength > 0 && await digest(bytes) === item.sha256, 503, "Package verification failed");
    const probe = ctx.request.method === "HEAD";
    if (!probe) await record(ctx, item, "download", DAY);
    return new Response(probe ? null : bytes, {headers: {
        "X-Content-SHA256": item.sha256,
        "Content-Type": "application/octet-stream",
        "Content-Disposition": `attachment; filename="${item.download.slice("/packages/".length)}"`,
    }});
}

export async function installed(ctx, body) {
    await limit(ctx, "install", 40, 600);
    const {kind, id, version, sha256} = body;
    check(Object.keys(body).length === 4 && [kind, id, version, sha256].every(x => typeof x === "string")
        && SHA256.test(sha256), 400, "Expected kind, id, version and sha256");
    const item = await findItem(ctx, kind, id, true);
    check(item.version === version && item.sha256 === sha256, 409, "Unknown package version or digest");
    await record(ctx, item, "install", 30 * DAY);
    return ok();
}

export async function stats(ctx) {
    const items = {};
    for (const item of (await catalogue(ctx)).items) {
        items[itemKey(item)] = {downloads: 0, installs: 0, rating: 0, count: 0, trending: 0};
    }
    const day = Math.floor(now() / DAY);
    const [activity, ratings] = await ctx.db.batch([
        sql(ctx, `SELECT item, SUM(downloads) downloads, SUM(installs) installs,
            SUM((downloads + 2 * installs) * MAX(0, 7 - (? - day))) trending
            FROM activity GROUP BY item`, day),
        sql(ctx, `SELECT kind || '/' || item_id item, ROUND(AVG(rating),2) rating, COUNT(*) count
            FROM reviews r JOIN users u ON u.id=r.author WHERE hidden=0 AND banned=0
            GROUP BY kind,item_id`),
    ]);
    for (const {item, ...values} of [...activity.results, ...ratings.results]) {
        if (items[item]) Object.assign(items[item], values);
    }
    return Response.json({items});
}
