"""Guard for our home-network tools (no login): only the tool's own pages may send commands.
Copy next to the app, then:  from guard import Guard   /   class H(Guard, BaseHTTPRequestHandler)
- Host must be one of our own addresses (stops a foreign name that points at this server).
- A command (anything but GET/HEAD) sent by a browser must come from the same address it goes to.
- Programs without a browser (curl, n8n, scripts) send no Origin and keep working.
- Foreign pages can't show the tool inside a frame.
Master copy: helper/guard.py"""
OWN = {"192.0.2.10", "192.0.2.20", "127.0.0.1", "localhost", "172.17.0.1"}


def refused(method, headers):
    host = (headers.get("Host") or "").strip().lower()
    if host and host.rsplit(":", 1)[0] not in OWN:
        return True
    if method in ("GET", "HEAD"):
        return False
    origin = headers.get("Origin")
    if origin is not None:
        return origin.strip().lower() != "http://" + host
    return (headers.get("Sec-Fetch-Site") or "none").lower() not in ("same-origin", "none")


class Guard:
    def parse_request(self):
        if not super().parse_request():
            return False
        if not refused(self.command, self.headers):
            return True
        self.close_connection = True          # the rest of a refused request is not read
        body = '{"error": "Refused: this command did not come from the tool.s own page."}'.encode()
        self.send_response(403)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        return False

    def end_headers(self):
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()
