"""Every 10 min: new finished videos in Video/Export -> FreeFrame project "Exports" (as the owner).

Only files modified after FFSYNC_SINCE (switch-on time). A file is ready when its size and mtime
have not changed for 120 s. Same folder + same name (ignoring _vN) = a new version of that asset.
Files I uploaded with ffpush (links.json last_file) are skipped.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import links  # noqa: E402
from ffpush import default_name, is_video  # noqa: E402

ROOT = Path("/srv/review/exports")
STATE = Path.home() / ".cache" / "ffsync" / "state.json"
STABLE_S = 120
PROJECT = "Exports"  # shows in "All videos" with everything else


def asset_key(p: Path) -> str:
    return f"{Path(p).parent}/{default_name(p)}"


def scan(root: Path, since: float, state: dict, now: float, pushed: set | None = None) -> list[Path]:
    pushed = pushed or set()
    ready = []
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or not is_video(p):
            continue
        if any(part.endswith((".part", ".tmp")) for part in p.parts):
            continue
        st = p.stat()
        if st.st_mtime <= since or str(p.resolve()) in pushed:
            continue
        rec = state.get(str(p))
        sig = [st.st_size, st.st_mtime]
        if rec and rec.get("done") == st.st_mtime:
            continue
        if not rec or rec["sig"] != sig:
            state[str(p)] = {"sig": sig, "seen": now, **({"done": rec["done"]} if rec and "done" in rec else {})}
            continue
        if now - rec["seen"] > STABLE_S:
            ready.append(p)
    return ready


def sync_once(root, since, state, ff, now, pushed, share_with=None, save=lambda: None) -> list[str]:
    out = []
    ready = scan(root, since, state, now, pushed)
    if not ready:
        return out
    pid = ff.ensure_project(PROJECT, members=share_with)
    assets = state.setdefault("_assets", {})
    for p in ready:
        key = asset_key(p)
        try:
            aid, vid = ff.upload(p, pid, asset_id=assets.get(key), asset_name=default_name(p))
        except Exception as e:  # one bad file must not block the others; it is tried again next run
            print(f"FAILED {p}: {e}", file=sys.stderr)
            continue
        assets[key] = aid
        state[str(p)]["done"] = p.stat().st_mtime
        save()  # after every file: a killed run must not upload the finished ones again
        out.append(f"{aid} {vid} {p}")
    return out


def main():
    since = float(os.environ["FFSYNC_SINCE"])
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    pushed = links.pushed_files()
    from ffclient import FF, CONFIG_DIR
    ff = FF.from_config(CONFIG_DIR / "owner.json")
    claude_id = json.loads((CONFIG_DIR / "claude.json").read_text())["id"]

    def save():
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        os.replace(tmp, STATE)

    try:
        for line in sync_once(ROOT, since, state, ff, time.time(), pushed, share_with=[claude_id], save=save):
            print(line)
    finally:
        save()


if __name__ == "__main__":
    main()
