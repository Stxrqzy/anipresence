import json
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

from src.anime import recommendation_engine as engine
from src.anime.taste import rank_candidates


def entry(identity, **fields):
    return dict(anilist_id=identity,title="Example",genres=["Drama"],**fields)


library = [entry(1,status="COMPLETED",score=90,notes="do not send",url="https://private.example",
                 tags=[{"name":"Found Family"}]),entry(2,status="DROPPED"),entry(3,status="PLANNING")]
rows = [entry(i) for i in range(4,20)]
valid = {"id":8,"category":"theme","affinity":92,"reason":"You enjoy rich character development."}


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(engine,"recommendations",lambda *a:{"entries":rows})
    return engine.RecommendationEngine()


@pytest.mark.parametrize("reply",[[valid,valid],[dict(valid,id=1)],[dict(valid,id=90000)],
    [dict(valid,title="invented")],[dict(valid,affinity=True)],[],{},[dict(valid,reason="<img src='x'>")]])
def test_untrusted_response_falls_back(service,monkeypatch,reply):
    monkeypatch.setattr(engine,"call_gemini",lambda *a:(reply,"Connected"))
    result=service.generate("alice",library,{},True,"test")
    assert result["provider"]=="Local" and result["entries"]==rows


def test_api_account_cache_concurrency_disabled_and_privacy(service,monkeypatch):
    calls=[]
    def post(url,**kw):
        assert "test-only-secret" not in url and kw["headers"]["x-goog-api-key"]=="test-only-secret"
        assert not kw["json"]["store"] and "private.example" not in str(kw["json"]) and "do not send" not in str(kw["json"])
        calls.append(url)
        response=requests.Response()
        response.status_code=200
        response._content=json.dumps({"status":"completed","steps":[{"type":"model_output",
            "content":[{"type":"text","text":json.dumps([valid])}]}]}).encode()
        response._content_consumed=True
        return response
    monkeypatch.setattr(requests,"post",post)
    assert service.generate("alice",library,{},True)["provider"]=="Local"
    assert not calls
    def run(account):
        return service.generate(account,library,{},True,"test-only-secret")
    with ThreadPoolExecutor(4) as pool:
        results=list(pool.map(run,["alice"]*4+["bob"]))
    assert len(calls)==2
    assert all(result["entries"][0]["anilist_id"]==8 and result["provider"]=="Gemini + local" for result in results)
    service.clear("alice")
    assert run("alice")["provider"]=="Local"  # cooldown
    assert run("bob")["provider"]=="Gemini + local"
    assert len(calls)==2


@pytest.mark.parametrize("status",[400,401,403,429,500,None])
def test_errors_are_sanitized(service,monkeypatch,status):
    def post(*a,**kw):
        if not status:
            raise requests.Timeout("secret-test-key")
        response=requests.Response()
        response.status_code=status
        response._content_consumed=True
        return response
    monkeypatch.setattr(requests,"post",post)
    result=service.generate("a",library,{},True,"secret-test-key")
    assert "secret-test-key" not in str(result) and result["entries"]==rows


def test_tags_weights_votes_and_planning_are_local(service):
    prefs={"avoid_tags":["gore"],"feedback":{"5":{"vote":"watched"},"6":{"vote":"less"}}}
    items=[entry(4,tags=["Gore"]),entry(5),entry(6),entry(7),entry(8,tags=["Found Family"]),entry(8)]
    assert [r["anilist_id"] for r in rank_candidates(items,library,prefs)]==[8,7]
    prefs["weights"]={"themes":0}
    assert rank_candidates(items,library,prefs)[0]["anilist_id"]==7
    assert service.generate("a",library,{},True)["sections"]["Plan to watch"][0]["anilist_id"]==3


def test_feedback_invalidation_and_privacy_transition(service,monkeypatch):
    calls = []
    monkeypatch.setattr(engine, "call_gemini", lambda *a: calls.append(a) or ([valid], "Connected"))
    monkeypatch.setattr(engine, "recommendations", lambda lib, hide, prefs: {
        "entries":rank_candidates(rows, lib, prefs)})
    hidden = dict(entry(20, status="COMPLETED", score=100), is_adult=True, title="Hidden title")
    private_library = library+[hidden]
    result = service.generate("alice",private_library,{},True,"fake-key")
    assert result["provider"] == "Gemini + local" and "Hidden title" not in str(calls[0][2])
    prefs = {"feedback":{"8":{"vote":"hide"}}}
    next_result = service.generate("alice",private_library,prefs,True,"fake-key")
    assert all(r["anilist_id"] != 8 for r in next_result["entries"])
    assert len(calls) == 1
    # A queued task starts after the account or privacy epoch changed.
    result = service.generate("bob",library,{},True,"fake-key",allowed=lambda:False,enrich=True)
    assert result["provider"] == "Local" and len(calls) == 1


def test_portable_backup_excludes_gemini_credentials_and_opt_in(tmp_path):
    from src.config import ConfigManager
    from src.core.backup import create_backup, read_backup

    config = ConfigManager(tmp_path / "config.json")
    config.data.gemini_keys = {"alice":"only-test-gemini-key"}
    config.data.recommendation_settings = {"alice":{"enabled":True}}
    config.data.taste_profiles = {"alice":{"weights":{"studio":120}}}
    archive = tmp_path / "portable.anipresence"
    create_backup(config, tmp_path, archive)
    restored = read_backup(archive).manifest
    assert "only-test-gemini-key" not in str(restored)
    assert "recommendation_settings" not in restored["preferences"]
    assert restored["preferences"]["taste_profiles"] == config.data.taste_profiles
