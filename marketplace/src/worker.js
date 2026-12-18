import {download, installed, stats} from "./activity.js";
import {auth, viewer} from "./auth.js";
import {interact, moderate, profile, reviews} from "./community.js";
import {ApiError, check, jsonBody, ORIGIN} from "./common.js";

const SECURITY = {
    "Content-Security-Policy": [
        "default-src 'none'", "script-src 'self'", "style-src 'self'", "font-src 'self'",
        "img-src 'self' data: https://avatars.githubusercontent.com", "connect-src 'self'",
        "base-uri 'none'", "object-src 'none'", "frame-ancestors 'none'", "form-action 'self'",
    ].join("; "),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
};

async function route(ctx) {
    const {request, url, env} = ctx;
    const path = url.pathname;
    const method = request.method;
    check(url.origin === ORIGIN, 403, "Invalid origin");
    // Only canonical, literal asset paths reach ASSETS. In particular, never
    // let it perform another round of decoding on an encoded packages path.
    check(/^\/[a-z0-9_./+-]*$/i.test(path) && !path.includes("//") &&
        !/^\/packages(?:\/|$)/i.test(path), 404, "Not found");
    if (!/^\/api(?:\/|$)/.test(path)) {
        check(method === "GET" || method === "HEAD", 405, "Method not allowed");
        return env.ASSETS.fetch(new Request(url, {method}));
    }

    if (method === "GET") {
        if (path === "/api/me") return Response.json({user: await viewer(ctx)});
        if (path === "/api/stats") return stats(ctx);
        if (path === "/api/moderation") return moderate(ctx);
        const publisher = path.match(/^\/api\/profiles\/([^/]+)$/);
        if (publisher) return profile(ctx, publisher[1]);
    }
    const item = path.match(/^\/api\/(download|reviews)\/(extension|theme|preset|layout)\/([^/]+)$/);
    if (item) {
        const [, action, kind, id] = item;
        if (action === "download" && ["GET", "HEAD"].includes(method)) return download(ctx, kind, id);
        if (action === "reviews") {
            if (method === "GET") return reviews(ctx, kind, id);
            if (method === "PUT") return reviews(ctx, kind, id, await jsonBody(request));
        }
        throw new ApiError(405, "Method not allowed");
    }
    if (method === "POST") {
        if (path === "/api/installed") return installed(ctx, await jsonBody(request, true));
        if (path === "/api/moderation") return moderate(ctx, await jsonBody(request));
        const signIn = path.match(/^\/api\/auth\/(challenge|verify|logout)$/);
        if (signIn) return auth(ctx, signIn[1], await jsonBody(request));
        const interaction = path.match(/^\/api\/reviews\/([1-9]\d*)\/(helpful|report)$/);
        if (interaction) return interact(ctx, Number(interaction[1]), interaction[2], await jsonBody(request));
    }
    const removal = method === "DELETE" && path.match(/^\/api\/reviews\/([1-9]\d*)$/);
    if (removal) return interact(ctx, Number(removal[1]), "delete", await jsonBody(request));
    throw new ApiError(404, "Unknown endpoint");
}

export default {
    async fetch(request, env) {
        const url = new URL(request.url);
        let response;
        try {
            response = await route({request, env, url, db: env.DB});
        } catch (error) {
            response = error instanceof ApiError
                ? Response.json({error: error.message}, {status: error.status})
                : Response.json({error: "Service temporarily unavailable"}, {status: 503});
        }
        const headers = new Headers(response.headers);
        for (const [name, value] of Object.entries(SECURITY)) headers.set(name, value);
        if (url.pathname.startsWith("/api/") || !response.ok) headers.set("Cache-Control", "no-store");
        return new Response(response.body, {status: response.status, headers});
    },
};
