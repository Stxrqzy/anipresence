"""Developer authorization, snapshot redaction and shared offline fixture checks."""
import copy
import http.client
import json
import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from anipresence_sdk.packages import read_folder
from anipresence_sdk.runtime import collect_fixture
from anipresence_sdk.templates import create
from anipresence_sdk.testing import run
from src.browser.extension import ExtensionBridge
from src.core.extension_developer import ExtensionDeveloper
from src.core.integrations import IntegrationManager, IntegrationRuntime


class Session:
    def __init__(self, tmp_path, template="html5"):
        self.path = tmp_path / "private.sqlite3"
        self.project = tmp_path / "project"
        create(self.project, template, "developer-example")
        self.manager = IntegrationManager(self.path, "Alice", app_version="4.0.0")
        self.identity = self.manager.import_development(self.project)["id"]
        self.manager.developer_mode(True); self.manager.action(self.identity, "enable")
        self.runtime = IntegrationRuntime(self.path, "4.0.0", "2.0.0"); self.runtime.refresh("Alice")
        self.private = False
        self.now = 100
        self.bridge = ExtensionBridge(port=0, token="test-local-token")
        self.ctrl = SimpleNamespace(_history_lock=threading.RLock(), _account_generation=1,
            stop_event=threading.Event(), privacy=SimpleNamespace(active=lambda: self.private),
            cfg=SimpleNamespace(data=SimpleNamespace(detection_enabled=True)),
            integrations=self.runtime, active_anilist_account="Alice", _current=None, extension=self.bridge)
        self.service = ExtensionDeveloper(self.ctrl, clock=lambda: self.now)
        self.sdk = self.runtime.sdk[self.identity]
        self.plan = self.sdk.plan_id
        self.payload = {"tab": "7", "documentID": "document-one",
            "url": "https://anime.example.com/watch/one?token=private-query#private-fragment", "title": "Example Anime Episode 12.50"}
        context = collect_fixture(self.sdk, self.payload["url"],
            '<h1>Example Anime</h1><div data-episode-number="12.50"></div>',
            players=[{"id": "main", "position": 45, "duration": 1400, "paused": False,
                      "frame_url": "https://anime.example.com/player?token=player-secret"}])
        context.update(plan=self.plan, scope=self.runtime.scope, cookie="not-permitted", localStorage={"secret": "hidden"})
        context["selectors"][".private"] = [{"text": "private-selector"}]
        context["selectors"].setdefault("h1", [{"text": "Example Anime"}])[0]["attributes"] = {"value": "form-secret"}
        self.payload["extensionData"] = {self.identity: context}
        self.bridge.report({"tabs": [self.payload]})

    def start(self):
        return self.service.start_picker(self.identity, self.plan, "7", 1)

    def reply(self, identity, **changes):
        return dict({"id": identity, "tab": "7", "document": self.payload["documentID"], "url": self.payload["url"],
                     "status": "picked", "selector": "h1", "text": "Example Anime", "matches": 1}, **changes)


def test_capture_redacts_unrequested_fields_and_runs_through_shared_sdk(tmp_path):
    env = Session(tmp_path)
    targets = env.service.targets(env.identity, env.plan, 1)
    assert len(targets) == 1 and targets[0]["url"] == "https://anime.example.com/watch/one"
    capture = env.service.capture(env.identity, env.plan, "7", 1)
    raw = json.dumps(capture["fixture"]).encode()
    for secret in (b"private-query", b"private-fragment", b"player-secret", b"not-permitted", b"hidden",
                   b"private-selector", b"form-secret"):
        assert secret not in raw
    files = read_folder(env.project); files["fixtures/captured.json"] = raw
    report = run(files)
    assert report["passed"] and report["count"] == 3
    assert capture["fixture"]["expected"]["episode"] == "12.50"
    assert capture["fixture"]["expected"]["player"]["position"] == 45
    assert env.service.valid_capture(capture)
    env.private = True
    assert not env.service.valid_capture(capture)
    with pytest.raises(ValueError, match="Incognito"):
        env.service.capture(env.identity, env.plan, "7", 1)


def test_snapshot_fixture_rejects_extra_fields_instead_of_silently_certifying_them(tmp_path):
    env = Session(tmp_path)
    fixture = env.service.capture(env.identity, env.plan, "7", 1)["fixture"]
    fixture["context"]["cookie"] = "not-permitted"
    files = read_folder(env.project); files["fixtures/captured.json"] = json.dumps(fixture).encode()
    assert not run(files)["passed"]
    fixture["context"].pop("cookie")
    fixture["context"]["url"] += "?token=not-permitted"
    files["fixtures/captured.json"] = json.dumps(fixture).encode()
    assert not run(files)["passed"]


def test_submission_exports_only_validated_source_and_never_overwrites(tmp_path):
    from anipresence_sdk.submission import prepare
    from anipresence_sdk.packages import read_package
    env = Session(tmp_path)
    (env.project / "credentials.txt").write_text("editor-private-file")
    output = tmp_path / "review-handoff"
    result = prepare(read_folder(env.project), output)
    assert not result["published"] and result["publisher_verification"] == "unverified author declaration"
    original = (output / "extension.apext").read_bytes()
    package = read_package(original, result["sha256"])
    assert set(package["files"]) == set(read_folder(env.project))
    assert not (output / "source/credentials.txt").exists()
    assert (output / "SUBMISSION.md").is_file()
    with pytest.raises(ValueError, match="new submission"):
        prepare(read_folder(env.project), output)
    assert (output / "extension.apext").read_bytes() == original
    files = read_folder(env.project)
    fixture = json.loads(files["fixtures/example.json"]); fixture["expected"]["title"] = "Mismatch"
    files["fixtures/example.json"] = json.dumps(fixture).encode()
    with pytest.raises(ValueError, match="fixtures"):
        prepare(files, tmp_path / "failed-handoff")
    assert not (tmp_path / "failed-handoff").exists()


def test_picker_requires_explicit_session_exact_document_and_single_use(tmp_path):
    env = Session(tmp_path)
    assert env.service.actions() == []
    with pytest.raises(ValueError, match="expired"):
        env.service.accept(env.reply("0"*32))
    identity = env.start()
    assert env.service.actions()[0]["id"] == identity
    with pytest.raises(ValueError, match="document"):
        env.service.accept(env.reply(identity, tab="8"))
    with pytest.raises(ValueError, match="document"):
        env.service.accept(env.reply(identity, document="stale"))
    with pytest.raises(ValueError, match="CSS"):
        env.service.accept(env.reply(identity, selector='input[type="password"]'))
    with pytest.raises(ValueError, match="bounded"):
        env.service.accept(env.reply(identity, text="a"*4097))
    assert env.service.accept(env.reply(identity)) == {"status": "accepted"}
    assert env.service.actions() == []
    assert env.service.result(identity)["selector"] == "h1"
    with pytest.raises(ValueError, match="expired"):
        env.service.accept(env.reply(identity))


@pytest.mark.parametrize("transition", ["account", "privacy", "navigation", "plan", "disabled", "expired", "stopped"])
def test_picker_revokes_authorization_on_every_boundary(tmp_path, transition):
    env = Session(tmp_path)
    identity = env.start()
    if transition == "account":
        env.ctrl._account_generation += 1
    elif transition == "privacy":
        env.private = True
    elif transition == "navigation":
        env.payload = copy.deepcopy(env.payload); env.payload["documentID"] = "document-two"
        env.bridge.report({"tabs": [env.payload]})
    elif transition == "plan":
        env.runtime.invalidate_snapshots()
    elif transition == "disabled":
        env.manager.action(env.identity, "disable")
    elif transition == "expired":
        env.now += 61
    else:
        env.ctrl.stop_event.set()
    assert env.service.actions() == []
    assert env.service.result(identity)["status"] == "expired"
    with pytest.raises(ValueError):
        env.service.accept(env.reply(identity))


def test_picker_cannot_gain_dom_permission_from_title_only_project(tmp_path):
    env = Session(tmp_path, "minimal")
    with pytest.raises(ValueError, match="document.read"):
        env.start()
    with pytest.raises(ValueError, match="exact project"):
        env.service.capture(env.identity, "a"*64, "7", 1)


def test_developer_http_route_requires_install_token_and_desktop_authorization(tmp_path):
    env = Session(tmp_path)
    env.bridge.developer_result_provider = env.service.accept
    env.bridge.start()
    try:
        identity = env.start()
        def post(token):
            conn = http.client.HTTPConnection("127.0.0.1", env.bridge.bound_port, timeout=5)
            conn.request("POST", "/developer", json.dumps(env.reply(identity)),
                         {"Content-Type": "application/json", "X-AniPresence-Token": token})
            response = conn.getresponse(); status, raw = response.status, response.read()
            conn.close()
            return status, raw
        assert post("wrong-token")[0] == 403
        status, raw = post("test-local-token")
        assert status == 200 and json.loads(raw)["status"] == "accepted"
        assert json.loads(post("test-local-token")[1])["status"] == "error"
    finally:
        env.bridge.stop()


def test_browser_picker_and_worker_enforce_user_gesture_and_authorized_target():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is unavailable; browser picker verification not performed")
    script = Path(__file__).parent / "extension_developer.cjs"
    result = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout+result.stderr
