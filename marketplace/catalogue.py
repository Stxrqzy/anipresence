"""Build public product metadata from the shipped catalogue and signed GitHub Pages feeds."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from anipresence_sdk.community import STABLE, CREATIVE
from anipresence_sdk.packages import read_package
from anipresence_sdk.trust import MAX_REGISTRY, authorize_package, verify
from anipresence_sdk.validation import version
from src import __version__
from src.core.creative import builtins, encode
from src.core.extension_registry import check_package_url, download_https, sources
from src.core.integrations import registry, sdk_package
from src.core.marketplace import SOURCE, verify_creative
from src.ui.extension_catalogue import domains, LEGACY
from src.fonts import register_fonts
from previews import render

PUBLIC = Path(__file__).parent / "public"
AUTHORITY = sources()[SOURCE]


def published_dates(checkout):
    """Package dates come from the first immutable Pages commit, never a renewal."""
    if not checkout:
        return {"animex-1.0.0.apext": "2026-12-12", "reanime-1.0.0.apext": "2026-12-13"}
    history = subprocess.check_output([
        "git", "-C", str(checkout), "log", "--diff-filter=A", "--format=@%as",
        "--name-only", "origin/registry-published", "--", "site/packages",
    ], text=True)
    dates = {}
    for line in history.splitlines():
        if line.startswith("@"):
            date = line[1:]
        elif line.startswith("site/packages/"):
            dates[Path(line).name] = date
    return dates


def feed(url, transport=download_https):
    root = dict(AUTHORITY, url=url)
    verified = verify(transport(url, MAX_REGISTRY), root["keys"])
    if verified["payload"]["channel"] != "stable":
        raise ValueError("Only stable catalogues may be published")
    for entry in verified["payload"]["packages"]:
        check_package_url(root, entry)
    return verified


def signed_products(verified, creative=False, transport=download_https):
    def read(record):
        raw = transport(record["url"], record["size"])
        if creative:
            product = verify_creative(raw, record, verified)
            return content(product, raw, False)
        package = read_package(raw, record["sha256"])
        if authorize_package(verified, package) != record:
            raise ValueError("Registry identity mismatch")
        item = sdk_package(package["manifest"], package["rules"])
        return extension(item, record["publisher"], package["files"]["icon.png"],
                         package["files"]["CHANGELOG.md"].decode("utf-8")[:6000], raw)

    valid = [r for r in verified["payload"]["packages"] if (r["id"], "*") not in verified["revoked"]
             and (r["id"], r["version"]) not in verified["revoked"]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(read, valid))


def extension(item, publisher, icon, changelog, raw=None):
    bundled = raw is None
    domains_list = domains(item)
    if bundled:
        permissions = ["Read page metadata", "Read playback state"]
    else:
        manifest = item["rules"]["manifest"]
        permissions = manifest["permissions"]["capabilities"]
        domains_list = domains_list + manifest["permissions"].get("embedded_domains", [])
    description = item["description"].split(" Trusted built-in")[0]
    details = description
    if bundled:
        details += " Included with AniPresence. Enable or restore it in Extensions. New detector code ships with desktop updates."
    if item["id"] in LEGACY:
        details += " Legacy adapter: service availability is unverified."
    return dict(kind="extension", id=item["id"], version=item["version"], name=item["name"],
                publisher=publisher, bundled=bundled, official=bundled,
                description=description, details=details, changelog=changelog,
                compatibility=f"AniPresence {item['min_app']} – {item['max_app']} · Bridge {item['min_extension']}+",
                permissions=permissions, websites=domains_list, updated=None,
                _data=item, _icon=icon, _file=raw)


def content(item, raw, official):
    kind = item["kind"]
    details = {"theme": "Changes the app palette and illustrated header and sidebar.",
               "preset": "Opens in Presence Designer. Review the activity, timer and buttons before applying.",
               "layout": "Changes which sections are shown on your dashboard, their order and display preferences."}
    return dict(kind=kind, id=item["id"], name=item["name"], version=item["version"], publisher=item["publisher"],
                description=item["description"], details=details[kind], official=official, bundled=False,
                changelog=item["description"], compatibility="AniPresence 4.2.0+ · content format 1",
                websites=[], permissions=[{"theme":"Appearance", "preset":"Discord activity formatting",
                                            "layout":"Dashboard configuration"}[kind]],
                _file=raw, _data=item["data"], _icon=None, updated=None)


def local_products():
    for (identity, _), row in registry().items():
        if not row.get("official") or row["revoked"] or identity == "official-custom-sites":
            continue
        icon = (ROOT/"assets"/"integrations"/"icons"/(identity+".svg")).read_bytes()
        yield extension(row["package"], "stxrqzy", icon, row["package"]["description"])
    for item in builtins():
        yield content(item, encode(item), True)


def assemble(output, products, dates):
    groups = defaultdict(list)
    for product in products:
        groups[(product["kind"], product["id"])].append(product)
    publishers, items = {}, []
    for folder in ("packages", "icons", "previews"):
        (output/folder).mkdir()
    for (kind, identity), rows in sorted(groups.items()):
        rows.sort(key=lambda p: version(p["version"]), reverse=True)
        item = dict(rows[0])
        if len({(r["publisher"], r["official"]) for r in rows}) != 1 or len({r["version"] for r in rows}) != len(rows):
            raise ValueError("Conflicting product authority or version: "+identity)
        publisher = item["publisher"]
        # Only the maintainer's verified GitHub account has a curated badge.
        maintain = publisher == "stxrqzy"
        handle = "Stxrqzy" if maintain else publisher
        publishers[publisher] = dict(name=handle, github="https://github.com/"+handle, verified=maintain,
                                     avatar="https://avatars.githubusercontent.com/"+("u/115488180" if maintain else handle))
        slug = kind+"-"+identity
        def updated(row):
            if row["bundled"]:
                # RetroCrush 1.1 predates the Netflix 1.1 adapter.
                if identity == "retrocrush-episodes":
                    return {"1.0.0": "2026-12-03", "1.1.0": "2026-12-03", "1.2.0": "2026-12-12"}.get(row["version"])
                if identity == "official-netflix" and row["version"] == "1.1.0":
                    return "2026-12-13"
                return "2026-12-12" if row["version"] == "1.0.1" else None
            if row["official"]:
                # First .apcontent release, shipped with desktop 4.2.0.
                return "2026-12-18" if row["version"] == "1.0.0" else None
            filename = (identity+"-"+row["version"]+".apext" if kind == "extension"
                        else slug+"-"+row["version"]+".apcontent")
            return dates.get(filename)
        item["updated"] = updated(item)
        item["history"] = [dict(version=r["version"], changelog=r["changelog"], updated=updated(r)) for r in rows]
        package = item.pop("_file")
        icon = item.pop("_icon")
        data = item.pop("_data")
        item.update(download=None, sha256=None)
        if package is not None:
            suffix = ".apext" if kind == "extension" else ".apcontent"
            filename = (identity if kind == "extension" else slug)+"-"+item["version"]+suffix
            item["download"] = "/packages/"+filename
            item["sha256"] = hashlib.sha256(package).hexdigest()
            (output/"packages"/filename).write_bytes(package)
        preview = output/"previews"/(slug+".webp")
        icon_path = output/"icons"/(slug+".png")
        render(item, data, icon, preview, icon_path)
        item.update(icon="/icons/"+icon_path.name, screenshots=["/previews/"+preview.name])
        items.append(item)
    return items, publishers


def build(include_content=False, checkout=None):
    app = QApplication.instance() or QApplication([])
    register_fonts()
    verified = feed(STABLE)
    products = list(local_products()) + signed_products(verified)
    authority = {k: verified["payload"][k] for k in ("issued", "sequence", "expires")}
    if include_content:
        signed = feed(CREATIVE)
        products += signed_products(signed, True)
        authority["creative"] = {k: signed["payload"][k] for k in ("issued", "sequence", "expires")}
    PUBLIC.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PUBLIC.parent) as folder:
        out = Path(folder)
        items, publishers = assemble(out, products, published_dates(checkout))
        data = dict(desktop=__version__, items=items, publishers=publishers, registry=authority)
        (out/"catalogue.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        for child in out.iterdir():
            dest = PUBLIC/child.name
            if child.is_dir():
                if dest.is_dir():
                    shutil.rmtree(dest)
                shutil.copytree(child, dest)
            else:
                child.replace(dest)
    print(f"{len(items)} products · stable #{authority['sequence']} valid until "
          f"{datetime.fromtimestamp(authority['expires'], timezone.utc).date()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--creative", action="store_true", help="Require the separately signed creative feed")
    parser.add_argument("--registry", type=Path, help="Registry checkout with full origin/registry-published history")
    args = parser.parse_args()
    build(args.creative, args.registry)
