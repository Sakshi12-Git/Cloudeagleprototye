"""Spec -> integration code. Deterministic, spec-driven templates (no LLM in this step of the prototype).
inject_defect=True emits a known pagination bug so the error -> suggested-fix loop can be demonstrated."""

CLIENT = '''"""Calendly API client (generated). Read-only: GET requests only."""
import logging, random, time
import requests

log = logging.getLogger("calendly")


class ApiError(Exception):
    pass


class AuthError(ApiError):
    pass


class CalendlyClient:
    def __init__(self, token, base_url="https://api.calendly.com", max_retries=5, timeout=15, sleep=time.sleep):
        self.base_url, self.max_retries, self.timeout, self.sleep = base_url.rstrip("/"), max_retries, timeout, sleep
        self.retries = 0
        self.session = requests.Session()
        self.session.headers["Authorization"] = "Bearer " + token  # token is never logged

    def _get(self, url, params=None):
        for attempt in range(self.max_retries + 1):
            r = self.session.get(url, params=params, timeout=self.timeout)
            log.info("GET %s -> %s (remaining=%s)", url.split("?")[0], r.status_code, r.headers.get("X-RateLimit-Remaining"))
            if r.status_code in (401, 403):
                raise AuthError("Access denied (%s). Check the token and its scopes." % r.status_code)
            if r.status_code == 429 or 500 <= r.status_code < 600:
                wait = float(r.headers.get("Retry-After") or r.headers.get("X-RateLimit-Reset") or 2 ** attempt)
                self.retries += 1
                self.sleep(wait + random.uniform(0, 0.25))
                continue
            if r.status_code >= 400:
                raise ApiError("HTTP %s: %s" % (r.status_code, r.text[:200]))
            return r.json()
        raise ApiError("Gave up after %d retries" % self.max_retries)

    def paginate(self, path, params=None, count=100):
        url, p = self.base_url + path, dict(params or {})
        p.setdefault("count", count)
        while url:
            data = self._get(url, p)
            yield from data.get("collection", [])
            nxt = (data.get("pagination") or {})
%PAGING%

    def me(self):
        return self._get(self.base_url + "/users/me")["resource"]
'''
PAGING_OK = '''            url = nxt.get("next_page")  # follow the server's link exactly; it already carries every parameter
            p = None'''
PAGING_BUG = '''            tok = nxt.get("next_page_token")  # DEFECT: rebuilds the query and drops 'organization'
            url = (self.base_url + path) if tok else None
            p = {"count": count, "page_token": tok}'''

COLLECT = '''"""Collect users and usage (generated)."""
import json, logging, os, sys
from calendly_client import CalendlyClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)


def get_users(client, org):
    return [{"role": m["role"], "name": m["user"]["name"], "email": m["user"]["email"], "uri": m["user"]["uri"]}
            for m in client.paginate("/organization_memberships", {"organization": org})]


def get_usage(client, org, min_start_time=None):
    params = {"organization": org, "status": "active", "sort": "start_time:asc"}
    if min_start_time:
        params["min_start_time"] = min_start_time
    counts = {}
    for ev in client.paginate("/scheduled_events", params):
        for m in ev.get("event_memberships", []):
            counts[m["user"]] = counts.get(m["user"], 0) + 1
    return counts


def mask(email):
    return email[:1] + "***@" + email.split("@")[-1]


def main():
    client = CalendlyClient(os.environ["CALENDLY_TOKEN"], os.environ.get("CALENDLY_BASE_URL", "https://api.calendly.com"))
    org = client.me()["current_organization"]
    users, usage = get_users(client, org), get_usage(client, org)
    print("RESULT " + json.dumps({"users": len(users), "events_counted": sum(usage.values()), "hosts_with_events": len(usage),
                                  "sample": [{"email": mask(u["email"]), "role": u["role"], "events": usage.get(u["uri"], 0)} for u in users[:5]]}))


if __name__ == "__main__":
    main()
'''

TESTS = '''import io, logging, os, unittest
from calendly_client import CalendlyClient, AuthError
from collect import get_users, get_usage

BASE, TOKEN = os.environ["CALENDLY_BASE_URL"], os.environ["CALENDLY_TOKEN"]
ORG = "https://api.calendly.com/organizations/ORG0000000000001"


class T(unittest.TestCase):
    def client(self, token=TOKEN):
        return CalendlyClient(token, BASE, sleep=lambda s: None)

    def test_01_auth_header_accepted(self):
        self.assertEqual(self.client().me()["current_organization"], ORG)

    def test_02_bad_token_raises_clear_error(self):
        with self.assertRaises(AuthError):
            self.client("wrong").me()

    def test_03_paginates_all_pages(self):
        users = list(self.client().paginate("/organization_memberships", {"organization": ORG}, count=10))
        self.assertEqual(len(users), 37, "expected 37 members across 4 pages, got %d" % len(users))

    def test_04_retries_on_429(self):
        c = self.client()
        counts = get_usage(c, ORG)
        self.assertGreaterEqual(c.retries, 1)
        self.assertEqual(sum(counts.values()), 53)

    def test_05_users_mapped(self):
        users = get_users(self.client(), ORG)
        self.assertEqual(len(users), 37)
        self.assertEqual(users[0]["role"], "admin")

    def test_06_token_not_in_logs(self):
        buf = io.StringIO(); h = logging.StreamHandler(buf); logging.getLogger("calendly").addHandler(h)
        logging.getLogger("calendly").setLevel(logging.INFO)
        self.client().me()
        self.assertNotIn(TOKEN, buf.getvalue())


if __name__ == "__main__":
    unittest.main()
'''

def generate(spec, selected_ids, inject_defect=False):
    eps = {e["id"]: e for e in spec["endpoints"]}
    for i in selected_ids:
        if eps[i]["method"] != "GET":
            raise ValueError("Write endpoint %s is not allowed in read-only mode" % eps[i]["path"])
    client = CLIENT.replace("%PAGING%", PAGING_BUG if inject_defect else PAGING_OK)
    return {"calendly_client.py": client, "collect.py": COLLECT, "test_integration.py": TESTS}

FIXES = {"test_03_paginates_all_pages": "Pagination stopped early or failed after page 1. The code rebuilt the query and dropped parameters. Fix: follow pagination.next_page exactly as returned, without rebuilding parameters (Calendly page tokens belong to the original query).",
         "test_02_bad_token_raises_clear_error": "Auth failures are not raised as AuthError. Fix: map HTTP 401/403 to AuthError with a plain message.",
         "test_04_retries_on_429": "Rate-limit responses are not retried. Fix: on 429 wait X-RateLimit-Reset (or Retry-After) seconds with jitter, then retry.",
         "test_06_token_not_in_logs": "The token appears in logs. Fix: never log headers or the token."}
