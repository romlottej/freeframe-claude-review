import json
from ffreview import finish


class FakeFF:
    def __init__(self): self.resolved = []
    def resolve(self, cid): self.resolved.append(cid)


def setup(tmp_path, result=None):
    (tmp_path / "state.json").write_text(json.dumps({"seen": ["n1", "n2"], "running": "a1", "runs": {}}))
    (tmp_path / "queue.jsonl").write_text(json.dumps({"package": "P1", "status": "open"}) + "\n"
                                          + json.dumps({"package": "P0", "status": "open"}) + "\n")
    (tmp_path / "P1").mkdir()
    if result is not None:
        (tmp_path / "P1" / "result.json").write_text(json.dumps(result))


def test_finish_resolves_handled_marks_done_and_clears_running(tmp_path):
    setup(tmp_path, {"handled": ["n1"], "unhandled": ["n2"]})
    ff = FakeFF()
    status = finish("P1", exit_code=0, root=tmp_path, ff=ff)
    assert status == "done" and ff.resolved == ["n1"]
    q = [json.loads(l) for l in (tmp_path / "queue.jsonl").read_text().splitlines()]
    assert q[0]["status"] == "done" and q[1]["status"] == "open"
    assert json.loads((tmp_path / "state.json").read_text())["running"] is None


def test_finish_without_result_is_stopped_and_still_unlocks(tmp_path):
    setup(tmp_path)
    ff = FakeFF()
    assert finish("P1", exit_code=1, root=tmp_path, ff=ff) == "stopped"
    assert ff.resolved == []
    assert json.loads((tmp_path / "state.json").read_text())["running"] is None


def test_finish_never_resolves_ids_outside_the_package(tmp_path):
    setup(tmp_path, {"handled": ["n1", "zzz-not-in-package"]})
    (tmp_path / "P1" / "package.json").write_text(json.dumps({"notes": [{"id": "n1"}, {"id": "n2"}]}))
    ff = FakeFF()
    finish("P1", exit_code=0, root=tmp_path, ff=ff)
    assert ff.resolved == ["n1"]


def test_malformed_result_still_unlocks(tmp_path):
    setup(tmp_path)
    (tmp_path / "P1" / "result.json").write_text("{not json")
    assert finish("P1", exit_code=0, root=tmp_path, ff=FakeFF()) == "stopped"
    assert json.loads((tmp_path / "state.json").read_text())["running"] is None


def test_non_object_result_still_unlocks(tmp_path):
    setup(tmp_path, ["n1"])
    assert finish("P1", exit_code=0, root=tmp_path, ff=FakeFF()) == "stopped"
    assert json.loads((tmp_path / "state.json").read_text())["running"] is None


def test_unhandled_notes_can_be_sent_again(tmp_path):
    setup(tmp_path, {"handled": ["n1"], "unhandled": ["n2"]})
    (tmp_path / "P1" / "package.json").write_text(json.dumps({"notes": [{"id": "n1"}, {"id": "n2"}]}))
    finish("P1", exit_code=0, root=tmp_path, ff=FakeFF())
    assert json.loads((tmp_path / "state.json").read_text())["seen"] == ["n1"]


def test_stopped_run_releases_all_its_notes(tmp_path):
    setup(tmp_path)
    (tmp_path / "P1" / "package.json").write_text(json.dumps({"notes": [{"id": "n1"}, {"id": "n2"}]}))
    finish("P1", exit_code=1, root=tmp_path, ff=FakeFF())
    assert json.loads((tmp_path / "state.json").read_text())["seen"] == []
