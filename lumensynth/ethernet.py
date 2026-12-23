"""Which of this computer's IPv4 addresses are on an Ethernet cable, for the web controller's QR code
(web_controller.py): a show's tablets reach the computer through the router it is cabled to.

Windows alone tells: elsewhere wired() is empty, and the links keep the default route's order."""
import ctypes
import socket
import struct
import sys

ETHERNET = 6                    # IF_TYPE_ETHERNET_CSMACD, which virtual adapters and Bluetooth's also say they are
UP = 1                          # IfOperStatusUp
HARDWARE = 1                    # InterfaceAndOperStatusFlags' HardwareInterface: a real adapter


class _Row(ctypes.Structure):   # MIB_IF_ROW2 (netioapi.h)
    _fields_ = [("luid", ctypes.c_uint64), ("index", ctypes.c_uint32), ("guid", ctypes.c_ubyte * 16),
                ("alias", ctypes.c_uint16 * 257), ("description", ctypes.c_uint16 * 257),
                ("address_length", ctypes.c_uint32), ("address", ctypes.c_ubyte * 32), ("permanent", ctypes.c_ubyte * 32),
                ("mtu", ctypes.c_uint32), ("type", ctypes.c_uint32), ("tunnel", ctypes.c_uint32),
                ("media", ctypes.c_uint32), ("medium", ctypes.c_uint32), ("access", ctypes.c_uint32),
                ("direction", ctypes.c_uint32), ("flags", ctypes.c_ubyte), ("status", ctypes.c_uint32),
                ("admin", ctypes.c_uint32), ("connected", ctypes.c_uint32), ("network", ctypes.c_ubyte * 16),
                ("connection", ctypes.c_uint32), ("speeds_and_counts", ctypes.c_uint64 * 20)]


def is_wired(type, flags, status):
    """Whether an adapter is a real Ethernet one with its cable in."""
    return type == ETHERNET and bool(flags & HARDWARE) and status == UP


def _addresses(dll):
    """[(IPv4 address, its adapter's index)], from GetIpAddrTable."""
    size = ctypes.c_uint32(0)
    dll.GetIpAddrTable(None, ctypes.byref(size), False)
    table = ctypes.create_string_buffer(size.value)
    if dll.GetIpAddrTable(table, ctypes.byref(size), False) != 0:
        return []
    count, = struct.unpack_from("<I", table, 0)
    rows = [struct.unpack_from("<4sI", table, 4 + 24 * k) for k in range(count)]        # MIB_IPADDRROW: 24 bytes each
    return [(socket.inet_ntoa(ip), index) for ip, index in rows]


def wired():
    """This computer's IPv4 addresses on Ethernet: a set, empty when there are none or it can't tell."""
    if sys.platform != "win32":
        return set()
    try:
        dll = ctypes.WinDLL("iphlpapi")
        found = set()
        for ip, index in _addresses(dll):
            row = _Row(index=index)
            if dll.GetIfEntry2(ctypes.byref(row)) == 0 and is_wired(row.type, row.flags, row.status):
                found.add(ip)
        return found
    except (OSError, AttributeError, struct.error):
        return set()
