"""Close a Fix-now run: resolve the notes Claude handled, mark the queue line, unlock the next run.

    ffreview.py finish <package> <exit-code>     (called by ~/bridge/ff-fix-run, also on failure)

Whatever goes wrong here, the lock ("running") is released and notes that were not fixed
become sendable again.
"""
import fcntl
import json
import os
import sys
from pathlib import Path

ROOT = Path("/srv/review/packages")


def _rewrite(path: Path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _read_result(d: Path):
    try:
        r = json.loads((d / "result.json").read_text())
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def finish(pkg: str, exit_code: int, root: Path = ROOT, ff=None) -> str:
    root = Path(root)
    d = root / pkg
    result = _read_result(d)
    status = "done" if exit_code == 0 and result is not None else "stopped"
    try:
        pkg_ids = [str(n["id"]) for n in json.loads((d / "package.json").read_text())["notes"]]
    except (OSError, ValueError, KeyError, TypeError):
        pkg_ids = None
    handled = [str(c) for c in (result or {}).get("handled", []) if isinstance(c, (str, int))]
    with open(root / "state.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st_path = root / "state.json"
        try:
            st = json.loads(st_path.read_text()) if st_path.exists() else {}
        except ValueError:
            st = {}
        try:
            allowed = set(pkg_ids) if pkg_ids is not None else set(st.get("seen", []))
            for cid in handled:
                if cid in allowed:
                    try:
                        ff.resolve(cid)
                    except Exception as e:  # one failed resolve must not keep the lock
                        print("resolve failed", cid, e, file=sys.stderr)
            if pkg_ids is not None:  # what was not fixed can be sent again
                release = set(pkg_ids) - set(handled)
                st["seen"] = [s for s in st.get("seen", []) if s not in release]
        finally:
            st["running"] = None
            _rewrite(st_path, json.dumps(st))
        q = root / "queue.jsonl"
        if q.exists():
            lines = [json.loads(line) for line in q.read_text().splitlines() if line.strip()]
            for line in lines:
                if line.get("package") == pkg and line.get("status") == "open":
                    line["status"] = status
            _rewrite(q, "".join(json.dumps(line) + "\n" for line in lines))
    return status


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    from ffclient import FF
    if len(sys.argv) != 4 or sys.argv[1] != "finish":
        sys.exit(__doc__)
    print(finish(sys.argv[2], int(sys.argv[3]), ff=FF.from_config()))
