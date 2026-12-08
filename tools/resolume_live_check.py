"""Live check of the Resolume status check (#57, scoobiekw/LiquidTurntable#44) against a real
Resolume: a headless Host asks Resolume's OSC input for its tempo (`?` queries only; nothing
else is sent to Resolume) and listens for the answers on Resolume's OSC output port, then reports
whether `resolume` leads the master clock, at what BPM, and how fresh its answers stay.

    python tools/resolume_live_check.py [--port 3332] [--listen-port 3335] [--address 127.0.0.1]
                                        [--seconds 6]

Exit 0 if resolume leads at the end with fresh answers, else 1.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lumensynth import Host  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--address", default="127.0.0.1", help="Resolume's OSC input address")
    ap.add_argument("--port", type=int, default=7000, help="Resolume's OSC input port")
    ap.add_argument("--listen-port", type=int, default=3335, help="Resolume's OSC output port")
    ap.add_argument("--seconds", type=float, default=6.0)
    args = ap.parse_args(argv)
    with Host((8, 6)) as host:
        for address, value in (("resolume_address", args.address), ("resolume_port", args.port),
                               ("resolume_listen_port", args.listen_port)):
            assert host.apply_control_message(f"/lumensynth/{address}", [value]), address
        host.resolume_poll.start()
        start, worst_age, samples = time.monotonic(), 0.0, []
        try:
            while (elapsed := time.monotonic() - start) < args.seconds:
                host.set_time(elapsed)
                clock = host.status()["clock"]
                last = host.resolume.last_tempo
                age = None if last is None else host.time - last
                if age is not None and elapsed > 1.0:
                    worst_age = max(worst_age, age)
                samples.append((elapsed, clock["leader"], clock["bpm"], age))
                time.sleep(0.1)
            status = host.status()
        finally:
            host.resolume_poll.stop()
    clock, poll = status["clock"], status["resolume"]
    source = next(s for s in clock["sources"] if s["id"] == "resolume")
    for t, leader, bpm, age in samples[::10]:
        print(f"{t:5.2f} s  leader {leader:9}  bpm {bpm:7.2f}  last answer "
              + ("none" if age is None else f"{age:.2f} s ago"))
    print(f"queries sent {poll['sent']}, listening on {poll['listening']}, "
          f"errors: {poll['error'] or '-'} / {poll['listen_error'] or '-'}")
    print(f"leader {clock['leader']}, clock bpm {clock['bpm']:.2f}, resolume bpm {source['bpm']}, "
          f"alive {source['alive']}, worst answer age after 1 s {worst_age:.2f} s")
    ok = clock["leader"] == "resolume" and source["alive"] and worst_age < 1.5
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
