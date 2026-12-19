/**
 * Native (main-process) half of the AniPresence Vencord plugin.
 *
 * Opens a tiny HTTP server on 127.0.0.1 that AniPresence POSTs activity changes
 * to. Because the native half runs outside the renderer it cannot dispatch
 * Discord events itself; instead each posted payload is parked in a "latest"
 * slot that the renderer (index.tsx) drains and turns into a
 * LOCAL_ACTIVITY_UPDATE.
 */
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";

let server: ReturnType<typeof createServer> | null = null;
let latestActivity: unknown = null;

function readBody(req: IncomingMessage): Promise<string> {
    return new Promise((resolve) => {
        let body = "";
        req.on("data", (chunk) => (body += chunk.toString()));
        req.on("end", () => resolve(body));
    });
}

export function openServer(_event: unknown, port: number) {
    if (server) return;
    if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("Invalid bridge port");
    const listener = createServer(async (req: IncomingMessage, res: ServerResponse) => {
        if (req.url !== "/activity" || req.headers.origin) {
            res.writeHead(403).end();
            return;
        }
        if (req.method === "GET") {
            res.writeHead(200, { "Content-Type": "application/json", "Cache-Control": "no-store" });
            res.end(JSON.stringify({ bridge: "AniPresence" }));
            return;
        }
        if (req.method !== "POST") {
            res.statusCode = 405;
            res.end();
            return;
        }
        try {
            const raw = await readBody(req);
            const payload = JSON.parse(raw);
            if (payload?.clear === true) latestActivity = { clear: true };
            else if (typeof payload?.activity?.details === "string") latestActivity = payload.activity;
            else throw Error("Invalid activity");
            res.statusCode = 200;
            res.setHeader("Content-Type", "application/json");
            res.end(JSON.stringify({ ok: true }));
        } catch {
            res.statusCode = 400;
            res.end(JSON.stringify({ ok: false }));
        }
    });
    // Only ever bind to the loopback interface.
    server = listener;
    return new Promise<void>((resolve, reject) => {
        listener.once("error", error => {
            if (server === listener) server = null;
            reject(error);
        });
        listener.listen(port, "127.0.0.1", resolve);
    });
}

export function closeServer() {
    if (!server) return;
    server.close();
    server = null;
    latestActivity = null;
}

/**
 * Atomically take the last posted activity (or { clear: true }). Returns null
 * when nothing new has arrived since the last call.
 */
export function consumeLatest(): unknown {
    const next = latestActivity;
    latestActivity = null;
    return next;
}
