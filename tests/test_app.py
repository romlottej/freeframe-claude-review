import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import create_app

FIX = Path(__file__).parent / "fixtures"
OWNER = "owner-id"
H = {"Authorization": "Bearer good", "Host": "192.0.2.10:8486"}


def note(id, author=OWNER):
    return {"id": id, "author_id": author, "guest_author_id": None, "resolved": False, "version_id": "v1",
            "timecode_start": 0.5, "body": "fix " + id, "parent_id": None, "replies": [], "annotation": None,
            "created_at": "2026-12-17T10:00:00Z"}


class Fake:
    def __init__(self, tmp, linked=True):
        self.comments = [note("n1"), note("n2"), note("g", author=None)]
        self.bridge_calls = []
        self.linked = linked
        self.tmp = tmp

    def me(self, auth):
        if auth == "Bearer good":
            return {"id": OWNER}
        if auth == "Bearer other":
            return {"id": "someone-else"}
        return None

    def get_comments(self, asset_id, auth):
        self.read_with = auth
        return self.comments

    def asset_info(self, asset_id, version_id, auth):
        return {"id": asset_id, "name": "Reel"}, {"id": version_id, "version_number": 1}

    fetch_picture = None

    def download(self, asset_id, version_id, dst, auth):
        return FIX / "clip2s.mp4"

    def link_for(self, asset_id):
        return {"source_dir": "/x"} if self.linked else None

    def bridge(self, job, pkg):
        self.bridge_calls.append((job, pkg))


@pytest.fixture
def env(tmp_path):
    f = Fake(tmp_path)
    app = create_app(owner_id=OWNER, root=tmp_path, deps=f, today=lambda: "2026-12-17")
    return TestClient(app), f, tmp_path


def submit(cl, mode, h=H):
    return cl.post("/claude/submit", json={"asset_id": "a1", "version_id": "v1", "mode": mode}, headers=h)


def test_bad_token_401(env):
    cl, f, _ = env
    assert submit(cl, "later", {**H, "Authorization": "Bearer nope"}).status_code == 401
    assert cl.get("/claude/status?asset_id=a1&version_id=v1", headers={"Host": H["Host"]}).status_code == 401


def test_not_owner_403(env):
    cl, f, _ = env
    assert submit(cl, "later", {**H, "Authorization": "Bearer other"}).status_code == 403


def test_status_counts_owner_open_notes(env):
    cl, f, _ = env
    s = cl.get("/claude/status?asset_id=a1&version_id=v1", headers=H).json()
    assert s == {"allowed": True, "agent": "Claude", "open_notes": 2, "fix_now": True, "running": False, "runs_today": 0}


def test_later_queues_and_notifies(env):
    cl, f, root = env
    r = submit(cl, "later").json()
    assert r["notes"] == 2 and r["mode"] == "later"
    q = [json.loads(l) for l in (root / "queue.jsonl").read_text().splitlines()]
    assert q[0]["status"] == "open" and q[0]["notes"] == 2
    assert f.bridge_calls == [("freeframe-notify", r["package"])]
    assert (root / r["package"] / "notes.md").exists()


def test_no_new_notes(env):
    cl, f, _ = env
    submit(cl, "later")
    r = submit(cl, "later").json()
    assert r["notes"] == 0 and "no new notes" in r["note"].lower()
    assert len(f.bridge_calls) == 1


def test_fix_now_lock(env):
    cl, f, _ = env
    assert submit(cl, "now").json()["mode"] == "now"
    f.comments.append(note("n3"))
    assert submit(cl, "now").status_code == 409
    assert [c[0] for c in f.bridge_calls] == ["freeframe-fix"]


def test_daily_cap_turns_later(env):
    cl, f, root = env
    (root / "state.json").write_text(json.dumps({"seen": [], "running": None, "runs": {"2026-12-17": 5}}))
    r = submit(cl, "now").json()
    assert r["mode"] == "later" and "5" in r["note"]
    assert f.bridge_calls[0][0] == "freeframe-notify"


def test_unlinked_asset_turns_later(tmp_path):
    f = Fake(tmp_path, linked=False)
    cl = TestClient(create_app(owner_id=OWNER, root=tmp_path, deps=f, today=lambda: "2026-12-17"))
    r = submit(cl, "now").json()
    assert r["mode"] == "later"
    assert cl.get("/claude/status?asset_id=a1&version_id=v1", headers=H).json()["fix_now"] is False


def test_foreign_origin_refused(env):
    cl, f, _ = env
    r = submit(cl, "later", {**H, "Origin": "http://evil.example"})
    assert r.status_code == 403 and f.bridge_calls == []


def test_unknown_asset_is_404_not_500(env):
    import httpx
    cl, f, _ = env
    def boom(asset_id, auth):
        req = httpx.Request("GET", "http://api/x")
        raise httpx.HTTPStatusError("nf", request=req, response=httpx.Response(404, request=req))
    f.get_comments = boom
    assert cl.get("/claude/status?asset_id=a1&version_id=v1", headers=H).status_code == 404


def test_stale_running_lock_is_ignored(tmp_path):
    f = Fake(tmp_path)
    (tmp_path / "state.json").write_text(json.dumps({"seen": [], "running": {"asset": "a9", "started": 1000.0}, "runs": {}}))
    cl = TestClient(create_app(owner_id=OWNER, root=tmp_path, deps=f, today=lambda: "2026-12-17", clock=lambda: 1000.0 + 71 * 60))
    assert cl.get("/claude/status?asset_id=a1&version_id=v1", headers=H).json()["running"] is False
    assert submit(cl, "now").json()["mode"] == "now"


def test_fresh_running_lock_blocks(tmp_path):
    f = Fake(tmp_path)
    (tmp_path / "state.json").write_text(json.dumps({"seen": [], "running": {"asset": "a9", "started": 1000.0}, "runs": {}}))
    cl = TestClient(create_app(owner_id=OWNER, root=tmp_path, deps=f, today=lambda: "2026-12-17", clock=lambda: 1000.0 + 30 * 60))
    assert submit(cl, "now").status_code == 409



def test_reads_with_the_callers_own_login(env):
    cl, f, _ = env
    cl.get("/claude/status?asset_id=a1&version_id=v1", headers=H)
    assert f.read_with == "Bearer good"


def test_not_owner_has_its_own_code(env):
    cl, f, _ = env
    r = submit(cl, "later", {**H, "Authorization": "Bearer other"})
    assert r.json()["detail"] == "not_owner"


def test_the_button_text_names_the_configured_ai(env):
    _, f, tmp_path = env
    cl = TestClient(create_app(owner_id=OWNER, root=tmp_path, deps=f, agent="Codex", today=lambda: "2026-12-17"))
    assert cl.get("/claude/status?asset_id=a1&version_id=v1", headers=H).json()["agent"] == "Codex"
    note = submit(cl, "later").json()["note"]
    assert "Codex" in note and "Claude" not in note
