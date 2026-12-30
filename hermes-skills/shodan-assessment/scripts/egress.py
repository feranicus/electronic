"""egress.py - stored-only mode: this process may talk to data providers and to nobody else.

For a company under attack. arm() is the FIRST call of the incident run (entry_point.py), which is its own process. Python
reports every name lookup, connection and child process to the hook, and the hook can not be taken out again. What is refused
is written down: a refused call must never look like "no answer".

It is a guard against our own mistakes, not a wall against hostile code.
"""
import sys

PROVIDERS = frozenset({"api.shodan.io"})
_state = {"on": False, "hosts": PROVIDERS, "ips": set(), "blocked": [], "asked": set()}


class EgressBlocked(OSError):
    pass


def _host(h):
    return (h.decode("ascii", "replace") if isinstance(h, bytes) else str(h or "")).rstrip(".").lower()


def _deny(what, target):
    _state["blocked"].append((what, target))
    raise EgressBlocked("stored-only mode refused %s to %s" % (what, target))


def _hook(event, args):
    if not _state["on"]:
        return
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        if _host(args[0]) not in _state["hosts"] and _host(args[0]) not in _state["ips"]:
            _deny("dns lookup", _host(args[0]))
    elif event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        addr = args[1]
        if isinstance(addr, tuple) and _host(addr[0]) not in _state["ips"] | _state["hosts"]:
            _deny("connection", _host(addr[0]))
    elif event in ("subprocess.Popen", "os.system", "os.posix_spawn", "os.exec", "os.fork"):
        _deny("child process", str(args[0]) if args else event)


def arm(hosts=PROVIDERS, resolve=None):
    """Resolve the providers once and keep the answer, then close the door. A provider that gives another address in the
    middle of the run would be refused otherwise. An unreachable provider stays unreachable, it is not an open door."""
    import socket
    real, kept, ips = resolve or (lambda h: socket.getaddrinfo(h, 443, proto=socket.IPPROTO_TCP)), {}, set()
    for h in hosts:
        try:
            kept[h] = list(real(h))
            ips |= {a[4][0] for a in kept[h]}
        except OSError:
            pass
    first = socket.getaddrinfo

    def pinned(host, port, *a, **k):
        h = _host(host)
        if h in kept:
            _state["asked"].add(h)
            return [(x[0], x[1], x[2], x[3], (x[4][0], int(port or 443)) + tuple(x[4][2:])) for x in kept[h]]
        return first(host, port, *a, **k)
    socket.getaddrinfo = pinned
    _state.update(hosts=frozenset(hosts), ips=ips, blocked=[], asked=set(), on=True)
    sys.addaudithook(_hook)


def receipt():
    return {"mode": "stored data only" if _state["on"] else "normal", "contacted": sorted(_state["asked"]),
            "blocked": ["%s: %s" % b for b in _state["blocked"]]}
