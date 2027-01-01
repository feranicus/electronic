"""dnsq.py - questions to the name system. Two roads:

    get()     a normal question, over the resolver of this machine
    at()      a question straight to the servers of one zone. The lists (Spamhaus, URIBL and others) refuse questions that come over a big shared resolver, as
              clouds have them, so we do the walk ourselves, as an own resolver does. The servers of a zone are looked up each time, never written down

Every answer has three states: a list of values, [] = asked and nothing there, None = could not ask. None is never read as "clean".
"""
import threading
import time

WAIT = 4.0


class Dns:
    def __init__(self, wait=WAIT):
        import dns.resolver
        self.res = dns.resolver.Resolver()
        self.res.lifetime = self.res.timeout = wait
        self.wait, self._zones, self._lock = wait, {}, threading.Lock()

    def get(self, name, kind="A"):
        import dns.exception
        import dns.resolver
        try:
            a = self.res.resolve(str(name).rstrip(".") + ".", kind, search=False)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except (dns.exception.DNSException, OSError, ValueError, UnicodeError):
            return None
        if kind == "TXT":
            return [b"".join(r.strings).decode("utf-8", "replace") for r in a]
        if kind == "MX":
            return [str(r.exchange).rstrip(".").lower() for r in sorted(a, key=lambda r: r.preference)]
        return [str(r).rstrip(".").lower() for r in a]

    def ptr(self, ip):
        import dns.reversename
        return self.get(str(dns.reversename.from_address(ip)).rstrip("."), "PTR")

    def servers(self, zone):
        """Addresses of the name servers that answer for this zone. Remembered for this run only."""
        with self._lock:
            if zone in self._zones:
                return self._zones[zone]
        parts, out = zone.split("."), []
        for n in range(len(parts) - 1):
            ns = self.get(".".join(parts[n:]), "NS")
            if ns:
                for h in ns[:6]:
                    out += (self.get(h, "A") or [])[:2]
                break
        with self._lock:
            self._zones[zone] = out[:8]
        return self._zones[zone]

    def at(self, name, zone, kind="A"):
        """-> [values] | [] | None. Follows a referral to the servers below, at most three times."""
        import dns.exception
        import dns.flags
        import dns.message
        import dns.query
        import dns.rcode
        import dns.rdatatype
        ask, end = self.servers(zone), time.monotonic() + 3 * self.wait
        for _step in range(4):
            deeper = []
            for ip in ask[:4]:
                if time.monotonic() > end:
                    return None
                try:
                    q = dns.message.make_query(name + "." + zone + ".", kind)
                    q.flags &= ~dns.flags.RD
                    r = dns.query.udp(q, ip, timeout=min(2.5, self.wait), ignore_unexpected=True)
                except (dns.exception.DNSException, OSError, ValueError):
                    continue
                if r.rcode() == dns.rcode.NXDOMAIN:
                    return []
                if r.rcode() != dns.rcode.NOERROR:
                    continue
                want = dns.rdatatype.from_text(kind)
                got = [x for s in r.answer if s.rdtype == want for x in s]
                if got:
                    return [b"".join(x.strings).decode("utf-8", "replace") if kind == "TXT" else str(x) for x in got]
                down = [str(x.target).rstrip(".") for s in r.authority if s.rdtype == dns.rdatatype.NS for x in s]
                if not down:
                    return []
                glue = {str(s.name).rstrip("."): [str(x) for x in s] for s in r.additional if s.rdtype == dns.rdatatype.A}
                for h in down[:4]:
                    deeper += (glue.get(h) or self.get(h, "A") or [])[:1]
                break
            if not deeper:
                return None
            ask = deeper
        return None
