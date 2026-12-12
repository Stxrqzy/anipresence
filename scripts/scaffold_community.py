"""Generate local repository and documentation scaffolds; never publish."""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from anipresence_sdk.templates import TEMPLATES, create
from build_sdk_docs import build as build_docs


def scaffold(output):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a new scaffold output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".community-stage-", dir=output.parent))
    try:
        shutil.copytree(ROOT / "community/anipresence-extensions", stage / "anipresence-extensions")
        template = stage / "anipresence-extension-template"
        create(template)
        for name in TEMPLATES:
            create(template / "examples" / name, name, "example-"+name)
        build_docs(stage / "sdk-docs")
        shutil.copyfile(ROOT / "community/docs-pages.yml", stage / "sdk-pages-workflow.yml")
        os.rename(stage, output)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"directory": str(output), "repositories": ["anipresence-extensions", "anipresence-extension-template"],
            "templates": list(TEMPLATES), "documentation": "sdk-docs/1.0.0", "published": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(scaffold(args.output)))
