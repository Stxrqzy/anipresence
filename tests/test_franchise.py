from src.anime.franchise import story_order, release_key, load_franchise, _cache


def test_story_order_uses_prequels_and_survives_cycles():
    nodes={1:{"anilist_id":1,"season_year":2020},2:{"anilist_id":2,"season_year":2010},3:{"anilist_id":3}}
    assert sorted(nodes,key=lambda n:release_key(nodes[n])) == [2,1,3]
    assert story_order(nodes,[(1,2,"SEQUEL"),(2,1,"PREQUEL")]) == [1,2,3]
    assert set(story_order(nodes,[(1,2,"SEQUEL"),(2,1,"SEQUEL")])) == set(nodes)


def test_franchise_traversal_is_bounded_filters_adult_and_caches(monkeypatch):
    _cache.clear();calls=[]
    def media(identity,adult=False):
        return {"id":identity,"type":"ANIME","isAdult":adult,"title":{"romaji":f"Anime {identity}"}}
    def query(self,document,variables):
        import re
        calls.append(document);result={}
        for alias,identity in re.findall(r"(m\d+): Media\(id:(\d+)",document):
            root=int(identity)
            result[alias]=dict(media(root),relations={"edges":[
                {"relationType":"SEQUEL","node":media(root+1)},
                {"relationType":"SIDE_STORY","node":media(99,True)},
                {"relationType":"CHARACTER","node":media(100)},
                {"relationType":"SEQUEL","node":dict(media(101),type="MANGA")},
            ]})
        return result
    monkeypatch.setattr("src.anime.franchise.AniListClient._query",query)
    result=load_franchise(1,True,limit=3)
    assert set(result["nodes"]) == {1,2,3}
    assert result["truncated"]
    assert len(calls) == 3
    assert all(",type:ANIME)" in document for document in calls)
    assert load_franchise(1,True,limit=3) == result
    assert len(calls) == 3
