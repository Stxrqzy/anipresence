import definePlugin from "@utils/types";
import { FluxDispatcher } from "@webpack/common";
import { definePluginSettings } from "@api/Settings";
import { OptionType } from "@utils/types";

const PLUGIN_NAME = "AniPresence";

export const settings = definePluginSettings({
    port: {
        type: OptionType.NUMBER,
        description: "Local port the AniPresence bridge posts activity to",
        default: 6339,
    },
});

type Native = {
    openServer(port: number): Promise<void>;
    consumeLatest(): Promise<{ clear?: boolean } | null>;
    closeServer(): Promise<void>;
};
const helpers = () => VencordNative.pluginHelpers[PLUGIN_NAME] as Native;
let timer: ReturnType<typeof setInterval> | undefined;
let generation = 0;
let busy = false;

async function drain(session: number) {
    if (busy) return;
    busy = true;
    try {
        const payload = await helpers().consumeLatest();
        if (session !== generation || !payload) return;
        FluxDispatcher.dispatch({
            type: "LOCAL_ACTIVITY_UPDATE",
            socketId: PLUGIN_NAME,
            activity: payload.clear ? null : payload,
        });
    } catch (err) {
        console.error("[AniPresence] activity dispatch failed", err);
    } finally {
        busy = false;
    }
}

export default definePlugin({
    name: PLUGIN_NAME,
    description:
        "Mirror the anime watch activity from the AniPresence desktop app into your " +
        "own Rich Presence, visible to friends even with an unverified Application ID.",
    authors: [{ name: "AniPresence", id: BigInt(0) }],
    settings,
    dependencies: [],

    async start() {
        const session = ++generation;
        try {
            await helpers().openServer(settings.store.port);
            if (session === generation) timer = setInterval(() => drain(session), 750);
        } catch (err) {
            console.error("[AniPresence] local server failed to start", err);
        }
    },

    async stop() {
        ++generation;
        clearInterval(timer);
        timer = undefined;
        FluxDispatcher.dispatch({ type: "LOCAL_ACTIVITY_UPDATE", socketId: PLUGIN_NAME, activity: null });
        try {
            await helpers().closeServer();
        } catch (err) {
            console.error("[AniPresence] plugin stop failed", err);
        }
    },
});
