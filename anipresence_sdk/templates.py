"""Five offline-tested starting points; example domains are not live adapters."""
import base64
from pathlib import Path

from .community import CONTRIBUTE, DOCS, TEMPLATE
from .validation import ValidationError, canonical, domain, validate

TEMPLATES = ("minimal", "html5", "url", "spa", "advanced")
# A local 1x1 PNG; no downloaded artwork or claimed site branding.
ICON = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")


def template(name, identity="example-anime", host="anime.example.com", *,
             display_name=None, author=None, watch_path="/watch/", embedded_domain=None):
    if name not in TEMPLATES:
        raise ValidationError("Unknown template")
    domain(host)
    manifest = {
        "schema": 1, "id": identity, "name": "Example anime extension", "version": "1.0.0",
        "description": "Offline "+name+" template. Replace example selectors and fixtures for your anime site.",
        "author": "Your publisher name", "license": "MIT", "homepage": "https://"+host,
        "rules": "rules.json", "icon": "icon.png",
        "compatibility": {"app_min": "4.0.0", "app_max": "4.99.99", "bridge_min": "2.0.0", "sdk": 1},
        "permissions": {"domains": [host], "capabilities": ["anime.detect"]}}
    title = {"source": "title", "transforms": [
        {"op": "regex", "pattern": r"^(.*?) Episode \d", "group": 1}, {"op": "trim"}]}
    episode = {"source": "title", "transforms": [
        {"op": "regex", "pattern": r"Episode (\d+(?:\.\d+)?)", "group": 1}]}
    rules = {"schema": 1, "title": [title], "episode": [episode], "confidence": .85,
             "when": [{"source": "path", "op": "starts_with", "value": "/watch/"}]}
    html = "<title>Example Anime Episode 12.50 | Example</title>"
    url = "https://"+host+"/watch/example-anime?ep=12.50"
    players = []
    if name == "html5":
        if (not watch_path.startswith("/") or watch_path.startswith("//")
                or any(c in watch_path for c in "?#\\") or any(c.isspace() for c in watch_path)):
            raise ValidationError("Use only a watch path, such as /watch/ or /episodes/ (no query or fragment).")
        rules["when"][0]["value"] = watch_path
        url = "https://"+host+watch_path+"example-anime"
        if embedded_domain:
            manifest["permissions"]["embedded_domains"] = [domain(embedded_domain)]
        manifest["permissions"]["capabilities"] += ["document.read", "player.read"]
        rules.update(title=[{"source": "selector", "key": "h1"}, title],
                     episode=[{"source": "selector", "key": "[data-episode-number]",
                               "attribute": "data-episode-number"}, episode], players=["video"])
        html += '<h1>Example Anime</h1><div data-episode-number="12.50"></div><video></video>'
        players = [{"id": "main", "position": 60, "duration": 1440, "paused": False, "rate": 1}]
    elif name == "url":
        rules.update(title=[{"source": "path", "transforms": [
            {"op": "regex", "pattern": r"/watch/([^/]+)/", "group": 1}, {"op": "slug"}]}],
            episode=[{"source": "path", "transforms": [
                {"op": "regex", "pattern": r"/episode-([^/]+)$", "group": 1}, {"op": "number"}]}])
        url = "https://"+host+"/watch/Example-Anime/episode-12.50"
        html = "<title>Player</title>"
    elif name == "spa":
        manifest["permissions"]["capabilities"] += ["document.read", "player.read"]
        rules.update(title=[{"source": "selector", "key": "h1"}, title],
            episode=[{"source": "selector", "key": '[data-episode-number][aria-current="true"]',
                      "attribute": "data-episode-number"}, {"source": "query", "key": "ep"}], players=["video"])
        html = '<title>Example Anime Episode 11 | Stale title</title><h1>Example Anime</h1>'
        html += '<button data-episode-number="12.50" aria-current="true">Selected</button><video></video>'
        players = [{"id": "spa-player", "position": 20, "duration": 1440, "paused": True, "rate": 1}]
    elif name == "advanced":
        manifest["permissions"]["capabilities"] += ["metadata.read", "player.read"]
        manifest["permissions"]["embedded_domains"] = ["player.example.com"]
        manifest["settings"] = {"title_suffix": {"type": "string", "title": "Fallback title", "default": "Example Anime"}}
        rules.update(title=[{"source": "metadata", "key": "partOfSeries.name"}, title,
                            {"source": "setting", "key": "title_suffix"}],
                     episode=[{"source": "metadata", "key": "episodeNumber"}, episode],
                     episode_title=[{"source": "metadata", "key": "name"}],
                     anilist_id=[{"source": "query", "key": "anilist"}], players=["video"])
        html = '<title>Player</title><script type="application/ld+json">{"partOfSeries":{"name":"Example Anime"},'
        html += '"episodeNumber":"12.50","name":"A New Beginning"}</script>'
        url += "&anilist=12345"
        players = [{"id": "embed", "frame_url": "https://player.example.com/embed/1",
                    "position": 45, "duration": 1440, "paused": False, "rate": 1.5}]
    if display_name:
        manifest["name"] = display_name
    if author:
        manifest["author"] = author
    validate(manifest, rules)
    expected = {"title": "Example Anime", "episode": "12.50"}
    if name == "advanced":
        expected.update(anilist_id=12345, episode_title="A New Beginning")
    fixture = {"schema": 1, "url": url, "html": html, "players": players, "expected": expected}
    negative = {"schema": 1, "url": "https://unrelated.example.com/watch/example",
                "html": html, "expected": None}
    readme = f"""# {manifest['name']}

[AniPresence Plugin SDK 1.0.0]({DOCS}) `{name}` starter · [GitHub template]({TEMPLATE}).
This uses synthetic fixtures and example domains, not a verified live website.

1. Replace the manifest identity, author, homepage and explicit domains.
2. Adjust rules using the versioned SDK schemas. Only declare needed capabilities.
3. Add sanitized fixtures: no cookies, access tokens, private pages or personal data.
4. Run `python -m anipresence_sdk validate .` and `python -m anipresence_sdk test .`.
5. Run `python -m anipresence_sdk package . --output extension.apext`.
6. Prepare a local handoff with `anipresence-ext prepare . --output ../submission`
   and follow the [community contribution guide]({CONTRIBUTE}).

Rules have ordered fallbacks and short regex deadlines. Decimal/special episode
labels stay strings and do not automatically become AniList integer progress.
SPA rules are evaluated against each fresh snapshot; stale title fallbacks should
come after live selected-episode metadata.

Permissions: {', '.join(manifest['permissions']['capabilities'])}.
Developer packages are untrusted until explicitly enabled locally. A package
does not become official or verified by declaring an author or homepage.
"""
    license_text = """MIT License

Copyright (c) Extension contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
    return {"manifest.json": canonical(manifest)+b"\n", "rules.json": canonical(rules)+b"\n",
            "icon.png": ICON, "README.md": readme.encode(), "LICENSE.txt": license_text.encode(),
            "CHANGELOG.md": b"# Changelog\n\n## 1.0.0\n\nInitial declarative extension and synthetic fixtures.\n",
            "fixtures/example.json": canonical(fixture)+b"\n",
            "fixtures/unrelated-domain.json": canonical(negative)+b"\n"}


def create(path, name="minimal", identity="example-anime", host="anime.example.com", **options):
    from .scaffolding import repository_files
    files = template(name, identity, host, **options)
    files.update(repository_files())
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False)
    for relative, content in files.items():
        target = path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return {"path": str(path.resolve()), "template": name, "id": identity}
