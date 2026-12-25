import io
import json
import subprocess
from pathlib import Path

from PIL import Image

import pytest

from draw import colour_name, draw_shapes, shape_summary
from package import select_notes, build_package, timecode

FIX = Path(__file__).parent / "fixtures"
DRAW = json.loads((FIX / "drawing_fabric74.json").read_text())
OWNER, CLAUDE, V = "owner", "claude", "ver1"


def c(id, author=OWNER, guest=None, resolved=False, version=V, tc=3.4, body="fix", parent=None, ann=None, replies=()):
    return {"id": id, "author_id": author, "guest_author_id": guest, "resolved": resolved, "version_id": version,
            "timecode_start": tc, "body": body, "parent_id": parent, "replies": list(replies),
            "annotation": {"drawing_data": ann} if ann else None, "created_at": f"2026-12-17T10:00:0{len(id) % 10}Z"}


def test_only_owner_notes():
    cs = [c("own", ann=DRAW), c("guest", author=None, guest="g1"), c("cl", author=CLAUDE),
          c("res", resolved=True), c("oldver", version="ver0")]
    assert [n["id"] for n in select_notes(cs, OWNER, V, seen=set())] == ["own"]


def test_owner_reply_kept_under_parent_guest_reply_dropped():
    cs = [c("own", replies=[c("r1", parent="own", body="also this"), c("r2", author=None, guest="g", parent="own")])]
    n = select_notes(cs, OWNER, V, seen=set())
    assert [r["id"] for r in n[0]["replies"]] == ["r1"]


def test_seen_ids_skipped():
    assert select_notes([c("a"), c("b")], OWNER, V, seen={"a"})[0]["id"] == "b"


def test_scale_portrait_letterbox():
    img = draw_shapes(Image.new("RGB", (1080, 1920), "white"), DRAW)
    # arrow tip drawn at (180,320) on a 360x640 picture box -> (540,960) on the real frame
    r, g, b = img.getpixel((540, 958))
    assert (r, g, b) == (255, 0, 0)
    # rectangle top-left corner (40,50) -> (120,150)
    assert img.getpixel((121, 151))[2] < 80
    # untouched area stays white
    assert img.getpixel((800, 1700)) == (255, 255, 255)


def test_shape_summary_in_video_pixels():
    s = shape_summary(DRAW, 1080, 1920)
    assert "red box (120,150)-(420,390)" in s
    assert "red arrow (900,300)→(540,960)" in s
    assert "red pen stroke" in s


@pytest.mark.parametrize("value,name", [
    ("#FF3B30", "red"), ("#FF9500", "orange"), ("#34C759", "green"), ("#AF52DE", "purple"),  # FreeFrame's picker
    ("#ffcc00", "yellow"), ("#007aff", "blue"), ("#fff", "white"), ("#000000", "black"), ("rgb(128,128,128)", "grey")])
def test_colour_names(value, name):
    assert colour_name(value) == name


def _box(left, stroke):
    return {"type": "Rect", "left": left, "top": 50, "width": 40, "height": 40, "originX": "left", "originY": "top",
            "stroke": stroke, "fill": "transparent"}


def test_each_shape_keeps_its_own_colour():
    data = {"_canvasWidth": 300, "_canvasHeight": 200, "objects": [_box(20, "#34C759"), _box(100, "#AF52DE")]}
    img = draw_shapes(Image.new("RGB", (300, 200), "white"), data)
    assert img.getpixel((40, 50)) == (0x34, 0xC7, 0x59)
    assert img.getpixel((120, 50)) == (0xAF, 0x52, 0xDE)
    s = shape_summary(data, 300, 200)
    assert "green box (20,50)" in s and "purple box (100,50)" in s


@pytest.mark.parametrize("bad", [None, "", "no-such-colour", 7])
def test_unreadable_colour_is_drawn_yellow_and_not_named(bad):
    data = {"_canvasWidth": 300, "_canvasHeight": 200, "objects": [_box(20, bad)]}
    assert draw_shapes(Image.new("RGB", (300, 200), "white"), data).getpixel((40, 50)) == (255, 212, 0)
    assert shape_summary(data, 300, 200).startswith("box ")


def _layers(*shapes):
    """What our patched page saves: the shapes as they ended up after moving, turning and reshaping."""
    return {"_canvasWidth": 300, "_canvasHeight": 200, "objects": [{"type": "Path", "stroke": "#000000", "path": [["M", 0, 0]]}],
            "_shapes": list(shapes)}


def test_layers_win_over_the_raw_objects():
    data = _layers({"kind": "arrow", "colour": "#34C759", "pts": [[10, 10], [100, 50]]},
                   {"kind": "box", "colour": "#AF52DE", "pts": [[150, 20], [250, 20], [250, 80], [150, 80]]},
                   {"kind": "pen", "colour": "#FF9500", "pts": [[10, 150], [60, 170]]})
    assert shape_summary(data, 600, 400) == (
        "green arrow (20,20)→(200,100); purple box (300,40)-(500,160); orange pen stroke around (20,300)-(120,340)")
    img = draw_shapes(Image.new("RGB", (600, 400), "white"), data)
    assert img.getpixel((110, 60)) == (0x34, 0xC7, 0x59)
    assert img.getpixel((400, 40)) == (0xAF, 0x52, 0xDE)


def test_turned_box_is_drawn_turned():
    data = _layers({"kind": "box", "colour": "#34C759", "pts": [[150, 20], [230, 100], [150, 180], [70, 100]]})
    img = draw_shapes(Image.new("RGB", (300, 200), "white"), data)
    assert img.getpixel((190, 61)) == (0x34, 0xC7, 0x59)  # on its side
    assert img.getpixel((72, 22)) == (255, 255, 255)  # corner of the upright box around it
    assert shape_summary(data, 300, 200) == "green box turned 45°, corners (150,20) (230,100) (150,180) (70,100)"


def test_emptied_layer_list_draws_nothing():
    assert shape_summary(_layers(), 300, 200) == ""


def test_timecode_format():
    assert timecode(3.4) == "00:00:03.40"
    assert timecode(3725.125) == "01:02:05.13"


def test_package_layout(tmp_path):
    video = FIX / "clip2s.mp4"
    notes = select_notes([c("n1", tc=1.5, body="Make the title bigger", ann=DRAW)], OWNER, V, set())
    out = build_package({"id": "a1", "name": "Promo Reel"}, {"id": V, "version_number": 2}, notes, video, tmp_path, None)
    assert out.name.endswith("_promo-reel_v2")
    md = (out / "notes.md").read_text()
    assert "00:00:01.50" in md and "Make the title bigger" in md and "arrow" in md
    frames = list((out / "frames").glob("*.png"))
    assert len(frames) == 1 and frames[0].name.startswith("01_00-00-01.50")
    assert Image.open(frames[0]).size == (1080, 1920)
    assert json.loads((out / "package.json").read_text())["notes"][0]["id"] == "n1"


def test_note_on_the_very_last_moment_gets_the_last_frame(tmp_path):
    from package import _frame
    img = _frame(FIX / "clip2s.mp4", 2.5, tmp_path / "f.png")  # past the end of a 2 s clip
    assert img.size[0] > 0


def _png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (4000, 100), "red").save(b, "PNG")
    return b.getvalue()


def test_interval_gets_three_frames_and_both_times(tmp_path):
    note = {**c("n1", tc=0.5, body="too fast", ann=DRAW), "timecode_end": 1.5}
    out = build_package({"id": "a", "name": "X"}, {"id": V, "version_number": 1},
                        select_notes([note], OWNER, V, set()), FIX / "clip2s.mp4", tmp_path, None)
    assert "## 1. 00:00:00.50 to 00:00:01.50 (the whole interval)" in (out / "notes.md").read_text()
    assert sorted(p.name.split("_", 1)[1] for p in (out / "frames").iterdir()) == [
        "00-00-00.50_start.png", "00-00-01.00_middle.png", "00-00-01.50_end.png"]


def test_pictures_go_along_and_a_bad_one_does_not_stop_the_package(tmp_path):
    files = [{"file_name": "../my colours.webp", "url": "ok"}, {"file_name": "broken.png", "url": "bad"}]
    note = {**c("n1", tc=0.5), "attachments": files}
    out = build_package({"id": "a", "name": "X"}, {"id": V, "version_number": 1},
                        select_notes([note], OWNER, V, set()), FIX / "clip2s.mp4", tmp_path,
                        lambda url: _png() if url == "ok" else b"not a picture")
    md = (out / "notes.md").read_text()
    assert "Reference picture: refs/01_1_my-colours.png" in md
    assert "'broken.png' could not be read" in md
    assert Image.open(out / "refs" / "01_1_my-colours.png").size[0] == 2560
