"""Run full-window Qt regressions in isolated processes (native Qt stability)."""
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    nodes = sys.argv[1:] or [
        f"tests/{filename}::{node.name}"
        for filename in ("test_ui_effects.py", "test_settings_features.py")
        for node in ast.parse((ROOT / "tests" / filename).read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
    failures = []
    for name in nodes:
        target = name if "::" in name else f"tests/test_ui_effects.py::{name}"
        result = subprocess.run([sys.executable, "-m", "pytest", target, "-q"],
                                cwd=ROOT, capture_output=True, text=True, timeout=120)
        print(f"{'PASS' if result.returncode == 0 else 'FAIL'} {name}", flush=True)
        if result.returncode:
            failures.append(name)
            print(result.stdout + result.stderr, flush=True)
    print(f"{len(nodes)-len(failures)}/{len(nodes)} isolated window checks passed.", flush=True)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
