"""Bounded update-worker behavior with deterministic synchronization barriers."""
import threading

from src.core.extension_updates import ExtensionUpdateService
from test_extension_registry import Ecosystem


def finish(service):
    assert service.worker is not None
    service.worker.join(10)
    assert not service.worker.is_alive()


def test_automatic_worker_is_opt_in_bounded_and_persists_its_interval(tmp_path):
    env = Ecosystem(tmp_path / "private.sqlite3")
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2)
    service = ExtensionUpdateService(env.store.path, manager_factory=lambda _: env.manager(), clock=lambda: 100)
    service.tick("Alice", (1, 0), playback_active=False)
    finish(service)
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"
    env.manager().configure_updates(automatic=True)
    service.wake(); service.tick("Alice", (1, 0), playback_active=False); finish(service)
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.1.0"
    assert service.result["updated"] == [first["id"]]
    worker = service.worker
    service.tick("Alice", (1, 0), playback_active=False)
    assert service.worker is worker
    service.close()
    restarted = ExtensionUpdateService(env.store.path, manager_factory=lambda _: env.manager())
    calls = len(env.calls)
    restarted.tick("Alice", (1, 0), playback_active=False); finish(restarted)
    assert len(env.calls) == calls
    restarted.close()


def test_account_transition_cancels_inflight_download_without_activation(tmp_path):
    env = Ecosystem(tmp_path / "private.sqlite3")
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2)
    env.manager().configure_updates(automatic=True)
    entered, release = threading.Event(), threading.Event()
    original = env.repo.transport
    def transport(url, limit, cancel):
        if url == second["url"]:
            entered.set()
            assert release.wait(10)
        return original(url, limit, cancel)
    env.repo.transport = transport
    service = ExtensionUpdateService(env.store.path, manager_factory=lambda _: env.manager())
    service.tick("Alice", (1, 0), playback_active=False)
    assert entered.wait(10)
    worker = service.worker
    service.tick("Bob", (2, 1), playback_active=False, blocked=True)
    assert service.worker is worker and service.cancel_event.is_set()
    release.set(); finish(service)
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"
    service.close()


def test_playback_starting_during_download_defers_activation(tmp_path):
    env = Ecosystem(tmp_path / "private.sqlite3")
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2)
    env.manager().configure_updates(automatic=True, defer_playback=True)
    entered, release = threading.Event(), threading.Event()
    original = env.repo.transport
    def transport(url, limit, cancel):
        if url == second["url"]:
            entered.set()
            assert release.wait(10)
        return original(url, limit, cancel)
    env.repo.transport = transport
    service = ExtensionUpdateService(env.store.path, manager_factory=lambda _: env.manager())
    service.tick("Alice", (1, 0), playback_active=False)
    assert entered.wait(10)
    service.tick("Alice", (1, 0), playback_active=True)
    release.set(); finish(service)
    body = env.manager().installed()[first["id"]]["body"]
    assert body["package"]["version"] == "1.0.0"
    assert body["pending"]["package"]["version"] == "1.1.0"
    service.close()


def test_incognito_and_shutdown_do_not_start_new_jobs(tmp_path):
    env = Ecosystem(tmp_path / "private.sqlite3")
    service = ExtensionUpdateService(env.store.path, manager_factory=lambda _: env.manager())
    service.tick("Alice", (1, 0), playback_active=False, blocked=True)
    assert service.worker is None
    service.close()
    service.tick("Alice", (1, 1), playback_active=False)
    assert service.worker is None


def test_changing_channel_does_not_reuse_another_channels_interval(tmp_path):
    import time
    env = Ecosystem(tmp_path / "private.sqlite3")
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2)
    env.manager().configure_updates(automatic=True, channel="stable")
    env.store.put("workspace", "extension_update_state", {"checked_at": time.time(), "channel": "preview"})
    service = ExtensionUpdateService(env.store.path, manager_factory=lambda _: env.manager())
    service.tick("Alice", (1, 0), playback_active=False); finish(service)
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == second["version"]
    assert env.store.get("workspace", "extension_update_state")["body"]["channel"] == "stable"
    service.close()
