"""links.json: FreeFrame asset id -> where the video came from (so a Fix-now run can re-render it)."""
import json
import os
from pathlib import Path

LINKS = Path("/srv/review/packages/links.json")


def load_links(path: Path = LINKS) -> dict:
    return json.loads(Path(path).read_text()) if Path(path).exists() else {}


def link_for(asset_id: str, path: Path = LINKS) -> dict | None:
    return load_links(path).get(asset_id)


def pushed_files(path: Path = LINKS) -> set:
    """Every file ever pushed (all versions), so ffsync never imports one of them again."""
    out = set()
    for v in load_links(path).values():
        out.update(v.get("files", []))
        if v.get("last_file"):
            out.add(v["last_file"])
    return out


def save_link(asset_id: str, entry: dict, path: Path = LINKS) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    d = load_links(path)
    old = d.get(asset_id, {})
    files = list(old.get("files", []))
    if entry.get("last_file") and entry["last_file"] not in files:
        files.append(entry["last_file"])
    d[asset_id] = {**old, **entry, "files": files}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    os.replace(tmp, path)
