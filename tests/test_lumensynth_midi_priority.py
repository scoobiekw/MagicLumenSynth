"""Opening a USB MIDI port leaves the app's process priority as it was (scoobiekw/MagicLumenSynth#718).

On Windows 11 with Windows MIDI Services, winmm's MIDI driver (wdmaud2.drv) raises the whole
process that opens a port to HIGH_PRIORITY_CLASS. The app's frame loop, GL and web view then
outrank every normal program, and the keyboard lagged across the system while it ran. UsbMidiInput
puts the priority back after each open; MIDI's own callback thread keeps the driver's timing."""
import os
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import midi  # noqa: E402
from lumensynth.midi import UsbMidiInput  # noqa: E402
from lumensynth.midi import usb_midi_source  # noqa: E402

NORMAL, ABOVE_NORMAL, HIGH = 0x20, 0x8000, 0x80


class Priority:
    """The process's priority class, as the driver and UsbMidiInput see it."""

    def __init__(self, now=NORMAL):
        self.now = now

    def get(self):
        return self.now

    def set(self, value):
        self.now = value


class RaisingPort:
    """A MIDI port whose open raises the process to High, as Windows MIDI Services' driver does."""

    def __init__(self, priority, ports):
        self.priority, self.ports = priority, ports

    def get_ports(self):
        return list(self.ports)

    def open_port(self, port=0, name=None):
        self.priority.set(HIGH)

    def close_port(self):
        pass

    def ignore_types(self, **kw):
        pass

    def set_callback(self, func, data=None):
        pass

    def cancel_callback(self):
        pass

    def send_message(self, message):
        pass


def usb(priority, before=NORMAL):
    priority.now = before
    host = SimpleNamespace(midi_map=SimpleNamespace(message=lambda *a: None, connect=lambda *a: None,
                                                    disconnect=lambda *a: None))
    return UsbMidiInput(host, usb_midi_source(), now=lambda: 0.0, priority=priority,
                        midi_in=lambda: RaisingPort(priority, ["Pad 0"]),
                        midi_out=lambda: RaisingPort(priority, ["Pad 1"]))


def test_opening_a_port_and_its_feedback_port_leaves_the_priority_normal():
    priority = Priority()
    port = usb(priority)
    assert port.open("Pad 0")
    assert port.out_port == "Pad 1"          # the feedback port opened too, after the input's
    assert priority.now == NORMAL


def test_a_priority_set_before_the_app_opened_the_port_is_the_one_kept():
    priority = Priority()
    port = usb(priority, before=ABOVE_NORMAL)
    assert port.open("Pad 0")
    assert priority.now == ABOVE_NORMAL


def test_reopening_a_port_after_closing_it_leaves_the_priority_normal_again():
    priority = Priority()
    port = usb(priority)
    port.open("Pad 0")
    port.close()
    assert port.open("Pad 0")
    assert priority.now == NORMAL


def test_a_failed_open_still_puts_the_priority_back():
    priority = Priority()

    class Taken(RaisingPort):
        def open_port(self, port=0, name=None):
            self.priority.set(HIGH)
            raise RuntimeError("taken")

    port = usb(priority)
    port._make = lambda: Taken(priority, ["Pad 0"])
    assert not port.open("Pad 0")
    assert priority.now == NORMAL


def test_the_process_priority_reads_and_sets_this_process_on_windows_and_is_inert_elsewhere():
    p = midi.ProcessPriority()
    if sys.platform != "win32":
        assert p.get() is None
        p.set(NORMAL)                        # does nothing
        return
    before = p.get()
    assert before in (0x40, 0x4000, NORMAL, ABOVE_NORMAL, HIGH, 0x100)   # a priority class Windows names
    p.set(before)
    assert p.get() == before


@pytest.mark.skipif(sys.platform != "win32", reason="Windows MIDI Services' driver is Windows'")
def test_a_real_usb_midi_port_opens_without_raising_the_process():
    rtmidi = pytest.importorskip("rtmidi")
    names = rtmidi.MidiIn().get_ports()
    if not names:
        pytest.skip("no MIDI input port on this machine")
    p = midi.ProcessPriority()
    before = p.get()
    host = SimpleNamespace(midi_map=SimpleNamespace(message=lambda *a: None, connect=lambda *a: None,
                                                    disconnect=lambda *a: None))
    port = UsbMidiInput(host, usb_midi_source(), now=lambda: 0.0)
    try:
        if not port.open(names[0]):
            pytest.skip(f"couldn't open {names[0]}: {port.error}")
        assert p.get() == before
    finally:
        port.close()
        p.set(before)
