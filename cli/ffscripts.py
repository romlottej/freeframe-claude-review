#!/usr/bin/env python3
"""Print the render scripts one Fix-now run may start: those of the project of the video it fixes.

ffscripts.py PACKAGE -> one absolute path per line. The project is the `cd DIR` of the recipe in links.json.
"""
import json
import os
import re
import sys
from pathlib import Path

BASE = Path(os.environ.get("REVIEW_ROOT", "/srv/review"))
ROOT = BASE / "packages"
WORK = BASE / "projects"
NAMES = re.compile(r"(render|comp|still|make|build)[A-Za-z0-9_.-]*\.sh")


def scripts(package: Path, links: dict, work: Path = WORK) -> list[Path]:
    asset = json.loads((package / "package.json").read_text())["asset"]["id"]
    m = re.match(r"cd (\S+) &&", (links.get(str(asset)) or {}).get("recipe") or "")
    if not m:
        return []
    project = Path(m[1]).resolve()
    if work.resolve() not in project.parents or not project.is_dir():
        return []
    return sorted(p for p in project.iterdir()
                  if NAMES.fullmatch(p.name) and p.is_file() and not p.is_symlink())


if __name__ == "__main__":
    for path in scripts(ROOT / sys.argv[1], json.loads((ROOT / "links.json").read_text())):
        print(path)
