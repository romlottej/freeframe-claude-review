"""claude-review: the helper behind FreeFrame's "Fix now / Save for later" button (served under /claude)."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
import time
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from guard import refused
from package import build_package, select_notes

MAX_RUNS_PER_DAY = 5
STALE_RUN_S = 70 * 60  # a Fix-now run is killed by timeout after 60 min; older = the runner died


class Submit(BaseModel):
    asset_id: str
    version_id: str
    mode: Literal["now", "later"]


def create_app(owner_id: str, root: Path, deps, agent: str = "Claude", today: Callable[[], str] = lambda: date.today().isoformat(),
               clock: Callable[[], float] = time.time) -> FastAPI:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if refused(request.method, request.headers):
            return JSONResponse({"detail": "Forbidden request (not from FreeFrame's own page)"}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        return resp

    @app.exception_handler(httpx.HTTPStatusError)
    async def upstream(_request: Request, exc: httpx.HTTPStatusError):
        code = exc.response.status_code
        return JSONResponse({"detail": "FreeFrame answered " + str(code)}, status_code=code if 400 <= code < 500 else 502)

    @contextmanager
    def state():
        lock = open(root / "state.lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            p = root / "state.json"
            s = json.loads(p.read_text()) if p.exists() else {}
            s.setdefault("seen", []); s.setdefault("running", None); s.setdefault("runs", {})
            yield s
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(s))
            os.replace(tmp, p)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()

    def running(s: dict) -> bool:
        r = s.get("running")
        if isinstance(r, dict):
            return clock() - float(r.get("started", 0)) < STALE_RUN_S
        return bool(r)

    def owner(request: Request) -> None:
        me = deps.me(request.headers.get("authorization", ""))
        if not me:
            raise HTTPException(401, "Session expired, please reload")
        if str(me.get("id")) != str(owner_id):
            raise HTTPException(403, "not_owner")  # the page hides the button on exactly this

    @app.get("/claude/status")
    def status(asset_id: str, version_id: str, request: Request):
        owner(request)
        auth = request.headers.get("authorization", "")
        with state() as s:
            notes = select_notes(deps.get_comments(asset_id, auth), owner_id, version_id, set(s["seen"]))
            return {"allowed": True, "agent": agent, "open_notes": len(notes), "fix_now": deps.link_for(asset_id) is not None,
                    "running": running(s), "runs_today": s["runs"].get(today(), 0)}

    @app.post("/claude/submit")
    def submit(body: Submit, request: Request):
        owner(request)
        auth = request.headers.get("authorization", "")
        with state() as s:
            if body.mode == "now" and running(s):
                raise HTTPException(409, f"{agent} is already working on a fix")
            notes = select_notes(deps.get_comments(body.asset_id, auth), owner_id, body.version_id, set(s["seen"]))
            if not notes:
                return {"package": "", "notes": 0, "mode": body.mode, "note": "No new notes since the last send."}
            mode, why = body.mode, ""
            if mode == "now" and s["runs"].get(today(), 0) >= MAX_RUNS_PER_DAY:
                mode, why = "later", f" (today's limit of {MAX_RUNS_PER_DAY} Fix-now runs is used up)"
            elif mode == "now" and deps.link_for(body.asset_id) is None:
                mode, why = "later", f" (Fix now works only on {agent}'s own renders)"
            asset, version = deps.asset_info(body.asset_id, body.version_id, auth)
            with tempfile.TemporaryDirectory() as tmp:
                video = deps.download(body.asset_id, body.version_id, Path(tmp), auth)
                pkg = build_package(asset, version, notes, video, root, deps.fetch_picture)
            s["seen"] += [str(n["id"]) for n in notes]
            if mode == "now":
                s["running"] = {"asset": body.asset_id, "started": clock()}
                s["runs"][today()] = s["runs"].get(today(), 0) + 1
            with open(root / "queue.jsonl", "a") as q:
                q.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "package": pkg.name,
                                    "asset": body.asset_id, "version": body.version_id, "notes": len(notes),
                                    "mode": mode, "status": "open"}) + "\n")
        try:
            deps.bridge("freeframe-fix" if mode == "now" else "freeframe-notify", pkg.name)
        except Exception as e:  # the package exists either way; say so instead of failing silently
            if mode == "now":
                with state() as s:
                    s["running"] = None
            return {"package": pkg.name, "notes": len(notes), "mode": "later",
                    "note": f"Saved {len(notes)} note(s), but starting {agent} failed: {e}"}
        text = (f"{agent} started on {len(notes)} note(s)." if mode == "now"
                else f"Saved {len(notes)} note(s) for {agent}{why}.")
        return {"package": pkg.name, "notes": len(notes), "mode": mode, "note": text}

    return app
