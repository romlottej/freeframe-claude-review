from pathlib import Path
import pytest
from ffclient import FF

CLIP = Path(__file__).parent / "fixtures" / "clip2s.mp4"


@pytest.fixture(scope="module")
def ff():
    c = FF.from_config()
    c.login()
    return c


@pytest.mark.live
def test_upload_new_then_version(ff):
    pid = ff.ensure_project("_pytest")
    aid, v1 = ff.upload(CLIP, pid)
    aid2, v2 = ff.upload(CLIP, pid, asset_id=aid)
    assert aid2 == aid and v2 != v1
    assert len(ff.get(f"/assets/{aid}/versions")) == 2


@pytest.mark.live
def test_refresh_on_401(ff):
    ff.access = "expired.bad.token"
    assert ff.me()["id"]


@pytest.mark.live
def test_ensure_project_is_idempotent(ff):
    assert ff.ensure_project("_pytest") == ff.ensure_project("_pytest")


@pytest.mark.live
def test_project_shared_with_member(ff):
    owner = FF.from_config(Path.home() / ".config/freeframe/owner.json")
    pid = owner.ensure_project("_pytest_shared", members=[ff.user_id])
    assert pid in [p["id"] for p in ff.get("/projects")]
    assert ff.ensure_project("_pytest_shared") == pid
