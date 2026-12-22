"""A TCP port for a server on every address (0.0.0.0), had alone on this computer.

Windows lets a server bind a port on every address while another program holds the same port
on 127.0.0.1 alone, and then gives 127.0.0.1's connections to the other program: the server
runs, tablets on the network reach it, and this computer's own browser gets the other program's
page (ASUS's Armoury Crate holds 9012, 9013 and 9014 so: its page is a white one; the two were
OSCQuery's and the web controller's defaults until 0.3.22, settings.FORMER_PORTS). Python's HTTP
servers ask for SO_REUSEADDR besides, which on Windows lets two programs bind the very same
address. So the app's servers on every address (the web controller, OSCQuery, the layout served
to TouchOSC) bind with bind() here, which fails where another program has the port on any
address, and say refusal() of the error in their status: a port the user chose is never
swapped for another, since tablets keep its link on their Home Screens.

Windows: SO_EXCLUSIVEADDRUSE, which refuses the port while any socket has it on any address,
and keeps later programs off it. Elsewhere: SO_REUSEADDR, so a server stopped can start again
at once; Linux still refuses a port something listens on, on any address, and macOS, which
would let 0.0.0.0 bind beside 127.0.0.1, is asked for 127.0.0.1 first."""
import errno
import socket
from http.server import ThreadingHTTPServer

LOOPBACK = "127.0.0.1"
EVERY = "0.0.0.0"
TAKEN = "another program on this computer has that port"


def bind(sock, address):
    """Bind a server's socket to `address` ((host, port); port 0: any free one), alone on its
    port; OSError if it can't be had, EADDRINUSE where another program has it."""
    host, port = address
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):          # Windows
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if port and host == EVERY:
            with socket.socket() as probe:              # macOS: is it free on 127.0.0.1 too?
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind((LOOPBACK, port))
    sock.bind(address)


def refusal(error):
    """What a server's status says of the OSError its bind raised."""
    return TAKEN if error.errno == errno.EADDRINUSE else str(error)


class HttpServer(ThreadingHTTPServer):
    """An HTTP server alone on its port (bind()), each request on a daemon thread. Binding
    doesn't look up the computer's name, as HTTPServer's does (socket.getfqdn): where the lookup
    gets no answer that held start-up past 30 s (app._Server)."""
    allow_reuse_address = False             # bind() asks for what each system needs
    daemon_threads = True

    def server_bind(self):
        bind(self.socket, self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address[:2]
