"""SSRF-safe docs fetcher: https only, public IPs only, redirects re-checked, size and time capped."""
import ipaddress, re, socket
from urllib.parse import urlparse, urljoin
import requests

class Blocked(Exception):
    pass

def _check(url):
    u = urlparse(url)
    if u.scheme != "https": raise Blocked("Only https:// documentation URLs are allowed.")
    if not u.hostname: raise Blocked("Invalid URL.")
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or 443)}
    except socket.gaierror:
        raise Blocked("Could not resolve %s." % u.hostname)
    for ip in ips:
        a = ipaddress.ip_address(ip)
        if a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast:
            raise Blocked("The address points to a private network (%s). Use the public developer docs URL." % ip)

def fetch(url, max_bytes=2_000_000):
    for _ in range(4):
        _check(url)
        r = requests.get(url, timeout=10, allow_redirects=False, stream=True, headers={"User-Agent": "CloudEagleIntegrationBuilder-prototype"})
        if r.is_redirect or r.status_code in (301, 302, 303, 307, 308):
            url = urljoin(url, r.headers.get("Location", "")); continue
        body = r.raw.read(max_bytes, decode_content=True)
        text = body.decode("utf-8", "replace")
        m = re.search(r"<title>(.*?)</title>", text, re.S | re.I)
        return {"url": url, "status": r.status_code, "bytes": len(body), "title": (m.group(1).strip() if m else ""), "text": text}
    raise Blocked("Too many redirects.")
