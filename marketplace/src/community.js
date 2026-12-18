import {catalogue, findItem, itemKey} from "./activity.js";
import {githubLogin, member, user, viewer} from "./auth.js";
import {check, limit, now, ok, sql} from "./common.js";

const PAGE = 20;
const ORDERS = new Map([
    ["newest", "r.id DESC"], ["helpful", "helpful DESC, r.id DESC"],
    ["highest", "r.rating DESC, r.id DESC"], ["lowest", "r.rating, r.id DESC"],
]);
const VISIBLE = "r.hidden=0 AND u.banned=0";
const FROM_REVIEWS = "FROM reviews r JOIN users u ON u.id=r.author";
const REVIEW = `SELECT r.*, u.login, u.banned,
    (SELECT COUNT(*) FROM votes v JOIN users m ON m.id=v.voter
        WHERE v.review_id=r.id AND m.banned=0) helpful,
    EXISTS(SELECT 1 FROM votes WHERE review_id=r.id AND voter=?) voted,
    EXISTS(SELECT 1 FROM reports WHERE review_id=r.id AND reporter=?) reported`;

function review(row) {
    return {
        id: row.id, kind: row.kind, itemId: row.item_id,
        author: user({id: row.author, login: row.login, banned: row.banned}),
        rating: row.rating, body: row.body, createdAt: row.created_at, updatedAt: row.updated_at,
        helpful: row.helpful, viewerHelpful: Boolean(row.voted),
        reported: Boolean(row.reported), hidden: Boolean(row.hidden),
    };
}

function offsetOf(ctx) {
    const raw = ctx.url.searchParams.get("offset") ?? "0";
    check(/^\d{1,6}$/.test(raw), 400, "Invalid page");
    return Number(raw);
}

function text(value, min, max) {
    check(typeof value === "string");
    const result = value.normalize("NFC").replace(/\r\n?/g, "\n").trim();
    const length = [...result].length;
    check(length >= min && length <= max && !/[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u202a-\u202e\u2066-\u2069]/u.test(result),
        400, `Use ${min}–${max} characters of plain text`);
    check((result.match(/https?:\/\/|www\./gi) ?? []).length <= 2 && !/(.)\1{24}/u.test(result),
        400, "Too many links or repeated characters");
    return result;
}

async function list(ctx, filter, values, mine = false) {
    const offset = offsetOf(ctx);
    const sort = ORDERS.get(ctx.url.searchParams.get("sort") ?? "newest");
    check(sort, 400, "Invalid review sort");
    const uid = (await viewer(ctx))?.id ?? null;
    const visible = `${FROM_REVIEWS} WHERE ${VISIBLE} AND ${filter}`;
    const queries = [
        sql(ctx, `${REVIEW} ${visible} ORDER BY ${sort} LIMIT ? OFFSET ?`,
            uid, uid, ...values, PAGE, offset),
        sql(ctx, `SELECT COUNT(*) total ${visible}`, ...values),
    ];
    if (mine && uid) {
        queries.push(sql(ctx, `${REVIEW} ${FROM_REVIEWS} WHERE r.author=? AND ${filter}`,
            uid, uid, uid, ...values));
    }
    const [page, count, own] = await ctx.db.batch(queries);
    const total = count.results[0].total;
    return {
        reviews: page.results.map(review), total, next: offset + PAGE < total ? offset + PAGE : null,
        mine: own?.results.length ? review(own.results[0]) : null,
    };
}

export async function profile(ctx, name) {
    const login = githubLogin(name);
    const published = (await catalogue(ctx)).items.filter(item => item.publisher === login).map(itemKey);
    const account = await sql(ctx, "SELECT * FROM users WHERE login=?", login).first();
    check(account || published.length, 404, "Profile not found");
    // A publisher can be listed before ever using community sign-in.
    const owner = user(account ?? {id: null, login});
    const page = await list(ctx, "r.author=?", [owner.id]);
    const {helpful} = await sql(ctx, `SELECT COUNT(*) helpful ${FROM_REVIEWS}
        JOIN votes v ON v.review_id=r.id JOIN users m ON m.id=v.voter
        WHERE ${VISIBLE} AND r.author=? AND m.banned=0`, owner.id).first();
    return Response.json({...page, user: owner, published, helpful});
}

async function writer(ctx, scope, maximum) {
    const account = await member(ctx);
    await limit(ctx, "community", 80, 600);
    await limit(ctx, scope, maximum, 600, account.id);
    return account.id;
}

export async function reviews(ctx, kind, id, body) {
    await findItem(ctx, kind, id);
    if (!body) return Response.json(await list(ctx, "r.kind=? AND r.item_id=?", [kind, id], true));
    const uid = await writer(ctx, "review", 10);
    check(Number.isInteger(body.rating) && body.rating >= 1 && body.rating <= 5,
        400, "Choose 1 to 5 stars");
    const message = text(body.body === undefined ? "" : body.body, 0, 1500);
    const time = now();
    const saved = await sql(ctx, `INSERT INTO reviews(author,kind,item_id,rating,body,created_at,updated_at)
        SELECT id,?,?,?,?,?,? FROM users WHERE id=? AND banned=0
        AND NOT EXISTS (SELECT 1 FROM reviews WHERE author=? AND (kind<>? OR item_id<>?)
            AND length(body)>=20 AND body=? COLLATE NOCASE)
        ON CONFLICT(author,kind,item_id) DO UPDATE SET
            rating=excluded.rating, body=excluded.body, updated_at=excluded.updated_at
        WHERE hidden=0 RETURNING id`, kind, id, body.rating, message, time, time,
        uid, uid, kind, id, message).first();
    check(saved, 403, "Review is moderated or duplicates another review");
    const row = await sql(ctx, `${REVIEW} ${FROM_REVIEWS} WHERE r.id=?`, uid, uid, saved.id).first();
    check(row, 409, "Review deleted");
    return Response.json({review: review(row)});
}

export async function interact(ctx, id, action, body) {
    check(Number.isSafeInteger(id) && id > 0);
    const uid = await writer(ctx, action, {delete: 10, helpful: 40, report: 6}[action]);
    if (action === "delete") {
        // Preserve moderation holds: deleting and reposting cannot undo a hide.
        const removed = await sql(ctx, "DELETE FROM reviews WHERE id=? AND author=? AND hidden=0 RETURNING id",
            id, uid).first();
        check(removed, 404, "Own review not found");
        return ok();
    }
    const target = await sql(ctx, `SELECT author ${FROM_REVIEWS} WHERE r.id=? AND ${VISIBLE}`, id).first();
    check(target, 404, "Review not found");
    check(target.author !== uid, 403, "Cannot vote on or report your own review");
    if (action === "report") {
        await sql(ctx, `INSERT INTO reports(review_id,reporter,reason,created_at) VALUES (?,?,?,?)
            ON CONFLICT(review_id,reporter) DO NOTHING`, id, uid, text(body.reason, 1, 500), now()).run();
    } else {
        check(typeof body.helpful === "boolean");
        await sql(ctx, body.helpful
            ? "INSERT INTO votes(review_id,voter) VALUES (?,?) ON CONFLICT DO NOTHING"
            : "DELETE FROM votes WHERE review_id=? AND voter=?", id, uid).run();
    }
    return ok();
}

async function queue(ctx, uid) {
    const offset = offsetOf(ctx);
    const view = ctx.url.searchParams.get("view") ?? "reports";
    let query, format;
    if (view === "reports") {
        query = sql(ctx, `${REVIEW}, p.id report_id, p.reason, p.created_at reported_at,
            m.id reporter, m.login reporter_login, m.banned reporter_banned ${FROM_REVIEWS}
            JOIN reports p ON p.review_id=r.id JOIN users m ON m.id=p.reporter
            WHERE p.resolved_at IS NULL ORDER BY p.id LIMIT ? OFFSET ?`, uid, uid, PAGE + 1, offset);
        format = row => ({
            id: row.report_id, reason: row.reason, createdAt: row.reported_at, review: review(row),
            reporter: user({id: row.reporter, login: row.reporter_login, banned: row.reporter_banned}),
        });
    } else if (view === "hidden") {
        query = sql(ctx, `${REVIEW} ${FROM_REVIEWS} WHERE r.hidden=1 ORDER BY r.id DESC LIMIT ? OFFSET ?`,
            uid, uid, PAGE + 1, offset);
        format = review;
    } else {
        check(view === "banned", 400, "Unknown moderation view");
        query = sql(ctx, "SELECT * FROM users WHERE banned=1 ORDER BY id LIMIT ? OFFSET ?", PAGE + 1, offset);
        format = user;
    }
    const {results} = await query.all();
    return Response.json({
        [view]: results.slice(0, PAGE).map(format), next: results.length > PAGE ? offset + PAGE : null,
    });
}

export async function moderate(ctx, body) {
    const mod = await member(ctx);
    check(mod.moderator, 403, "Moderator only");
    if (!body) return queue(ctx, mod.id);
    await limit(ctx, "moderate", 100, 600, mod.id);
    const {action, userId, reviewId} = body;
    const account = action === "ban" || action === "unban";
    check(account || ["hide", "restore", "dismiss"].includes(action));
    const target = account ? userId : reviewId;
    check(Number.isSafeInteger(target) && target > 0);
    check(!account || target !== mod.id, 403, "Cannot suspend moderator");
    const exists = await sql(ctx, account ? "SELECT id FROM users WHERE id=?" :
        "SELECT id FROM reviews WHERE id=?", target).first();
    check(exists, 404, "Target not found");
    const changes = [];
    if (account) {
        changes.push(sql(ctx, "UPDATE users SET banned=? WHERE id=?", Number(action === "ban"), target));
        if (action === "ban") changes.push(sql(ctx, `UPDATE reports SET resolved_at=? WHERE resolved_at IS NULL
            AND review_id IN (SELECT id FROM reviews WHERE author=?)`, now(), target));
    } else {
        if (action !== "dismiss") changes.push(sql(ctx, "UPDATE reviews SET hidden=? WHERE id=?",
            Number(action === "hide"), target));
        changes.push(sql(ctx, "UPDATE reports SET resolved_at=? WHERE review_id=? AND resolved_at IS NULL",
            now(), target));
    }
    changes.push(sql(ctx, "INSERT INTO moderation_log(moderator,action,target_id,created_at) VALUES (?,?,?,?)",
        mod.id, action, target, now()));
    await ctx.db.batch(changes);
    return ok();
}
