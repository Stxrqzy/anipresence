"""Run full-window Qt regressions in isolated processes (native Qt stability)."""
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "tests/test_ui_effects.py"
    nodes = sys.argv[1:] or [node.name for node in ast.parse(source.read_text(encoding="utf-8")).body
                            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
    failures = []
    for name in nodes:
        result = subprocess.run([sys.executable, "-m", "pytest", f"tests/test_ui_effects.py::{name}", "-q"],
                                cwd=ROOT, capture_output=True, text=True, timeout=120)
        print(f"{'PASS' if result.returncode == 0 else 'FAIL'} {name}", flush=True)
        if result.returncode:
            failures.append(name)
            print(result.stdout + result.stderr, flush=True)
    print(f"{len(nodes)-len(failures)}/{len(nodes)} isolated window checks passed.", flush=True)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
