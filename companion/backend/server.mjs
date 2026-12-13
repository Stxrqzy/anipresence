import { timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";
import { pathToFileURL } from "node:url";
import { httpsOrigin, perform } from "./provider.mjs";

// This service has no access to D1 or TOKEN_KEY. Terminate HTTPS at the host
// and expose only the TLS listener, never this port directly on the internet.
export function backend(env, send = fetch) {
  if (!httpsOrigin(env.COMPANION_ORIGIN) || !/^\d+$/.test(env.ANILIST_CLIENT_ID || "") ||
      !env.ANILIST_CLIENT_SECRET || !/^[a-f0-9]{64}$/.test(env.ANILIST_BACKEND_KEY || ""))
    throw new Error("Missing or invalid Companion backend configuration");
  const expected = Buffer.from(`Bearer ${env.ANILIST_BACKEND_KEY}`);
  return createServer({requestTimeout:10000,headersTimeout:8000}, async (req,res) => {
    function reply(status, result = {}) {
      res.writeHead(status, {"Content-Type":"application/json","Cache-Control":"no-store",
        "X-Content-Type-Options":"nosniff"});
      res.end(JSON.stringify(result));
    }
    if (req.method === "GET" && req.url === "/health") return reply(200,{service:"AniPresence",protocol:1});
    if (req.method !== "POST" || req.url !== "/v1/anilist") return reply(404);
    const supplied = Buffer.from(req.headers.authorization || "");
    if (supplied.length !== expected.length || !timingSafeEqual(supplied,expected)) return reply(403);
    if (req.headers["content-type"] !== "application/json") return reply(415);
    const chunks = [];
    let size = 0, input;
    try {
      for await (const chunk of req) {
        size += chunk.length;
        if (size > 32768) return reply(413);
        chunks.push(chunk);
      }
      input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
      if (input?.client !== env.ANILIST_CLIENT_ID || input.origin !== env.COMPANION_ORIGIN)
        return reply(409);
    } catch { return reply(400); }
    try {
      // Separate service failures (HTTP) from AniList status in the envelope.
      const result = await perform(env,input,send);
      reply(200,result);
    } catch { reply(502); }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  backend(process.env).listen(Number(process.env.PORT || 8080), process.env.HOST || "127.0.0.1");
}
