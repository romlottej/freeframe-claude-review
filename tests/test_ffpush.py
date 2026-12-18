import json
from pathlib import Path
import pytest
import links
from ffpush import push, default_name

CLIP = Path(__file__).parent / "fixtures" / "clip2s.mp4"


class FakeFF:
    user_id = "claude"
    def __init__(self): self.assets = {}
    def ensure_project(self, name, members=None): return "p1"
    def find_asset(self, pid, name): return self.assets.get(name)
    def upload(self, path, pid, asset_id=None, asset_name=None):
        a = self.assets.setdefault(asset_name, {"id": f"a-{asset_name}", "n": 0}); a["n"] += 1
        return a["id"], f"v{a['n']}"


def test_default_name_strips_version_suffix():
    assert default_name(Path("/x/promo_reel_v3.mp4")) == "promo_reel"
    assert default_name(Path("/x/promo_reel.mp4")) == "promo_reel"


def test_links_written_atomically(tmp_path):
    lp = tmp_path / "links.json"
    aid, vid = push(CLIP, ff=FakeFF(), links_path=lp, recipe="python3 make.py")
    d = json.loads(lp.read_text())
    assert d[aid]["source_dir"] == str(CLIP.parent)
    assert d[aid]["recipe"] == "python3 make.py"
    assert d[aid]["last_file"] == str(CLIP.resolve())
    assert not list(tmp_path.glob("*.tmp"))
    assert links.link_for(aid, lp)["name"] == "clip2s"


def test_same_name_becomes_version_offline(tmp_path):
    ff = FakeFF(); lp = tmp_path / "links.json"
    a1, v1 = push(CLIP, ff=ff, links_path=lp)
    a2, v2 = push(CLIP, ff=ff, links_path=lp)
    assert a1 == a2 and v1 != v2


@pytest.mark.live
def test_same_name_becomes_version_live(tmp_path):
    from ffclient import FF
    ff = FF.from_config()
    a1, _ = push(CLIP, ff=ff, project="_pytest_shared", asset="pytest-push", links_path=tmp_path / "l.json")
    a2, _ = push(CLIP, ff=ff, project="_pytest_shared", asset="pytest-push", links_path=tmp_path / "l.json")
    assert a1 == a2


def test_find_new_videos_only_recent_finished_videos(tmp_path):
    import os, time
    from ffpush import find_new_videos
    old = tmp_path / "old.mp4"; old.write_bytes(b"x"); os.utime(old, (1, 1))
    new = tmp_path / "sub" / "new_v2.mov"; new.parent.mkdir(); new.write_bytes(b"x")
    (tmp_path / "new.mp4.part").write_bytes(b"x")
    (tmp_path / "notes.txt").write_bytes(b"x")
    raw = tmp_path / "Raw" / "cam.mp4"; raw.parent.mkdir(); raw.write_bytes(b"x")
    assert find_new_videos([tmp_path], since=time.time() - 60) == [new]


def test_every_pushed_file_is_remembered(tmp_path):
    lp = tmp_path / "links.json"
    ff = FakeFF()
    a = tmp_path / "promo_v1.mp4"; a.write_bytes(CLIP.read_bytes())
    b = tmp_path / "promo_v2.mp4"; b.write_bytes(CLIP.read_bytes())
    push(a, ff=ff, links_path=lp); push(b, ff=ff, links_path=lp)
    assert links.pushed_files(lp) == {str(a.resolve()), str(b.resolve())}


def test_push_shares_new_project_with_owner(tmp_path):
    seen = {}
    class F(FakeFF):
        def ensure_project(self, name, members=None):
            seen["members"] = members; return "p1"
    push(CLIP, ff=F(), links_path=tmp_path / "l.json", share_with=["owner-id"])
    assert seen["members"] == ["owner-id"]
