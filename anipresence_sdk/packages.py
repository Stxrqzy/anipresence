"""Deterministic data-only packages and bounded archive verification."""
import hashlib
import io
import os
import re
import stat
import struct
import tempfile
import zipfile
from pathlib import Path

from .validation import ValidationError, read_json, validate

MAX_ARCHIVE = 4_000_000
MAX_EXPANDED = 8_000_000
MAX_FILE = 512_000
MAX_FILES = 128
REQUIRED = {"manifest.json", "rules.json", "README.md", "LICENSE.txt", "CHANGELOG.md", "icon.png"}
ROOT_FILES = REQUIRED
FIXTURE_NAME = re.compile(r"fixtures/[a-z0-9][a-z0-9_-]{0,63}\.json\Z")


def allowed_name(name):
    return isinstance(name, str) and (name in ROOT_FILES or bool(FIXTURE_NAME.fullmatch(name)))


def _png(raw):
    if len(raw) < 33 or not raw.startswith(b"\x89PNG\r\n\x1a\n") or raw[12:16] != b"IHDR":
        raise ValidationError("Extension icon must be PNG")
    width, height = struct.unpack(">II", raw[16:24])
    if not 1 <= width <= 512 or not 1 <= height <= 512:
        raise ValidationError("Extension icon dimensions exceed 512 pixels")


def validate_files(files):
    if not isinstance(files, dict) or not REQUIRED <= set(files) or len(files) > MAX_FILES:
        raise ValidationError("Incomplete package or too many files")
    if any(not allowed_name(name) for name in files):
        raise ValidationError("Package contains an unsupported path or executable file")
    if any(not isinstance(raw, bytes) or len(raw) > MAX_FILE for raw in files.values()) or sum(map(len, files.values())) > MAX_EXPANDED:
        raise ValidationError("Package contents exceed the resource limit")
    manifest, rules = validate(read_json(files["manifest.json"]), read_json(files["rules.json"]))
    _png(files["icon.png"])
    for name, raw in files.items():
        if name.endswith((".md", ".txt")):
            try:
                raw.decode("utf-8")
            except UnicodeError as exc:
                raise ValidationError("Documentation must be UTF-8") from exc
        elif name.startswith("fixtures/"):
            read_json(raw, MAX_FILE)
    return manifest, rules


def read_package(raw, expected_digest=None):
    if not isinstance(raw, bytes) or len(raw) > MAX_ARCHIVE:
        raise ValidationError("Package exceeds the download limit")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_digest is not None and digest != expected_digest:
        raise ValidationError("Package SHA-256 does not match trusted metadata")
    files, expanded, names = {}, 0, set()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES:
                raise ValidationError("Package has too many archive entries")
            for info in entries:
                name = info.filename
                mode = info.external_attr >> 16
                if (not allowed_name(name) or info.orig_filename != name or name.casefold() in names or info.is_dir()
                        or info.flag_bits & 1 or stat.S_ISLNK(mode)
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                    raise ValidationError("Unsafe, duplicate or unsupported archive entry")
                names.add(name.casefold())
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValidationError("Unsupported archive compression")
                expanded += info.file_size
                if (info.file_size > MAX_FILE or expanded > MAX_EXPANDED
                        or info.file_size > max(4096, info.compress_size*100)):
                    raise ValidationError("Archive expansion exceeds the resource limit")
                with archive.open(info) as stream:
                    content = stream.read(MAX_FILE+1)
                if len(content) != info.file_size or len(content) > MAX_FILE:
                    raise ValidationError("Archive entry size mismatch")
                files[name] = content
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as exc:
        raise ValidationError("Invalid extension archive") from exc
    manifest, rules = validate_files(files)
    return {"manifest": manifest, "rules": rules, "files": files, "sha256": digest, "size": len(raw)}


def read_folder(path):
    root = Path(path).resolve()
    if not root.is_dir():
        raise ValidationError("Extension folder does not exist")
    files = {}
    for name in sorted(ROOT_FILES):
        candidate = root / name
        if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size > MAX_FILE:
            raise ValidationError("Missing, linked or oversized package file: "+name)
        files[name] = candidate.read_bytes()
    fixture_root = root / "fixtures"
    if fixture_root.is_symlink():
        raise ValidationError("Fixture directory must not be a link")
    if fixture_root.is_dir():
        for candidate in sorted(fixture_root.iterdir()):
            name = "fixtures/"+candidate.name
            if not allowed_name(name) or candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size > MAX_FILE:
                raise ValidationError("Unsupported fixture file")
            files[name] = candidate.read_bytes()
            if len(files) > MAX_FILES:
                raise ValidationError("Too many fixture files")
    validate_files(files)
    return files


def build(files):
    validate_files(files)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.create_system = 3
            archive.writestr(info, files[name], compresslevel=9)
    raw = output.getvalue()
    read_package(raw)
    return raw


def atomic_write(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".extension-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def extract_verified(package, parent):
    """Create a fresh staging directory. The caller owns activation/cleanup."""
    # Revalidate data at this API boundary; callers cannot smuggle paths through
    # a dictionary that merely resembles read_package's return value.
    validate_files(package["files"])
    parent = Path(parent).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=".extension-stage-", dir=parent))
    try:
        for name, raw in package["files"].items():
            target = directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    except BaseException:
        import shutil
        shutil.rmtree(directory)
        raise
    return directory
