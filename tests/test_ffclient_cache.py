import json
import httpx
import respx
from ffclient import FF

BASE = "http://ff.test"


@respx.mock
def test_second_client_reuses_cached_tokens(tmp_path):
    login = respx.post(f"{BASE}/api/auth/login").mock(return_value=httpx.Response(200, json={"access_token": "A1", "refresh_token": "R1"}))
    respx.get(f"{BASE}/api/auth/me").mock(return_value=httpx.Response(200, json={"id": "u"}))
    FF(BASE, "e@x.com", "pw", cache_dir=tmp_path).me()
    FF(BASE, "e@x.com", "pw", cache_dir=tmp_path).me()
    assert login.call_count == 1


@respx.mock
def test_expired_cached_access_uses_refresh_not_login(tmp_path):
    (tmp_path / "e@x.com.json").write_text(json.dumps({"access": "OLD", "refresh": "R1"}))
    login = respx.post(f"{BASE}/api/auth/login").mock(return_value=httpx.Response(200, json={"access_token": "A9", "refresh_token": "R9"}))
    respx.post(f"{BASE}/api/auth/refresh").mock(return_value=httpx.Response(200, json={"access_token": "A2", "refresh_token": "R2"}))
    respx.get(f"{BASE}/api/auth/me").mock(side_effect=lambda req: httpx.Response(200, json={"id": "u"}) if req.headers["authorization"] == "Bearer A2" else httpx.Response(401))
    FF(BASE, "e@x.com", "pw", cache_dir=tmp_path).me()
    assert login.call_count == 0
    assert json.loads((tmp_path / "e@x.com.json").read_text())["refresh"] == "R2"
