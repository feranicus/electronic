"""names.py - thousands of names looked up without breaking the server's own name service.

31 Dec 2026: the long pass of a bank asked the server's resolver for 2,000 names, 64 at a time. The resolver gave up, and for the next
minutes NOTHING could be found, api.shodan.io included: "Unable to connect to Shodan" on every question, no version 2. And the check
"is this Microsoft's server?" failed too, so Microsoft's addresses stood in the customer's list.

    many names    go to the public resolvers of Google and Cloudflare over HTTPS, by address, on lines that stay open. One answer holds the
                  addresses AND the aliases, so nobody asks a second time whose server it is
    our sources   (Shodan, certificate lists) are remembered: a name that was found once is still found when the name service pauses
    no answer     is "unknown", never "does not exist"
"""
import http.client
import json
import socket
import ssl
import threading
import urllib.parse

OPEN = (("8.8.8.8", "dns.google", "/resolve?name=%s&type=A"), ("1.1.1.1", "cloudflare-dns.com", "/dns-query?name=%s&type=A"))
CACHE_MAX, GIVE_UP = 60000, 6
_mine, _lock = threading.local(), threading.Lock()
_cache, _state = {}, {"good": 0, "bad": 0}


class _Line(http.client.HTTPSConnection):
    """To this address, with the certificate of that name: no name has to be looked up to look up names."""
    def __init__(self, ip, host):
        super().__init__(host, 443, timeout=6, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        self.sock = self._context.wrap_socket(socket.create_connection((self._ip, 443), self.timeout), server_hostname=self.host)


def _https(k, name):
    ip, host, path = OPEN[k]
    lines = _mine.__dict__.setdefault("lines", {})
    for fresh in (False, True):
        c = lines.get(k)
        if c is None or fresh:
            c = lines[k] = _Line(ip, host)
        try:
            c.request("GET", path % urllib.parse.quote(name), headers={"Accept": "application/dns-json"})
            r = c.getresponse()
            body = r.read()
            if r.status != 200:
                raise OSError("HTTP %d" % r.status)
            return json.loads(body)
        except (OSError, http.client.HTTPException, ValueError):
            c.close()
            lines.pop(k, None)
            if fresh:
                raise


def read(name, d):
    """(state, addresses, aliases) of one answer. PURE. state: found | none | unknown."""
    st = d.get("Status") if isinstance(d, dict) else None
    if st not in (0, 3):
        return "unknown", [], []
    ips = [str(a.get("data")) for a in d.get("Answer") or [] if a.get("type") == 1]
    chain = [str(a.get("data") or "").lower().rstrip(".") for a in d.get("Answer") or [] if a.get("type") == 5]
    # "does not exist" can still carry aliases: the name is there, the service behind it is gone (clouds.py)
    return ("found" if ips and st == 0 else "none"), list(dict.fromkeys(ips)) if st == 0 else [], [c for c in chain if c and c != name]


def _system(name):
    """The server's own resolver: the last way, and only a few at a time."""
    try:
        canon, alias, ips = socket.gethostbyname_ex(name)
        return "found", list(ips), [a for a in dict.fromkeys(str(x).lower().rstrip(".") for x in [canon] + list(alias or [])) if a and a != name]
    except socket.gaierror as e:
        return ("none" if e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -5)) else "unknown"), [], []
    except (OSError, UnicodeError):
        return "unknown", [], []


_few = threading.BoundedSemaphore(8)


def look(name, https=None):
    name = str(name or "").strip().lower().rstrip(".")
    if not name or len(name) > 253:
        return "none", [], []
    hit = _cache.get(name)
    if hit:
        return hit
    out = ("unknown", [], [])
    if _state["good"] or _state["bad"] < GIVE_UP:           # never worked in this run: the way is closed here, do not wait for it 5,000 times
        first = hash(name) % 2
        for k in (first, 1 - first):
            try:
                out = read(name, (https or _https)(k, name))
                _state["good"] += 1
            except Exception:
                _state["bad"] += 1
                continue
            if out[0] != "unknown":
                break
    if out[0] == "unknown":
        with _few:
            out = _system(name)
    if out[0] != "unknown":
        with _lock:
            if len(_cache) < CACHE_MAX:
                _cache[name] = out
    return out


def addresses(name):
    return look(name)[1]


def aliases(name):
    """The chain of aliases, [] = none, None = nobody could say."""
    st, _ips, chain = look(name)
    return None if st == "unknown" else chain


# ---------------------------------------------------------------- our own sources
_known, _real = {}, None


def steady():
    """A name this process found once is still found when the name service pauses. Never used in a stored-only run (egress.py)."""
    global _real
    if _real is not None:
        return
    _real = socket.getaddrinfo

    def find(host, port, *a, **k):
        key = (host, port, a, tuple(sorted(k.items())))
        try:
            r = _real(host, port, *a, **k)
            if len(_known) < 500:
                _known[key] = r
            return r
        except socket.gaierror:
            if key in _known:
                return _known[key]
            st, ips, _c = look(host) if isinstance(host, str) and "." in host else ("none", [], [])
            if st == "found" and isinstance(port, (int, str)) and str(port).isdigit():
                return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, int(port))) for ip in ips]
            raise
    socket.getaddrinfo = find
