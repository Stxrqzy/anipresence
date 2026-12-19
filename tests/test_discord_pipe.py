"""Exercise pypresence against a disposable Windows IPC endpoint."""
import asyncio
import json
import struct
import sys
import threading
import uuid

import pytest

from src.discord.rpc import DiscordClient


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named pipes")
def test_idle_pipe_close_and_reconnect(monkeypatch):
    address = rf"\\.\pipe\anipresence-test-{uuid.uuid4().hex}"
    monkeypatch.setattr("pypresence.baseclient.get_ipc_path", lambda _: address)
    sent = []
    ready = threading.Event()
    close = threading.Event()
    loop = asyncio.new_event_loop()

    class Endpoint(asyncio.Protocol):
        def connection_made(self, transport):
            self.transport = transport
            self.buffer = bytearray()

        def data_received(self, data):
            self.buffer.extend(data)
            while len(self.buffer) >= 8:
                opcode, size = struct.unpack_from("<II", self.buffer)
                if len(self.buffer) < 8+size:
                    return
                body = json.loads(self.buffer[8:8+size])
                del self.buffer[:8+size]
                if opcode == 1:
                    # pypresence omits the activity key on SET_ACTIVITY clear.
                    sent.append(body["args"].get("activity"))
                response = json.dumps({"evt": "READY" if opcode == 0 else None}).encode()
                self.transport.write(struct.pack("<II", 1, len(response))+response)
                if opcode == 1 and len(sent) == 1:
                    self.transport.close()

        def connection_lost(self, exc):
            close.set()

    def serve():
        servers = loop.run_until_complete(loop.start_serving_pipe(Endpoint, address))
        loop.call_soon(ready.set)
        loop.run_forever()
        for server in servers:
            server.close()
        loop.run_until_complete(asyncio.sleep(0))
        loop.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    client = DiscordClient()
    try:
        assert ready.wait(5)
        client.connect("123")
        assert client.alive()
        client.update(details="Before restart")
        assert close.wait(5)
        assert not client.alive() and not client.is_connected
        client.connect("123")
        client.update(details="After restart")
        client.close()
        assert [row["details"] if row else None for row in sent] == ["Before restart", "After restart", None]
    finally:
        client.discard()
        loop.call_soon_threadsafe(loop.stop)
        thread.join(5)
        asyncio.set_event_loop(None)
