"""Small FreeFrame API client (bearer mode: no X-FF-Client header, tokens in the body)."""
from __future__ import annotations

import gc
import json
import mimetypes
from pathlib import Path

import httpx

CONFIG_DIR = Path.home() / ".config" / "freeframe"
CACHE_DIR = Path.home() / ".cache" / "freeframe"  # tokens, so we stay under the 10 logins / 10 min limit


class FF:
    def __init__(self, base: str, email: str, password: str, user_id: str | None = None,
                 cache_dir: Path | None = None):
        self.base = base.rstrip("/") + "/api"
        self.email, self.password, self.user_id = email, password, user_id
        self.cache = Path(cache_dir or CACHE_DIR) / f"{email}.json"
        self.access: str | None = None
        self.refresh: str | None = None
        if self.cache.exists():
            c = json.loads(self.cache.read_text())
            self.access, self.refresh = c.get("access"), c.get("refresh")
        self.http = httpx.Client(timeout=120)

    @classmethod
    def from_config(cls, path: Path | str = CONFIG_DIR / "claude.json") -> "FF":
        c = json.loads(Path(path).read_text())
        return cls(c["base"], c["email"], c["password"], c.get("id"))

    # --- auth -------------------------------------------------------------
    def login(self) -> None:
        r = self.http.post(f"{self.base}/auth/login", json={"email": self.email, "password": self.password})
        r.raise_for_status()
        self._take(r.json())

    def _take(self, d: dict) -> None:
        self.access = d["access_token"]
        self.refresh = d.get("refresh_token") or self.refresh
        self.cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.cache.with_suffix(".tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps({"access": self.access, "refresh": self.refresh}))
        tmp.replace(self.cache)

    def _refresh(self) -> None:
        if self.refresh:
            r = self.http.post(f"{self.base}/auth/refresh", json={"refresh_token": self.refresh})
            if r.status_code == 200:
                return self._take(r.json())
        self.login()

    def request(self, method: str, path: str, **kw) -> httpx.Response:
        if not self.access:
            self.login()
        for attempt in (0, 1):
            r = self.http.request(method, self.base + path, headers={"Authorization": f"Bearer {self.access}"}, **kw)
            if r.status_code == 401 and attempt == 0:
                self._refresh()
                continue
            r.raise_for_status()
            return r
        raise RuntimeError("unreachable")

    def get(self, path: str, **kw):
        return self.request("GET", path, **kw).json()

    def post(self, path: str, body: dict | None = None):
        r = self.request("POST", path, json=body)
        return r.json() if r.content else None

    # --- things -----------------------------------------------------------
    def me(self) -> dict:
        return self.get("/auth/me")

    def ensure_project(self, name: str, members: list[str] | None = None) -> str:
        """Find a project by name, else create it (team) and add `members` as editors.
        A superadmin does not see projects it is not a member of, so the owner creates shared ones."""
        for p in self.get("/projects"):
            if p["name"] == name:
                return p["id"]
        pid = self.post("/projects", {"name": name, "project_type": "team"})["id"]
        for uid in members or []:
            self.post(f"/projects/{pid}/members", {"user_id": uid, "role": "editor"})
        return pid

    def find_asset(self, project_id: str, name: str) -> dict | None:
        for a in self.get(f"/projects/{project_id}/assets", params={"limit": 100}):
            if a["name"] == name:
                return a
        return None

    def upload(self, path: Path, project_id: str, asset_id: str | None = None,
               asset_name: str | None = None) -> tuple[str, str]:
        path = Path(path)
        size = path.stat().st_size
        body = {"project_id": project_id, "asset_name": asset_name or path.stem,
                "original_filename": path.name,
                "mime_type": mimetypes.guess_type(path.name)[0] or "video/mp4",
                "file_size_bytes": size}
        init = self.post(f"/assets/{asset_id}/versions" if asset_id else "/upload/initiate", body)
        chunk, parts = init["chunk_size_bytes"], []
        with path.open("rb") as f:
            n = 1
            while data := f.read(chunk):
                url = self.post("/upload/presign-part", {"s3_key": init["s3_key"], "upload_id": init["upload_id"],
                                                         "part_number": n})["presigned_url"]
                r = self.http.put(url, content=data)
                r.raise_for_status()
                parts.append({"PartNumber": n, "ETag": r.headers["etag"]})
                n += 1
                del r, data
                gc.collect()  # httpx keeps every sent chunk in a reference cycle; a 700 MB film hit the 300 MB limit of the service
        done = self.post("/upload/complete", {"s3_key": init["s3_key"], "upload_id": init["upload_id"],
                                             "asset_id": init["asset_id"], "version_id": init["version_id"],
                                             "parts": parts})
        return str(done["asset_id"]), str(done["version_id"])

    def comments(self, asset_id: str) -> list[dict]:
        return self.get(f"/assets/{asset_id}/comments")

    def resolve(self, comment_id: str) -> None:
        self.post(f"/comments/{comment_id}/resolve")
