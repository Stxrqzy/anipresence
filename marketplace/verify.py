"""Compare a deployed build with public assets without crediting any engagement."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

import requests

PUBLIC = Path(__file__).resolve().parent / "public"
sys.path.insert(0, str(PUBLIC.parents[1]))
from anipresence_sdk.community import MARKETPLACE


def check(path, method="GET", expected=200, **kwargs):
    response = requests.request(method, MARKETPLACE + path, timeout=(8, 25), allow_redirects=False, **kwargs)
    assert response.status_code == expected, (path, response.status_code)
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"], path
    return response


def asset(file):
    relative = file.relative_to(PUBLIC).as_posix()
    result = check("/" if relative == "index.html" else "/" + relative)
    assert result.content == file.read_bytes(), relative


def package(item):
    path = "/api/download/" + item["kind"] + "/" + item["id"]
    response = check(path, "HEAD", 404 if item["bundled"] else 200)
    if item["bundled"]:
        assert not item["download"]
    else:
        raw = (PUBLIC / item["download"].lstrip("/")).read_bytes()
        assert response.headers["X-Content-SHA256"] == item["sha256"] == hashlib.sha256(raw).hexdigest(), path


if __name__ == "__main__":
    items = json.loads((PUBLIC / "catalogue.json").read_bytes())["items"]
    files = [p for p in PUBLIC.rglob("*") if p.is_file() and p.parent.name != "packages"]
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(asset, files))
        list(pool.map(package, items))
    assert {i["kind"]+"/"+i["id"] for i in items} == check("/api/stats").json()["items"].keys()
    assert check("/api/me").json() == {"user": None}
    check("/api/moderation", expected=401)
    check("/api/installed", "POST", 403, json={}, headers={"Origin": MARKETPLACE})
    check("/api/auth/challenge", "POST", 403, json={"login": "test"}, headers={"Origin": "https://example.org"})
    check("/api/profiles/stxrqzy")
    sample = next(i for i in items if i["download"])
    check(sample["download"], expected=404)
    check("/api/reviews/"+sample["kind"]+"/"+sample["id"])
    print(f"Matched {len(files)} public assets and {len(items)} package routes; API and origin checks passed.")
