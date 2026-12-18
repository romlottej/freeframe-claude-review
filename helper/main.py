"""Real wiring for app.create_app: FreeFrame API (owner check + Claude account), links.json, bridge over SSH."""
import os
import subprocess
from pathlib import Path

import httpx

import links
from app import create_app

API = os.environ.get("API_INTERNAL_URL", "http://api:8000")
MAX_PICTURE_BYTES = 20 * 1024 * 1024
ROOT = Path(os.environ.get("REVIEWS_DIR", "/reviews"))


class Deps:
    """Reads go out with the caller's own login (the owner), so every project the owner can open works."""
    def __init__(self):
        self.http = httpx.Client(timeout=30)

    def _get(self, path, auth, **params):
        r = self.http.get(API + path, headers={"Authorization": auth}, params=params)
        r.raise_for_status()
        return r.json()

    def me(self, auth: str):
        if not auth.startswith("Bearer "):
            return None
        r = self.http.get(f"{API}/auth/me", headers={"Authorization": auth})
        return r.json() if r.status_code == 200 else None

    def get_comments(self, asset_id, auth):
        return self._get(f"/assets/{asset_id}/comments", auth)

    def asset_info(self, asset_id, version_id, auth):
        asset = self._get(f"/assets/{asset_id}", auth)
        version = next(v for v in self._get(f"/assets/{asset_id}/versions", auth) if str(v["id"]) == str(version_id))
        return asset, version

    def download(self, asset_id, version_id, dst: Path, auth) -> Path:
        q = {"version_id": version_id, "download": "true", "rendition": "original"}
        try:
            url = self._get(f"/assets/{asset_id}/stream", auth, **q)["url"]
        except httpx.HTTPStatusError:
            q.pop("rendition")
            url = self._get(f"/assets/{asset_id}/stream", auth, **q)["url"]
        out = dst / "video"
        with self.http.stream("GET", url, timeout=600) as r, out.open("wb") as f:
            r.raise_for_status()
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
        return out

    def fetch_picture(self, url: str) -> bytes:
        data = bytearray()
        with self.http.stream("GET", url, timeout=60) as r:  # a signed storage link: no login goes with it
            r.raise_for_status()
            for chunk in r.iter_bytes(1 << 20):
                data += chunk
                if len(data) > MAX_PICTURE_BYTES:
                    raise ValueError("picture too large")
        return bytes(data)

    def link_for(self, asset_id):
        return links.link_for(asset_id, ROOT / "links.json")

    def bridge(self, job, pkg):
        subprocess.run(["ssh", "-i", "/keys/ff_bridge", "-o", "StrictHostKeyChecking=yes",
                        "-o", "UserKnownHostsFile=/keys/known_hosts", "-o", "ConnectTimeout=10",
                        "me@172.17.0.1", "job", job, pkg], check=True, capture_output=True, timeout=60)


app = create_app(owner_id=os.environ["FF_OWNER_ID"], root=ROOT, deps=Deps(),
                 agent=os.environ.get("REVIEW_AGENT_NAME", "Claude"))
