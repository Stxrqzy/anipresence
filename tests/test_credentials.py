import json
import os

import pytest

from src.config import ConfigManager
from src.credentials import CredentialError, WindowsProtector


@pytest.mark.skipif(os.name != "nt", reason="Actual Windows DPAPI")
def test_real_dpapi_migration_roundtrip_and_no_plaintext(tmp_path):
    path = tmp_path / "config.json"
    secrets = {
        "anilist_access_token": "test-anilist-secret", "anilist_sync_account": "Alice",
        "anilist_username": "Alice", "anilist_sessions": {"bob": "test-bob-secret"},
        "companion_sessions": {"alice": {"token": "test-companion-secret"}},
        "extension_token": "test-bridge-secret", "tmdb_credential": "test-tmdb-secret",
        "anilist_client_secret": "test-oauth-client-secret",
        "theme": "oled",
    }
    path.write_text(json.dumps(secrets), encoding="utf-8")
    cfg = ConfigManager(path)
    assert not cfg.credential_error
    text = path.read_text(encoding="utf-8")
    assert "windows-dpapi-user-v1" in text
    for token in ("test-anilist-secret", "test-bob-secret", "test-companion-secret", "test-bridge-secret", "test-tmdb-secret", "test-oauth-client-secret"):
        assert token not in text
        assert token not in repr(cfg.data)
    assert cfg.data.anilist_sessions["alice"] == "test-anilist-secret"
    cfg.set(theme="light")
    loaded = ConfigManager(path)
    assert loaded.data.anilist_sessions == cfg.data.anilist_sessions
    assert loaded.data.extension_token == secrets["extension_token"]
    assert loaded.data.anilist_client_secret == secrets["anilist_client_secret"]
    assert loaded.data.theme == "light"
    loaded.set(anilist_access_token="", anilist_sessions={})
    assert ConfigManager(path).data.anilist_sessions == {}
    assert not list(tmp_path.glob("*.tmp"))


def test_locked_envelope_retained_without_plaintext_fallback(tmp_path):
    path = tmp_path / "config.json"
    raw = json.dumps({"protected_credentials": {"format": "unknown-v2", "data": "broken"},
                      "anilist_access_token": "do-not-trust", "theme": "oled"})
    path.write_text(raw, encoding="utf-8")
    cfg = ConfigManager(path)
    assert cfg.credential_error and not cfg.data.anilist_access_token
    assert cfg.data.theme == "oled"
    with pytest.raises(CredentialError):
        cfg.set(theme="dark")
    assert cfg.data.theme == "oled"
    assert path.read_text(encoding="utf-8") == raw


def test_failed_protection_never_replaces_original(tmp_path, monkeypatch):
    class FailingProtector:
        format = "test"
        def protect(self, value):
            raise CredentialError("Protection failed")
    monkeypatch.setattr("src.config.system_protector", lambda: FailingProtector())
    path = tmp_path / "config.json"
    raw = '{"anilist_access_token":"legacy-test-token","theme":"oled"}'
    path.write_text(raw, encoding="utf-8")
    cfg = ConfigManager(path)
    assert cfg.data.anilist_access_token == "legacy-test-token"
    assert cfg.credential_error
    assert path.read_text(encoding="utf-8") == raw


@pytest.mark.skipif(os.name != "nt", reason="Actual Windows DPAPI")
def test_corrupt_dpapi_has_credential_free_error():
    with pytest.raises(CredentialError) as error:
        WindowsProtector().unprotect(b"not-a-valid-credential-blob")
    assert "not-a-valid" not in str(error.value)


def test_logs_redact_registered_secrets_and_tracebacks(tmp_path):
    import logging
    from src.logger import SafeFormatter
    from src.core.activity import ActivityJournal
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.set(anilist_access_token="private-token-in-error", anilist_client_secret="private-client-secret-in-error")
    record = logging.LogRecord("test", logging.ERROR, "", 1, "Failed: %s %s",
                               ("private-token-in-error", "private-client-secret-in-error"), None)
    formatted = SafeFormatter().format(record)
    assert "private-token-in-error" not in formatted
    assert "private-client-secret-in-error" not in formatted
    journal = ActivityJournal(tmp_path / "activity.json")
    journal.add("Error", "Bearer private-token-in-error client private-client-secret-in-error")
    text = journal.path.read_text(encoding="utf-8")
    assert "private-token-in-error" not in text
    assert "private-client-secret-in-error" not in text
