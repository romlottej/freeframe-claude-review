"""Review package: the owner's open notes on one version -> notes.md + frames with drawings + package.json."""
from __future__ import annotations

import io
import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable

from PIL import Image

from draw import draw_shapes, shape_summary


def _flat(comments: list[dict]) -> list[dict]:
    out = []
    for c in comments:
        out.append(c)
        out.extend(_flat(c.get("replies") or []))
    return out


def select_notes(comments: list[dict], owner_id: str, version_id: str, seen: set[str]) -> list[dict]:
    """Unresolved top-level notes by the owner on this version, not already packaged.
    Each keeps only the owner's replies. Guests, Claude and anyone else are dropped."""
    mine = lambda c: str(c.get("author_id")) == str(owner_id) and not c.get("guest_author_id")  # noqa: E731
    allc = _flat(comments)
    tops = [c for c in allc if not c.get("parent_id")]
    replies = [c for c in allc if c.get("parent_id")]
    out = []
    for c in tops:
        if not mine(c) or c.get("resolved") or str(c["version_id"]) != str(version_id) or str(c["id"]) in seen:
            continue
        rs = [r for r in replies if str(r["parent_id"]) == str(c["id"]) and mine(r)]
        out.append({**c, "replies": rs})
    return sorted(out, key=lambda c: (c.get("timecode_start") is None, c.get("timecode_start") or 0, c.get("created_at", "")))


def timecode(sec: float) -> str:
    cs = int(sec * 100 + 0.5)  # half up, not banker's rounding
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h:02d}:{m:02d}:{s:02d}.{cs:02d}"


def slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "video"


def _frame(video: Path, sec: float, dst: Path) -> Image.Image:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-threads", "1", "-ss", f"{sec:.3f}", "-i", str(video),
                    "-frames:v", "1", str(dst)], check=True)
    if not dst.exists():  # note on the very last moment: seeking past the last frame gives nothing
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-threads", "1", "-sseof", "-0.5", "-i", str(video),
                        "-update", "1", str(dst)], check=True)
    return Image.open(dst)


def _moments(note: dict) -> list[tuple[str, float]]:
    """One frame for a note on a moment; start, middle and end for an interval."""
    start, end = note.get("timecode_start") or 0.0, note.get("timecode_end")
    if end is None or end <= start:
        return [("", start)]
    return [("start", start), ("middle", (start + end) / 2), ("end", end)]


def _pictures(note: dict, i: int, out: Path, fetch: Callable[[str], bytes]) -> list[str]:
    """The note's and its replies' pictures, re-saved as PNG in refs/. One that fails is named, never fatal."""
    lines = []
    files = [a for n in (note, *note["replies"]) for a in n.get("attachments") or []]
    for k, a in enumerate(files, 1):
        name = f"{i:02d}_{k}_{slug(Path(a['file_name']).stem)}.png"
        try:
            img = Image.open(io.BytesIO(fetch(a["url"])))
            img.thumbnail((2560, 2560))
            (out / "refs").mkdir(exist_ok=True)
            img.convert("RGBA").save(out / "refs" / name)
            lines += [f"Reference picture: refs/{name}", ""]
        except Exception as e:
            lines += [f"Reference picture {a['file_name']!r} could not be read ({type(e).__name__}).", ""]
    return lines


def build_package(asset: dict, version: dict, notes: list[dict], video_path: Path, out_root: Path,
                  fetch: Callable[[str], bytes]) -> Path:
    n = version.get("version_number") or version.get("number") or 1
    out = Path(out_root) / f"{datetime.now():%Y-%m-%d_%H%M}_{slug(asset['name'])}_v{n}"
    (out / "frames").mkdir(parents=True, exist_ok=True)
    md = [f"# Review notes: {asset['name']} v{n}", "",
          f"{len(notes)} note(s) from the owner. Frames in frames/ have the drawing in the colours the owner picked. The colours are part of the note: it may name a shape by its colour, and shapes in different colours can mean different things.", ""]
    with tempfile.TemporaryDirectory() as tmp:
        for i, note in enumerate(notes, 1):
            ann = (note.get("annotation") or {}).get("drawing_data")
            moments = _moments(note)
            names = []
            for k, (label, tc) in enumerate(moments):
                shot = Path(tmp) / f"{i}_{k}.png"
                frame = _frame(Path(video_path), tc, shot)
                if k == 0:
                    img = frame  # the drawing belongs to the first frame
                names.append(f"{i:02d}_{timecode(tc).replace(':', '-')}{'_' + label if label else ''}.png")
                (draw_shapes(frame, ann) if ann and k == 0 else frame).save(out / "frames" / names[-1])
            when = timecode(moments[0][1])
            if len(moments) > 1:
                when += f" to {timecode(moments[-1][1])} (the whole interval)"
            md += [f"## {i}. {when}", "", note["body"].strip(), ""]
            for r in note["replies"]:
                md += [f"> reply: {r['body'].strip()}", ""]
            if ann:
                md += [f"Drawing: {shape_summary(ann, *img.size)}", ""]
            md += _pictures(note, i, out, fetch)
            for n in names:
                md += [f"Frame: frames/{n}", ""]
    (out / "notes.md").write_text("\n".join(md))
    (out / "package.json").write_text(json.dumps({"asset": asset, "version": version, "notes": notes},
                                                 indent=1, ensure_ascii=False, default=str))
    return out
