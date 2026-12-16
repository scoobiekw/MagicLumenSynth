"""Advertise MagicLumenSynth's OSC port on the local network (DNS-SD over multicast DNS, the
Bonjour/Zeroconf that Resolume also uses), so controllers find it without typing an address:
TouchOSC's connection dialog lists it under Browse, with this computer's address and the OSC port.

The service is "MagicLumenSynth on <computer>" of type _osc._udp, pointing at <computer>-lumensynth.local
and its LAN IPv4 addresses (RFC 6762, RFC 6763); each network is told only its own address, so a
tablet never picks one it can't reach (a virtual adapter's). It answers queries for the service type, its
instance, its host name and the list of service types; announces itself twice as it starts, and
says goodbye (TTL 0) as it stops. A query from a port other than 5353 (a one-shot "legacy" query)
is answered to its sender, with its id and questions, as RFC 6762 6.7 says.

Beside it, under the same name and host name, the OSCQuery server (oscquery.py) is advertised as
_oscjson._tcp on its own port, so OSCQuery clients (Chataigne, ossia score) find the parameter tree;
and, while it serves, the TouchOSC layout server (touchosc_serve.py) as _lxeditor._tcp, as TouchOSC's
editor advertises itself, so TouchOSC lists it among editors to connect to (Advertiser.also).

No extra dependencies: the standard library's sockets and a little of DNS's wire format. If UDP
5353 can't be shared on this computer, the app runs on and `error` says why.
"""
import re
import socket
import struct
import threading
import time

GROUP, MDNS_PORT = "224.0.0.251", 5353
SERVICE = "_osc._udp.local"
OSCQUERY_SERVICE = "_oscjson._tcp.local"         # an OSCQuery server's HTTP port
SERVICES = "_services._dns-sd._udp.local"       # what lists every service type on the network
A, PTR, TXT, SRV, ANY = 1, 12, 16, 33, 255
IN, CACHE_FLUSH, UNICAST = 1, 0x8000, 0x8000
HOST_TTL, OTHER_TTL = 120, 4500                 # seconds, as RFC 6762 10 suggests
DEFAULT_PORT = 9010                             # osc.OSC_PORT: other ports are named in the instance


def label(text):
    """A DNS label from a computer's name: letters, digits and hyphens, at most 63 bytes."""
    return (re.sub(r"[^A-Za-z0-9-]+", "-", text).strip("-") or "computer")[:63]


def encode_name(name):
    out = b""
    for part in name.rstrip(".").split("."):
        raw = part.encode("utf-8")[:63]
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def read_name(data, at):
    """(name, offset after it) of the name at `at` in a DNS message, following compression."""
    parts, end, seen = [], None, 0
    while True:
        n = data[at]
        if n & 0xC0 == 0xC0:                    # a pointer to the rest of the name
            if end is None:
                end = at + 2
            at = ((n & 0x3F) << 8) | data[at + 1]
            seen += 1
            if seen > 32:
                raise ValueError("a name that points in a loop")
            continue
        if n == 0:
            return ".".join(parts), (at + 1 if end is None else end)
        parts.append(data[at + 1:at + 1 + n].decode("utf-8", "replace"))
        at += 1 + n


def questions(data):
    """A DNS message's (id, flags, [(name, type, class)]); ValueError if it isn't one."""
    try:
        qid, flags, qd = struct.unpack("!HHH", data[:6])
        at, out = 12, []
        for _ in range(qd):
            name, at = read_name(data, at)
            qtype, qclass = struct.unpack("!HH", data[at:at + 4])
            at += 4
            out.append((name, qtype, qclass))
        return qid, flags, out
    except (struct.error, IndexError) as e:
        raise ValueError(f"not a DNS message: {e}") from e


def record(name, rtype, rdata, ttl, flush=False):
    return encode_name(name) + struct.pack("!HHIH", rtype, IN | (CACHE_FLUSH if flush else 0), ttl, len(rdata)) + rdata


def message(answers, additionals=(), qid=0, asked=()):
    """A response: authoritative, with the questions it answers if it is a legacy one (`asked`)."""
    head = struct.pack("!HHHHHH", qid, 0x8400, len(asked), len(answers), 0, len(additionals))
    q = b"".join(encode_name(n) + struct.pack("!HH", t, c & ~UNICAST) for n, t, c in asked)
    return head + q + b"".join(answers) + b"".join(additionals)


class Advert:
    """The records of one service: `instance` (its name as listed), `host` (a .local name),
    `port` and the IPv4 `addresses` the host name stands for; `service` its type (OSC's, else
    OSCQUERY_SERVICE's or another); `txt` its TXT record's strings ("key=value")."""

    def __init__(self, instance, host, port, addresses, service=SERVICE, txt=()):
        self.instance, self.host, self.port = instance, host, int(port)
        self.addresses = sorted(addresses)
        self.service = service
        self.full = f"{instance}.{service}"
        self.txt = b"".join(bytes((len(t.encode()),)) + t.encode() for t in txt) or b"\x00"

    def records(self, ttl=None, address=None):
        """{(name lowered, type): [record bytes]}: TTL 0 says goodbye; `address`: the one the host
        name stands for (the network it goes out on), else all of them."""
        t = (lambda d: d) if ttl is None else (lambda d: ttl)
        return {
            (self.service.lower(), PTR): [record(self.service, PTR, encode_name(self.full), t(OTHER_TTL))],
            (SERVICES.lower(), PTR): [record(SERVICES, PTR, encode_name(self.service), t(OTHER_TTL))],
            (self.full.lower(), SRV): [record(self.full, SRV, struct.pack("!HHH", 0, 0, self.port)
                                              + encode_name(self.host), t(HOST_TTL), flush=True)],
            (self.full.lower(), TXT): [record(self.full, TXT, self.txt, t(OTHER_TTL), flush=True)],
            (self.host.lower(), A): [record(self.host, A, socket.inet_aton(ip), t(HOST_TTL), flush=True)
                                     for ip in ([address] if address else self.addresses)],
        }

    def announced(self, ttl=None, address=None):
        """The records an announcement carries (see announcement)."""
        rs = self.records(ttl, address)
        return [r for k in ((self.service.lower(), PTR), (self.full.lower(), SRV),
                            (self.full.lower(), TXT), (self.host.lower(), A)) for r in rs[k]]

    def announcement(self, ttl=None, address=None):
        """Every record in one response (TTL 0: a goodbye), for the network of `address`."""
        return announcement([self], ttl, address)

    def answer(self, data, legacy=False, address=None):
        """The response to the query `data`, or None if it asks nothing of ours (see answer)."""
        return answer([self], data, legacy, address)


def announcement(adverts, ttl=None, address=None):
    """Every record of the Adverts in one response (TTL 0: a goodbye), for the network of `address`."""
    out = []
    for advert in adverts:
        out += [r for r in advert.announced(ttl, address) if r not in out]     # the host name's once
    return message(out)


def answer(adverts, data, legacy=False, address=None):
    """The response to the query `data` for the Adverts, or None if it asks nothing of theirs.
    `legacy`: it came from a port other than 5353, so the response carries its id and questions.
    `address`: the network it goes out on (see Advert.records)."""
    try:
        qid, flags, asked = questions(data)
    except ValueError:
        return None
    if flags & 0x8000:                          # a response, not a query
        return None
    records = [a.records(address=address) for a in adverts]
    answers, extra, ours = [], [], []
    want = {SRV: [SRV], TXT: [TXT], A: [A], PTR: [PTR], ANY: [PTR, SRV, TXT, A]}
    for name, qtype, qclass in asked:
        found = [r for rs in records for t in want.get(qtype, ()) for r in rs.get((name.lower(), t), ())]
        if not found:
            continue
        ours.append((name, qtype, qclass))
        answers += [r for r in found if r not in answers]
        for advert, rs in zip(adverts, records):
            if name.lower() in (advert.service.lower(), advert.full.lower()):   # what a browser asks next
                for k in ((advert.full.lower(), SRV), (advert.full.lower(), TXT), (advert.host.lower(), A)):
                    extra += [r for r in rs[k] if r not in answers and r not in extra]
    if not answers:
        return None
    return message(answers, extra, qid if legacy else 0, ours if legacy else ())


def lan_addresses():
    """This computer's IPv4 addresses other than loopback and link-local."""
    ips = set()
    try:
        ips |= {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    try:                                        # the one the default route leaves by (sends nothing)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.", "0.")))


def route_to(ip):
    """This computer's address that `ip` is reached from (sends nothing), or None."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((ip, MDNS_PORT))
            return s.getsockname()[0]
    except OSError:
        return None


def service_name(port, computer=None):
    """The name the app is listed by: "MagicLumenSynth on <computer>", with its OSC port if it
    isn't the usual one (also the OSCQuery server's NAME)."""
    computer = computer or socket.gethostname().split(".")[0]
    return f"MagicLumenSynth on {computer}" + ("" if int(port) == DEFAULT_PORT else f" ({port})")


def advert_for(port, computer=None, addresses=None, service=SERVICE, name_port=None, txt=()):
    """This computer's Advert of `port` as a `service` (OSC's, else OSCQUERY_SERVICE's or
    another), named for the OSC port `name_port` (else `port`), with TXT strings `txt`."""
    computer = computer or socket.gethostname().split(".")[0]
    return Advert(service_name(port if name_port is None else name_port, computer),
                  f"{label(computer)}-lumensynth.local",
                  port, lan_addresses() if addresses is None else addresses, service, txt)


class Advertiser:
    """Answers multicast DNS for an Advert, on a thread, until stop()."""

    def __init__(self):
        self.adverts, self.sock, self.thread, self.error = [], None, None, ""
        self.extra = {}                     # service -> (port, txt): also's, kept across start()

    def start(self, port, oscquery_port=None):
        """Advertise the OSC port `port`, and the OSCQuery server's `oscquery_port` if given (and
        what also() added)."""
        self.stop()
        self.error = ""
        advert = advert_for(port)
        adverts = [advert] + ([advert_for(oscquery_port, addresses=advert.addresses, service=OSCQUERY_SERVICE,
                                          name_port=port)] if oscquery_port else [])
        adverts += [advert_for(p, addresses=advert.addresses, service=service, name_port=port, txt=txt)
                    for service, (p, txt) in self.extra.items()]
        if not advert.addresses:
            self.error = "no network address to advertise on"
            return False
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            s.bind(("", MDNS_PORT))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            joined = 0
            for ip in advert.addresses:
                try:
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                 socket.inet_aton(GROUP) + socket.inet_aton(ip))
                    joined += 1
                except OSError:
                    pass
            if not joined:
                raise OSError("couldn't join the mDNS group on any network")
            s.settimeout(0.5)
        except OSError as e:
            self.error = f"Can't advertise OSC (mDNS, UDP {MDNS_PORT}): {e}"
            return False
        self.adverts, self.sock = adverts, s
        self.thread = threading.Thread(target=self._loop, args=(s,), name="advertise", daemon=True)
        self.thread.start()
        return True

    def also(self, service, port=None, txt=()):
        """Advertise `port` as a `service` too, beside the OSC port and under its name, from now
        on (announced at once while running), or no longer (`port` None: a goodbye)."""
        if port is None:
            self.extra.pop(service, None)
        else:
            self.extra[service] = (int(port), tuple(txt))
        s = self.sock
        if s is None or not self.adverts:
            return
        first = self.adverts[0]
        gone = [a for a in self.adverts if a.service == service]
        came = [] if port is None else [advert_for(port, addresses=first.addresses, service=service,
                                                   name_port=first.port, txt=txt)]
        self.adverts = [a for a in self.adverts if a.service != service] + came
        if gone:
            self._multicast(s, lambda ip: announcement(gone, ttl=0, address=ip))
        if came:
            self._multicast(s, lambda ip: announcement(came, address=ip))

    def _multicast(self, s, make):
        """Send make(address) out of each network it is on (skipping None)."""
        for ip in self.adverts[0].addresses:
            data = make(ip)
            if data is None:
                continue
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                s.sendto(data, (GROUP, MDNS_PORT))
            except OSError:
                pass

    def _loop(self, s):
        def announce(address):
            return announcement(self.adverts, address=address)
        self._multicast(s, lambda ip: announce(address=ip))
        again = time.monotonic() + 1.0          # RFC 6762 8.3: announce twice, a second apart
        while self.sock is s:
            if again and time.monotonic() >= again:
                self._multicast(s, lambda ip: announce(address=ip))
                again = None
            try:
                data, sender = s.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                break
            if sender[1] != MDNS_PORT:          # a legacy query: to its sender, from its network
                reply = answer(self.adverts, data, legacy=True, address=route_to(sender[0]))
                try:
                    if reply is not None:
                        s.sendto(reply, sender)
                except OSError:
                    pass
            else:
                self._multicast(s, lambda ip: answer(self.adverts, data, address=ip))

    def stop(self):
        s, self.sock = self.sock, None
        if s is None:
            return
        try:
            self._multicast(s, lambda ip: announcement(self.adverts, ttl=0, address=ip))     # goodbye
        finally:
            s.close()
            if self.thread:
                self.thread.join(timeout=2)

    def status(self):
        return {"name": self.adverts[0].instance if self.sock else None, "error": self.error,
                "services": [a.service for a in self.adverts] if self.sock else []}
