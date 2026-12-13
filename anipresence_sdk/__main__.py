"""CLI entry point: python -m anipresence_sdk (anipresence-ext equivalent)."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from . import __version__
from .community import DOCS, LINKS, STABLE
from .packages import MAX_ARCHIVE, atomic_write, build, read_folder, read_package, validate_files
from .runtime import Runtime
from .templates import TEMPLATES, create
from .testing import run
from .validation import ValidationError


def load(path):
    path = Path(path)
    if path.is_dir():
        return read_folder(path)
    if not path.is_file() or path.stat().st_size > MAX_ARCHIVE:
        raise ValidationError("Package is missing or oversized")
    return read_package(path.read_bytes())["files"]


def emit(value, machine):
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=None if machine else 2), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="anipresence-ext", description="AniPresence Plugin SDK "+__version__,
                                     epilog=f"SDK guide: {DOCS} · Run 'anipresence-ext resources' for community links.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    resources = sub.add_parser("resources", help="Show documentation, support and submission links")
    resources.add_argument("--json", action="store_true")
    for command in ("init", "validate", "test", "dev", "build", "package", "inspect", "prepare"):
        item = sub.add_parser(command)
        item.add_argument("path", type=Path)
        item.add_argument("--json", action="store_true", help="Machine-readable output")
        if command == "init":
            item.add_argument("--template", choices=TEMPLATES, default="minimal")
            item.add_argument("--id", default="example-anime")
            item.add_argument("--domain", default="anime.example.com")
        if command in {"build", "package", "prepare"}:
            item.add_argument("--output", type=Path, required=True)
        if command == "dev":
            item.add_argument("--watch", action="store_true", help="Emit validated snapshots when local files change; Ctrl+C stops")
    args = parser.parse_args(argv)
    try:
        if args.command == "resources":
            emit({**LINKS, "Stable registry": STABLE}, args.json)
            return 0
        if args.command == "init":
            emit(create(args.path, args.template, args.id, args.domain), args.json)
            return 0
        files = load(args.path)
        if args.command == "prepare":
            from .submission import prepare
            emit(prepare(files, args.output), args.json)
            return 0
        manifest, rules = validate_files(files)
        if args.command == "test":
            result = run(files)
            emit(result, args.json)
            return 0 if result["passed"] else 1
        if args.command in {"build", "package"}:
            result = run(files)
            if not result["passed"]:
                raise ValidationError("Packaging requires at least one passing fixture and no failures")
            raw = build(files)
            atomic_write(args.output, raw)
            emit({"path": str(args.output.resolve()), "id": manifest["id"], "version": manifest["version"],
                  "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "fixtures": result["count"]}, args.json)
        elif args.command == "inspect":
            emit({"manifest": manifest, "collection_plan": Runtime(manifest, rules).collection_plan(),
                  "files": sorted(files), "trust": "Not established by inspection"}, args.json)
        elif args.command == "dev":
            previous = None
            while True:
                try:
                    current = load(args.path)
                    raw = build(current)
                    digest = hashlib.sha256(raw).hexdigest()
                    if digest != previous:
                        result = run(current)
                        emit({"event": "validated" if result["passed"] else "fixture-failure",
                              "sha256": digest, "tests": result,
                              "activation": "Explicit desktop development import required"}, args.json)
                        previous = digest
                except (ValueError, OSError) as exc:
                    emit({"event": "error", "error": str(exc)[:300]}, args.json)
                    if not args.watch:
                        return 1
                if not args.watch:
                    return 0 if result["passed"] else 1
                time.sleep(1)
        else:
            emit({"valid": True, "id": manifest["id"], "version": manifest["version"], "sdk": __version__}, args.json)
        return 0
    except (ValueError, OSError) as exc:
        emit({"error": str(exc)[:500], "command": args.command}, args.json)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
