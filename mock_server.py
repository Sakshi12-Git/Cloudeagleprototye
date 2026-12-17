"""Spec-derived MOCK of the Calendly API (read-only). It is a simulation, NOT Calendly.
Behaviours: bearer auth (401), cursor pagination with page_token bound to the query,
one 429 on first /scheduled_events call, X-RateLimit headers."""
import base64, hashlib, json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, urlencode

TOKEN = "mock-token"
ORG = "https://api.calendly.com/organizations/ORG0000000000001"
ME = "https://api.calendly.com/users/U00000000000000"
USERS = [{"uri": f"https://api.calendly.com/users/U{i:015d}", "name": f"User {i}", "email": f"user{i}@example.com"} for i in range(37)]
MEMBERS = [{"uri": f"https://api.calendly.com/organization_memberships/M{i:015d}", "role": "admin" if i == 0 else "user", "user": u, "organization": ORG} for i, u in enumerate(USERS)]
EVENTS = [{"uri": f"https://api.calendly.com/scheduled_events/E{i:015d}", "name": "30 Minute Meeting", "status": "active",
           "start_time": f"2026-11-{1 + i % 28:02d}T10:00:00.000000Z", "event_memberships": [{"user": USERS[i % 5]["uri"]}]} for i in range(53)]

def _sig(q):  # token is bound to every query param except page_token (mirrors the community-reported behaviour)
    return hashlib.sha1(urlencode(sorted((k, v[0]) for k, v in q.items() if k != "page_token")).encode()).hexdigest()[:8]

class Mock:
    def __init__(self):
        self.stats = {"requests": 0, "429": 0, "401": 0, "400": 0}
        self.rate_limited_once = False
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def stop(self): self.srv.shutdown(); self.srv.server_close()
    @property
    def url(self): return f"http://127.0.0.1:{self.port}"
    def _handler(self):
        m = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _send(self, code, body, extra=None):
                b = json.dumps(body).encode(); self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("X-RateLimit-Limit", "500"); self.send_header("X-RateLimit-Remaining", "499"); self.send_header("X-RateLimit-Reset", "1")
                for k, v in (extra or {}).items(): self.send_header(k, v)
                self.end_headers(); self.wfile.write(b)
            def do_GET(self):
                m.stats["requests"] += 1
                u = urlparse(self.path); q = parse_qs(u.query)
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    m.stats["401"] += 1; return self._send(401, {"title": "Unauthenticated", "message": "The access token is invalid"})
                if u.path == "/__stats": return self._send(200, m.stats)
                if u.path == "/users/me":
                    return self._send(200, {"resource": {"uri": ME, "name": "Mock Admin", "email": "admin@example.com", "current_organization": ORG}})
                if u.path in ("/organization_memberships", "/scheduled_events"):
                    if u.path == "/scheduled_events" and not m.rate_limited_once:
                        m.rate_limited_once = True; m.stats["429"] += 1
                        return self._send(429, {"title": "Too Many Requests"}, {"X-RateLimit-Remaining": "0"})
                    if q.get("organization", [None])[0] != ORG:
                        m.stats["400"] += 1; return self._send(400, {"title": "Invalid Argument", "message": "organization is required"})
                    data = MEMBERS if u.path == "/organization_memberships" else EVENTS
                    count = min(int(q.get("count", ["20"])[0]), 100); off = 0
                    if "page_token" in q:
                        try:
                            o, s = base64.urlsafe_b64decode(q["page_token"][0]).decode().split(":")
                            if s != _sig(q): raise ValueError
                            off = int(o)
                        except Exception:
                            m.stats["400"] += 1; return self._send(400, {"title": "Invalid Argument", "message": "page_token is invalid"})
                    items = data[off:off + count]; nxt = off + count
                    pg = {"count": len(items), "next_page": None, "next_page_token": None}
                    if nxt < len(data):
                        tok = base64.urlsafe_b64encode(f"{nxt}:{_sig(q)}".encode()).decode()
                        qq = {k: v[0] for k, v in q.items() if k != "page_token"}; qq["page_token"] = tok
                        pg["next_page_token"] = tok; pg["next_page"] = f"{m.url}{u.path}?{urlencode(qq)}"
                    return self._send(200, {"collection": items, "pagination": pg})
                self._send(404, {"title": "Not Found"})
        return H
