"""Advertising the OSC port (advertise.py): DNS-SD over multicast DNS, what TouchOSC's Browse and
Resolume use. Queries here are built byte by byte from DNS's wire format (RFC 1035 4.1) and the
answers read back the same way, so they are checked against the RFCs, not the module's own encoder.
No sockets: what goes on the network is tested through Advert.answer and Advert.announcement."""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth.advertise import OSCQUERY_SERVICE  # noqa: E402
from lumensynth.advertise import Advert  # noqa: E402
from lumensynth.advertise import advert_for  # noqa: E402
from lumensynth.advertise import announcement  # noqa: E402
from lumensynth.advertise import answer  # noqa: E402
from lumensynth.advertise import label  # noqa: E402

A, PTR, TXT, SRV, ANY = 1, 12, 16, 33, 255


def name(*labels):
    return b"".join(bytes([len(x)]) + x.encode() for x in labels) + b"\x00"


def query(*qs, qid=0, flags=0):
    """A query: (encoded name, type[, class]) each."""
    body = b"".join(q[0] + struct.pack("!HH", q[1], q[2] if len(q) > 2 else 1) for q in qs)
    return struct.pack("!HHHHHH", qid, flags, len(qs), 0, 0, 0) + body


def read_name(data, at):
    parts = []
    while data[at]:
        if data[at] >= 0xC0:
            return ".".join(parts + [read_name(data, ((data[at] & 0x3F) << 8) | data[at + 1])[0]]), at + 2
        parts.append(data[at + 1:at + 1 + data[at]].decode())
        at += 1 + data[at]
    return ".".join(parts), at + 1


def parse(data):
    """(id, flags, questions, [(name, type, class, ttl, rdata)] of answers + additionals)."""
    qid, flags, qd, an, ns, ar = struct.unpack("!HHHHHH", data[:12])
    at, qs, rrs = 12, [], []
    for _ in range(qd):
        n, at = read_name(data, at)
        qs.append((n, *struct.unpack("!HH", data[at:at + 4])))
        at += 4
    for _ in range(an + ns + ar):
        n, at = read_name(data, at)
        t, c, ttl, length = struct.unpack("!HHIH", data[at:at + 10])
        at += 10
        rrs.append((n, t, c, ttl, data[at:at + length]))
        at += length
    return qid, flags, qs, rrs, an


ADVERT = Advert("MagicLumenSynth on STUDIO", "STUDIO-lumensynth.local", 9010, ["192.168.1.20"])
INSTANCE = "MagicLumenSynth on STUDIO._osc._udp.local"


def test_browsing_for_osc_finds_the_service_with_its_address_and_port():
    """What a browser asks (PTR _osc._udp.local) is answered with the instance, and with the SRV,
    TXT and address it needs to connect, so it doesn't have to ask again."""
    reply = ADVERT.answer(query((name("_osc", "_udp", "local"), PTR)))
    qid, flags, qs, rrs, answers = parse(reply)
    assert flags & 0x8000 and flags & 0x0400              # a response, authoritative
    assert qid == 0 and qs == [] and answers == 1         # multicast: no id, no questions
    by_type = {t: (n, rd, ttl, c) for n, t, c, ttl, rd in rrs}
    assert by_type[PTR][0] == "_osc._udp.local" and read_name(by_type[PTR][1], 0)[0] == INSTANCE
    n, rd, ttl, c = by_type[SRV]
    priority, weight, port = struct.unpack("!HHH", rd[:6])
    assert n == INSTANCE and port == 9010 and read_name(rd, 6)[0] == "STUDIO-lumensynth.local"
    assert c == 0x8001 and ttl == 120                     # unique, class IN with cache-flush
    assert by_type[A][0] == "STUDIO-lumensynth.local" and by_type[A][1] == bytes([192, 168, 1, 20])
    assert by_type[TXT][1] == b"\x00"                     # an empty TXT is one empty string


def test_a_legacy_query_is_answered_with_its_id_and_question():
    reply = ADVERT.answer(query((name("_osc", "_udp", "local"), PTR), qid=0x1234), legacy=True)
    qid, _, qs, _, _ = parse(reply)
    assert qid == 0x1234 and qs == [("_osc._udp.local", PTR, 1)]


def test_the_instance_and_host_answer_by_name_ignoring_case():
    reply = ADVERT.answer(query((name("MagicLumenSynth on studio", "_OSC", "_udp", "local"), SRV),
                                (name("studio-lumensynth", "local"), A)))
    types = [t for _, t, _, _, _ in parse(reply)[3]]
    assert SRV in types and A in types


def test_the_list_of_service_types_includes_osc():
    _, _, _, rrs, _ = parse(ADVERT.answer(query((name("_services", "_dns-sd", "_udp", "local"), PTR))))
    assert read_name(rrs[0][4], 0)[0] == "_osc._udp.local"


def test_a_compressed_question_is_followed():
    """A second question that points into the first (RFC 1035 4.1.4), as Apple's browsers send."""
    first = name("_http", "_tcp", "local")
    data = query((first, PTR), (b"\x04_osc\x04_udp\xc0\x17", PTR))       # 0x17: "local" in the first
    assert data[0x17:0x1D] == b"\x05local"
    reply = ADVERT.answer(data)
    assert reply is not None and parse(reply)[3][0][0] == "_osc._udp.local"


def test_what_isnt_ours_gets_no_answer():
    assert ADVERT.answer(query((name("_http", "_tcp", "local"), PTR))) is None
    assert ADVERT.answer(query((name("_osc", "_udp", "local"), PTR), flags=0x8400)) is None   # a response
    assert ADVERT.answer(b"\x00\x01") is None


def test_goodbye_has_ttl_0_and_announcing_lists_everything():
    _, _, _, rrs, _ = parse(ADVERT.announcement(ttl=0))
    assert {t for _, t, _, _, _ in rrs} == {PTR, SRV, TXT, A} and all(ttl == 0 for _, _, _, ttl, _ in rrs)
    assert all(ttl > 0 for _, _, _, ttl, _ in parse(ADVERT.announcement())[3])


def test_the_name_says_the_port_when_it_isnt_the_default():
    assert advert_for(9010, "STUDIO", ["10.0.0.2"]).instance == "MagicLumenSynth on STUDIO"
    assert advert_for(9097, "STUDIO", ["10.0.0.2"]).instance == "MagicLumenSynth on STUDIO (9097)"
    assert advert_for(9010, "Studio's PC", ["10.0.0.2"]).host == "Studio-s-PC-lumensynth.local"
    assert label("") == "computer"


def test_each_network_is_told_only_its_own_address():
    two = Advert("MagicLumenSynth on STUDIO", "STUDIO-lumensynth.local", 9010, ["192.168.1.20", "10.0.0.5"])
    browse = query((name("_osc", "_udp", "local"), PTR))
    a = [rd for _, t, _, _, rd in parse(two.answer(browse, address="10.0.0.5"))[3] if t == A]
    assert a == [bytes([10, 0, 0, 5])]
    a = [rd for _, t, _, _, rd in parse(two.announcement(address="192.168.1.20"))[3] if t == A]
    assert a == [bytes([192, 168, 1, 20])]


OSCQUERY = Advert("MagicLumenSynth on STUDIO", "STUDIO-lumensynth.local", 9012, ["192.168.1.20"], OSCQUERY_SERVICE)
BOTH = [ADVERT, OSCQUERY]


def test_browsing_for_oscquery_finds_its_own_port_on_the_same_host():
    """OSCQuery clients (Chataigne) browse _oscjson._tcp: the same name and host, the OSCQuery port."""
    _, _, _, rrs, answers = parse(answer(BOTH, query((name("_oscjson", "_tcp", "local"), PTR))))
    by_type = {t: (n, rd) for n, t, _, _, rd in rrs}
    assert answers == 1
    assert read_name(by_type[PTR][1], 0)[0] == "MagicLumenSynth on STUDIO._oscjson._tcp.local"
    assert struct.unpack("!HHH", by_type[SRV][1][:6])[2] == 9012
    assert by_type[A][1] == bytes([192, 168, 1, 20])


def test_the_list_of_service_types_has_both_and_announcing_lists_both():
    _, _, _, rrs, _ = parse(answer(BOTH, query((name("_services", "_dns-sd", "_udp", "local"), PTR))))
    assert {read_name(rd, 0)[0] for _, _, _, _, rd in rrs} == {"_osc._udp.local", "_oscjson._tcp.local"}
    _, _, _, rrs, _ = parse(announcement(BOTH))
    ports = {struct.unpack("!HHH", rd[:6])[2] for _, t, _, _, rd in rrs if t == SRV}
    assert ports == {9010, 9012}
    assert sum(1 for _, t, _, _, _ in rrs if t == A) == 1       # the host name's address once
