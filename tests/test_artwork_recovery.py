"""Visible images recover even when the show's cached metadata is still fresh."""
import json
import time
from types import SimpleNamespace

import requests
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from src.anime.tmdb import TMDBClient
from test_ui_effects import make_window


def wait_for(predicate):
    deadline = time.monotonic() + 6
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(25)
    assert predicate()


def test_details_recovers_logo_and_distinct_stills_on_scroll(make_window, monkeypatch, tmp_path):
    def cached(**fields):
        return {"at": time.time() - 172800, "value": fields}

    logo = TMDBClient.image("/logo.png")
    banner = TMDBClient.image("/banner.png")
    stills = {n: TMDBClient.image(f"/still-{n}.png") for n in range(1, 31)}
    entries = {"anime:42": cached(title_logo=logo, backdrop=banner)}
    entries.update({f"anime:42:episode:{n}": cached(episode_art=url, episode_title=f"Chapter {n}")
                    for n, url in stills.items()})
    (tmp_path / "tmdb.json").write_text(json.dumps({"version": 3, "entries": entries}))
    files = {}
    for i, url in enumerate([logo, banner, *stills.values()]):
        image = QImage(160, 90, QImage.Format_ARGB32)
        image.fill(0xff55aa00 + i)
        path = tmp_path / f"{i}.png"
        assert image.save(str(path))
        files[url] = path.read_bytes()
    calls = []

    def download(_, url, **kwargs):
        calls.append(url)
        return SimpleNamespace(content=files[url], raise_for_status=lambda: None)

    monkeypatch.setattr(requests.Session, "get", download)
    app, window = make_window(smooth_animations=False, tmdb_credential="test", cover_source="anilist")
    path = window._cover_cache_path(banner)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(files[banner])
    window.resize(1240, 780)
    window.show()
    window._open_anime({"title": "Feature", "anilist_id": 42, "episodes": 30, "progress": 30})
    page = window._details
    app.processEvents()
    page.ensureWidgetVisible(page.cards[0][1])

    def recovered(number):
        still = page.cards[number-1][1]
        return (still.url == stills[number] and not still.pixmap().isNull() and not still.using_fallback
                and still.pixmap().toImage().pixelColor(0, 0).blue() == number+1)

    wait_for(lambda: page.logo.isVisible() and recovered(1) and recovered(2))
    assert page.logo.url == logo and page.title.isHidden()
    assert stills[30] not in calls and banner not in calls
    page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
    wait_for(lambda: recovered(30))
    assert len(calls) == len(set(calls)) and set(calls) <= files.keys()
