"""Upload one of my renders to FreeFrame (project "Made by <AI>"), as a new version when the name exists."""
import argparse
import json
import os
import re
from pathlib import Path

import links

PROJECT = f"Made by {os.environ.get('REVIEW_AGENT_NAME', 'Claude')}"  # section B; section A = FreeFrame's "All videos" list (every project)
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


def is_video(p: Path) -> bool:
    return p.suffix.lower() in VIDEO_EXT and "Raw" not in p.parts and not p.name.startswith((".", "~"))


def find_new_videos(dirs, since: float) -> list[Path]:
    """Video files under `dirs` modified after `since` (a render's outputs). Never Raw/ footage."""
    out = set()
    for d in dirs:
        for p in Path(d).rglob("*"):
            if p.is_file() and is_video(p) and p.stat().st_mtime > since:
                out.add(p)
    return sorted(out)


def default_name(path: Path) -> str:
    return re.sub(r"[_-]v\d+$", "", Path(path).stem)


def push(path, ff=None, asset=None, project=PROJECT, source=None, recipe=None, links_path=links.LINKS,
         share_with=None):
    path = Path(path).resolve()
    if ff is None:
        from ffclient import FF, CONFIG_DIR
        ff = FF.from_config()
        if share_with is None:  # a recreated project must stay visible to the owner
            share_with = [json.loads((CONFIG_DIR / "owner.json").read_text())["id"]]
    name = asset or default_name(path)
    pid = ff.ensure_project(project, members=share_with)
    found = ff.find_asset(pid, name)
    aid, vid = ff.upload(path, pid, asset_id=found["id"] if found else None, asset_name=name)
    entry = {"name": name, "source_dir": str(Path(source or path.parent)), "last_file": str(path)}
    if recipe:
        entry["recipe"] = recipe
    links.save_link(aid, entry, links_path)
    return aid, vid


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video", nargs="+", help="file(s), or dirs with --since")
    ap.add_argument("--since", type=float, help="with dirs: push every video modified after this epoch time")
    ap.add_argument("--asset")
    ap.add_argument("--project", default=PROJECT)
    ap.add_argument("--source")
    ap.add_argument("--recipe")
    a = ap.parse_args()
    files = find_new_videos(a.video, a.since) if a.since else [Path(v) for v in a.video]
    for f in files:
        aid, vid = push(f, asset=a.asset, project=a.project, source=a.source, recipe=a.recipe)
        print(aid, vid, f)


if __name__ == "__main__":
    main()
