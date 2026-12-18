import os
from pathlib import Path
from ffsync import scan, asset_key, sync_once

T = 1_000_000.0


def mk(p: Path, size=10, mtime=T + 10):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    os.utime(p, (mtime, mtime))
    return p


def test_ignores_before_since(tmp_path):
    mk(tmp_path / "old.mp4", mtime=T - 10)
    st = {}
    scan(tmp_path, T, st, now=T + 20)
    assert scan(tmp_path, T, st, now=T + 500) == []


def test_skips_growing_file(tmp_path):
    f = mk(tmp_path / "a.mp4")
    st = {}
    assert scan(tmp_path, T, st, now=T + 20) == []          # first sight
    mk(f, size=20)
    assert scan(tmp_path, T, st, now=T + 100) == []         # grew
    assert scan(tmp_path, T, st, now=T + 200) == []         # stable only 100 s
    assert scan(tmp_path, T, st, now=T + 221) == [f]        # stable 121 s
    st[str(f)]["done"] = os.stat(f).st_mtime
    assert scan(tmp_path, T, st, now=T + 900) == []         # once


def test_skips_raw_and_temp(tmp_path):
    for n in ["Raw/cam.mp4", "x.mp4.part", "x.tmp", "~x.mp4", ".x.mp4", "notes.txt"]:
        mk(tmp_path / n)
    st = {}
    scan(tmp_path, T, st, now=T + 20)
    assert scan(tmp_path, T, st, now=T + 500) == []


def test_skips_ffpushed_files(tmp_path):
    f = mk(tmp_path / "mine.mp4")
    st = {}
    pushed = {str(f.resolve())}
    scan(tmp_path, T, st, now=T + 20, pushed=pushed)
    assert scan(tmp_path, T, st, now=T + 500, pushed=pushed) == []


def test_same_name_same_dir_is_version(tmp_path):
    assert asset_key(tmp_path / "A" / "reel_v1.mp4") == asset_key(tmp_path / "A" / "reel_v2.mp4")
    assert asset_key(tmp_path / "A" / "reel.mp4") != asset_key(tmp_path / "B" / "reel.mp4")


def test_sync_once_uploads_version_into_same_asset(tmp_path):
    calls = []

    class FakeFF:
        def ensure_project(self, n, members=None): return "p"
        def upload(self, path, pid, asset_id=None, asset_name=None):
            calls.append((Path(path).name, asset_id, asset_name)); return asset_id or "A1", f"v{len(calls)}"

    st = {}
    mk(tmp_path / "S" / "reel_v1.mp4")
    sync_once(tmp_path, T, st, FakeFF(), now=T + 20, pushed=set())
    sync_once(tmp_path, T, st, FakeFF(), now=T + 200, pushed=set())
    mk(tmp_path / "S" / "reel_v2.mp4", mtime=T + 300)
    sync_once(tmp_path, T, st, FakeFF(), now=T + 310, pushed=set())
    sync_once(tmp_path, T, st, FakeFF(), now=T + 500, pushed=set())
    assert calls == [("reel_v1.mp4", None, "reel"), ("reel_v2.mp4", "A1", "reel")]


def test_one_failing_file_does_not_block_the_rest(tmp_path):
    class FakeFF:
        def __init__(self): self.ok = []
        def ensure_project(self, n, members=None): return "p"
        def upload(self, path, pid, asset_id=None, asset_name=None):
            if Path(path).name == "a_bad.mp4":
                raise RuntimeError("boom")
            self.ok.append(Path(path).name); return "A", "v"
    st = {}; ff = FakeFF()
    mk(tmp_path / "a_bad.mp4"); mk(tmp_path / "b_good.mp4")
    sync_once(tmp_path, T, st, ff, now=T + 20, pushed=set())
    sync_once(tmp_path, T, st, ff, now=T + 200, pushed=set())
    assert ff.ok == ["b_good.mp4"]


def test_sync_shares_new_project_with_claude(tmp_path):
    seen = {}
    class FakeFF:
        def ensure_project(self, n, members=None): seen["m"] = members; return "p"
        def upload(self, *a, **k): return "A", "v"
    st = {}
    mk(tmp_path / "x.mp4")
    sync_once(tmp_path, T, st, FakeFF(), now=T + 20, pushed=set(), share_with=["claude-id"])
    sync_once(tmp_path, T, st, FakeFF(), now=T + 200, pushed=set(), share_with=["claude-id"])
    assert seen["m"] == ["claude-id"]
