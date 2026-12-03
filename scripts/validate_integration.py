"""Validate a developer package; printing a hash does not grant installation trust."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.integrations import validate, digest

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scripts/validate_integration.py package.json")
    path = Path(sys.argv[1])
    if path.stat().st_size > 16000:
        raise SystemExit("Package exceeds 16 KB")
    try:
        package = validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
    print(f"Valid schema: {package['id']} {package['version']}\nSHA-256: {digest(package)}")
