import pytest

from src.config import Config
from src.core.diagnostics import detection_report


@pytest.mark.parametrize("stage,expected", [
    ("browser", "Browser not connected"), ("no_tabs", "no tabs"),
    ("no_video", "No readable video"), ("unsupported", "not recognized"),
    ("unmatched", "no AniList match"), ("match_error", "AniList unavailable"),
    ("manual", "Manual"), ("paused", "paused"), ("matched", "working"),
    ("error", "failed"),
])
def test_stages_explain_failures(stage, expected):
    report = detection_report(Config(), {"stage": stage, "at": 100}, {}, {}, now=101)
    assert expected in report["title"]
    assert report["hint"]


def test_channels_are_independent_and_do_not_claim_extension_browser_identity():
    cfg = Config(browser="edge", rpc_broadcast="both", discord_application_id="123")
    report = detection_report(cfg, {"stage": "matched", "source": "Extension", "at": 100},
        {}, {"discord": {"ok": True, "at": 100}, "vencord": {"ok": False, "at": 100}}, now=101)
    assert report["rows"]["Browser"] == "Extension browser"
    assert "acknowledged" in report["rows"]["Discord RPC"]
    assert "Unreachable" in report["rows"]["Vencord"]
    cfg.rpc_enabled = False
    assert detection_report(cfg, {}, {}, {})["rows"]["Discord RPC"] == "Presence disabled"


def test_stale_low_confidence_missing_id_and_suppression():
    cfg = Config()
    report = detection_report(cfg, {"stage": "matched", "confidence": 20, "at": 100,
        "suppression": "Presence is hidden while playback is paused."}, {}, {}, now=101)
    assert "confidence" in report["hint"]
    assert "hidden" in report["hint"]
    assert "Missing Application ID" in report["rows"]["Discord RPC"]
    report = detection_report(cfg, {"stage": "matching", "at": 100}, {}, {}, now=200)
    assert "stale" in report["title"]
