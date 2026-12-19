"""Extension bridge: token generation, in-memory tab store and HTTP serving."""
import http.client
import json
import socket

from src.browser.extension import ExtensionBridge, NOW_PAGE_HTML, ensure_token


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now


def test_ensure_token_generates_and_preserves():
    empty = ensure_token("")
    assert len(empty) == 16
    assert ensure_token("abc") == "abc"
    assert ensure_token("  padded  ") == "padded"


def test_report_and_live_tabs_freshness(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("src.browser.extension.time.time", clock.time)
    bridge = ExtensionBridge(port=8793, token="tok")
    bridge.report({"tab": "t1", "url": "https://a.example/"})

    tabs = bridge.live_tabs()
    assert len(tabs) == 1
    assert tabs[0][0] == "t1"

    clock.now += 46.0  # past the 45s TTL
    assert bridge.live_tabs() == []
    assert bridge.live_tabs() == []  # pruned entry stays gone


def test_reports_batched_tabs(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("src.browser.extension.time.time", clock.time)
    bridge = ExtensionBridge()
    bridge.report({"tabs": [{"tab": "a", "url": "u1"}, {"tab": "b", "url": "u2"}]})
    assert sorted(k for k, _ in bridge.live_tabs()) == ["a", "b"]


def test_report_without_tab_falls_back_to_url(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("src.browser.extension.time.time", clock.time)
    bridge = ExtensionBridge()
    # Background worker previously forwarded payloads without a `tab` key; the
    # bridge must not silently drop them.
    bridge.report({"tab": None, "url": "https://a.example/x"})
    tabs = bridge.live_tabs()
    assert len(tabs) == 1
    assert tabs[0][0] == "https://a.example/x"


def test_report_ignores_items_without_any_key(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("src.browser.extension.time.time", clock.time)
    bridge = ExtensionBridge()
    bridge.report({"tabs": [{"foo": "bar"}]})
    assert bridge.live_tabs() == []


def test_prune_all():
    bridge = ExtensionBridge()
    bridge.report({"tab": "t1", "url": "u"})
    bridge.prune_all()
    assert bridge.live_tabs() == []


def test_report_retains_anime_protocol_only():
    bridge = ExtensionBridge()
    payload = {"tab": "one", "url": "https://anime.example/watch", "title": "Anime",
               "episode": 12.5, "episodeTitle": "Special", "readerVersion": "2.0.0",
               "documentID": "top", "visibility": "visible", "focused": True,
               "video": {"hasVideo": True, "currentTime": 30},
               "extensionData": {"declared": {"snapshot": {}}},
               "playerVersion": 1, "playerDocument": "player", "playerURL": "https://player.example/"}
    bridge.report(dict(payload, reading={"fraction": 0.9, "interactionAge": 2}, undeclared="discard"))
    assert bridge.live_tabs() == [("one", payload)]


# ------------------------------------------------------------------- HTTP
def _start_bridge(token="secret"):
    bridge = ExtensionBridge(port=0, token=token)
    bridge.start()
    assert bridge.running
    return bridge, bridge.bound_port


def _post(port, path, body, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["X-AniPresence-Token"] = token
    conn.request("POST", path, body=json.dumps(body), headers=headers)
    return conn.getresponse()


def test_busy_configured_and_default_ports_use_loopback_without_taking_over(monkeypatch):
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        port = occupied.getsockname()[1]
        monkeypatch.setattr("src.browser.extension.DEFAULT_PORT", port)
        bridge = ExtensionBridge(port, "secret")
        bridge.start()
        try:
            assert bridge.running and bridge.bound_port not in (0, port)
            assert bridge._server.server_address == ("127.0.0.1", bridge.bound_port)
            with _post(bridge.bound_port, "/ping", {}, token="secret") as response:
                assert response.status == 200
        finally:
            bridge.stop()
        assert not bridge.connected


def test_all_ports_denied_leave_bridge_stopped(monkeypatch):
    attempts = []

    def denied(address, handler):
        attempts.append(address)
        raise PermissionError(13, "access denied")

    monkeypatch.setattr("src.browser.extension._BridgeServer", denied)
    bridge = ExtensionBridge(54741, "secret")
    bridge.start()
    assert not bridge.running
    assert attempts == [("127.0.0.1", port) for port in (54741, 8793, 0)]


def test_unauthorized_post_rejected():
    bridge, port = _start_bridge(token="secret")
    try:
        resp = _post(port, "/report", {"tab": "t1", "url": "u"}, token="wrong")
        assert resp.status == 403
        resp.close()
        assert bridge.live_tabs() == []

        resp = _post(port, "/report", {"tab": "t1", "url": "u"}, token=None)
        assert resp.status == 403
        resp.close()
    finally:
        bridge.stop()


def test_bridge_replies_to_unprocessed_posts_without_resetting_connection():
    bridge, port = _start_bridge()
    try:
        for path, status in (("/ping", 403), ("/report", 403), ("/missing", 404)):
            with _post(port, path, {"tab": "ignored", "data": "x" * 64000}, token="wrong") as response:
                assert response.status == status
                assert response.getheader("Content-Length") == "0"
                assert response.read() == b""
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/ping", headers={"X-AniPresence-Token": "secret"})
        with conn.getresponse() as response:
            assert response.status == 200 and json.load(response) == {"ok": True}
        assert bridge.live_tabs() == []
    finally:
        bridge.stop()


def test_authorized_post_stored():
    bridge, port = _start_bridge(token="secret")
    try:
        resp = _post(port, "/report", {"tab": "t1", "url": "https://ok.example/"}, token="secret")
        assert resp.status == 200
        resp.close()
        tabs = bridge.live_tabs()
        assert len(tabs) == 1
        assert tabs[0][1]["url"] == "https://ok.example/"
    finally:
        bridge.stop()


def test_unknown_path_404():
    bridge, port = _start_bridge(token="secret")
    try:
        resp = _post(port, "/nope", {"tab": "t1"}, token="secret")
        assert resp.status == 404
        resp.close()
    finally:
        bridge.stop()


def test_root_redirects_to_now_page():
    """A bare tunnel hostname (GET /) must land on the Now Playing page."""
    bridge, port = _start_bridge(token="secret")
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/")
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 302
        assert resp.getheader("Location") == "/now"
    finally:
        bridge.stop()


def test_now_page_hides_cover_and_placeholder_with_css():
    """The .cover/.placeholder display rules must not defeat the hidden attr.

    Without a `[hidden]` rule the Now Playing page would render BOTH the cover
    image and the "?" placeholder at the same time (see the CSS comment).
    """
    assert "[hidden] { display: none !important; }" in NOW_PAGE_HTML
    assert 'class="cover" alt="cover" hidden' in NOW_PAGE_HTML
    assert '<div class="placeholder" id="ph">?</div>' in NOW_PAGE_HTML


def test_options_cors_headers():
    bridge, port = _start_bridge(token="secret")
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("OPTIONS", "/report")
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 204
        assert resp.getheader("Access-Control-Allow-Origin") == "*"
        assert resp.getheader("Access-Control-Allow-Headers") is not None
        assert resp.getheader("Access-Control-Allow-Private-Network") == "true"
    finally:
        bridge.stop()


def test_ping_endpoint():
    bridge, port = _start_bridge(token="secret")
    try:
        wrong = _post(port, "/ping", {"ping": True}, token="nope")
        assert wrong.status == 403
        wrong.close()
        assert not bridge.connected

        ok = _post(port, "/ping", {"ping": True}, token="secret")
        assert ok.status == 200
        assert json.loads(ok.read().decode()) == {"ok": True}
        ok.close()
        assert bridge.connected and not bridge.diagnostics()["rejected"]
        assert not bridge.diagnostics()["last_report"] and not bridge.live_tabs()
    finally:
        bridge.stop()
