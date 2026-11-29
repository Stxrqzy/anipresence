from src.anime.skip import load_intervals


def test_skip_uses_explicit_mal_link_and_rejects_other_duration(monkeypatch):
    import json
    class Client:
        def __init__(self):
            self._session = type("Session", (), {"close": lambda self: None})()
        def _query(self, query, variables):
            assert variables == {"id": 20}
            return {"Media": {"id": 20, "idMal": 99, "episodes": 220}}
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def raise_for_status(self): pass
        def iter_content(self, size):
            yield json.dumps({"results": [
                {"interval": {"startTime": 1, "endTime": 91}, "episodeLength": 1440, "skipType": "op", "skipId": "one"},
                {"interval": {"startTime": 1, "endTime": 91}, "episodeLength": 1500, "skipType": "op", "skipId": "wrong"},
                {"interval": {"startTime": 0, "endTime": 1440}, "episodeLength": 1440, "skipType": "recap", "skipId": "whole"},
            ]}).encode()
    def get(url, **kwargs):
        assert url == "https://api.aniskip.com/v2/skip-times/99/1"
        return Response()
    monkeypatch.setattr("src.anime.skip.AniListClient", Client)
    monkeypatch.setattr("src.anime.skip.requests.get", get)
    result = load_intervals(20, 1, 1440)
    assert [r["id"] for r in result] == ["one"]
