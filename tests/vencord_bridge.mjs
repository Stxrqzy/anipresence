// Run with Node 24. Exercise the plugin's native bridge and async renderer
// callbacks without loading Discord or publishing any test activity.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { stripTypeScriptTypes } from "node:module";
import { createServer } from "node:net";
import { once } from "node:events";
import * as native from "../vencord-plugin/anipresence/native.ts";

const free = createServer().listen(0, "127.0.0.1");
await once(free, "listening");
const port = free.address().port;
await new Promise(resolve => free.close(resolve));
const url = `http://127.0.0.1:${port}/activity`;
const events = [];
let drain;
const source = await readFile(new URL("../vencord-plugin/anipresence/index.tsx", import.meta.url), "utf8");
const body = stripTypeScriptTypes(source).replace(/^import .*$/gm, "")
    .replace("export const settings", "const settings").replace("export default", "return");
const plugin = Function("definePlugin", "definePluginSettings", "OptionType", "VencordNative",
    "FluxDispatcher", "setInterval", "clearInterval", body)(
    x => x, () => ({ store: { port } }), { NUMBER: 1 },
    { pluginHelpers: { AniPresence: {
        openServer: n => native.openServer({}, n),
        consumeLatest: async () => native.consumeLatest(),
        closeServer: async () => native.closeServer(),
    } } }, { dispatch: event => events.push(event) }, fn => { drain = fn; }, () => {}
);
await plugin.start();
try {
    const post = body => fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
    });
    const activity = { details: "Test episode", type: 3 };
    assert.equal((await post({ activity, sig: "test" })).status, 200);
    assert.deepEqual(await (await fetch(url)).json(), { bridge: "AniPresence" });
    await drain();
    await drain();
    assert.deepEqual(events, [{ type: "LOCAL_ACTIVITY_UPDATE", socketId: "AniPresence", activity }]);
    assert.equal((await post({})).status, 400);
    assert.equal((await post({ clear: true })).status, 200);
    await drain();
    assert.equal(events.at(-1).activity, null);
    assert.equal(events.length, 2);
} finally {
    await plugin.stop();
}
console.log("Vencord health, activity, idle drain, rejection and clear passed");
