import pytest
from src.core.overlay import OverlayProtocol


def test_overlay_replay_and_account_generation_checks():
    protocol = OverlayProtocol()
    state = {"url": "https://ani.nz/anime/title/episode-1", "media": "anilist:ANIME:20", "unit": "1"}
    protocol.publish({"1": state}, 1)
    public = protocol.states([("1", {"url": state["url"]})])["1"]
    command = {"id": "one", "command": "openDetails", "tab": "1", "session": public["session"]}
    assert protocol.submit(command)["status"] == "pending"
    assert protocol.submit(command)["status"] == "pending"
    performed = []
    protocol.drain(1, lambda job: performed.append(job))
    assert len(performed) == 1 and protocol.submit(command)["status"] == "done"
    with pytest.raises(ValueError, match="different"):
        protocol.submit(dict(command, command="hide"))
    protocol.submit(dict(command, id="two"))
    protocol.publish({"1": state}, 2)
    protocol.drain(2, lambda job: performed.append(job))
    assert len(performed) == 1
    assert protocol.submit(dict(command, id="two"))["status"] == "error"
    with pytest.raises(ValueError, match="expired"):
        protocol.submit(dict(command, id="three"))


def test_overlay_navigation_and_tab_scope():
    protocol = OverlayProtocol()
    state = {"url": "https://example.org/chapter/1", "media": "anilist:MANGA:20", "unit": "1"}
    protocol.publish({"4": state}, 1)
    assert not protocol.states([("5", {"url": state["url"]})])
    assert not protocol.states([("4", {"url": "https://example.org/chapter/2"})])
    public = protocol.states([("4", {"url": state["url"]})])["4"]
    with pytest.raises(ValueError):
        protocol.submit({"id": "x", "command": "executeScript", "tab": "4", "session": public["session"]})


def test_overlay_same_url_reload_expires_old_document():
    protocol = OverlayProtocol()
    state = {"url": "https://example.org/chapter/1", "media": "anilist:MANGA:20", "unit": "1", "document": "one"}
    protocol.publish({"4": state}, 1)
    public = protocol.states([("4", {"url": state["url"], "documentID": "one"})])["4"]
    assert not protocol.states([("4", {"url": state["url"], "documentID": "two"})])
    protocol.publish({"4": dict(state, document="two")}, 1)
    with pytest.raises(ValueError, match="expired"):
        protocol.submit({"id": "x", "command": "openDetails", "tab": "4", "session": public["session"]})


def test_extension_command_routing():
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for extension worker checks")
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([node, str(root / "tests/extension_commands.cjs")],
                            cwd=root, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
