"""The Measurements store (docs/modulation-sources.md, section 0; #115): input threads offer and
publish Measurements, and the frame thread takes one frozen snapshot a frame."""
import os
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth.measurements import BIPOLAR  # noqa: E402
from lumensynth.measurements import UNIPOLAR  # noqa: E402
from lumensynth.measurements import Measurements  # noqa: E402


def test_a_snapshot_holds_what_was_published_and_later_publishes_dont_change_it():
    store = Measurements()
    store.offer("Tracker 1/x", "x", BIPOLAR)
    store.publish({"Tracker 1/x": -0.25})
    snap = store.take()
    store.publish({"Tracker 1/x": 0.75})
    assert snap.value("Tracker 1/x") == -0.25
    assert store.take().value("Tracker 1/x") == 0.75


def test_a_measurement_nobody_offers_reads_0_and_its_published_values_are_ignored():
    store = Measurements()
    store.publish({"audio/low": 0.8})
    snap = store.take()
    assert snap.value("audio/low") == 0.0
    assert "audio/low" not in snap


def test_an_offered_measurement_reads_0_but_isnt_measured_until_it_is_published():
    store = Measurements()
    store.offer("Tracker 1/area", "area", UNIPOLAR)
    snap = store.take()
    assert snap.value("Tracker 1/area") == 0.0 and not snap.measured("Tracker 1/area")
    store.publish({"Tracker 1/area": 0.0})
    assert store.take().measured("Tracker 1/area")
    assert not store.take().measured("audio/low")          # nobody offers it


def test_a_restart_is_counted_per_name_and_moves_with_a_rename():
    store = Measurements()
    store.offer("Tracker 1/area", "area", UNIPOLAR)
    assert store.take().restarts("Tracker 1/area") == 0
    store.restart(["Tracker 1/area", "audio/low"])         # nobody offers audio/low: ignored
    snap = store.take()
    assert snap.restarts("Tracker 1/area") == 1 and snap.restarts("audio/low") == 0
    store.rename("Tracker 1", "Dish")
    assert store.take().restarts("Dish/area") == 1


def test_a_peak_measurement_keeps_a_click_that_falls_between_two_takes():
    store = Measurements()
    store.offer("audio/level", "Level", UNIPOLAR, peak=True)
    store.publish({"audio/level": 0.2})
    store.publish({"audio/level": 0.9})             # a one-block click
    store.publish({"audio/level": 0.1})
    assert store.take().value("audio/level") == 0.9
    assert store.take().value("audio/level") == 0.1     # nothing since: the latest


def test_a_plain_measurement_reads_its_latest_value_not_its_peak():
    store = Measurements()
    store.offer("Tracker 1/area", "area", UNIPOLAR)
    store.publish({"Tracker 1/area": 0.9})
    store.publish({"Tracker 1/area": 0.1})
    assert store.take().value("Tracker 1/area") == 0.1


def test_an_owner_withdraws_only_what_it_still_owns():
    store, old, new = Measurements(), object(), object()
    store.offer("Tracker 1/x", "x", BIPOLAR, owner=old)
    store.offer("Tracker 1/y", "y", BIPOLAR, owner=old)
    store.offer("Tracker 1/x", "x", BIPOLAR, owner=new)        # a live edit's rebuilt service
    store.publish({"Tracker 1/x": 0.5, "Tracker 1/y": 0.5})
    store.withdraw(old)
    snap = store.take()
    assert snap.value("Tracker 1/x") == 0.5 and "Tracker 1/x" in snap
    assert "Tracker 1/y" not in snap


def test_offers_carry_their_label_polarity_and_group_the_page_lists_them_under():
    store = Measurements()
    store.offer("Tracker 1/x", "x", BIPOLAR)
    store.offer("dmx/artnet/0/37", "Art-Net 0 ch 37", UNIPOLAR)
    store.offer("audio/low", "Low", UNIPOLAR, group="Audio")
    snap = store.take()
    assert [(o.group, o.label, o.polarity) for o in snap.offers()] == [
        ("Tracker 1", "x", BIPOLAR), ("dmx", "Art-Net 0 ch 37", UNIPOLAR), ("Audio", "Low", UNIPOLAR)]
    assert snap.polarity("Tracker 1/x") == BIPOLAR and snap.polarity("nothing") is None


def test_a_snapshot_never_sees_half_of_one_publish_and_half_of_another():
    store = Measurements()
    for k in "ab":
        store.offer(f"t/{k}", k, UNIPOLAR)
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            i += 1
            store.publish({"t/a": i, "t/b": i})

    t = threading.Thread(target=writer)
    t.start()
    try:
        for _ in range(2000):
            snap = store.take()
            assert snap.value("t/a") == snap.value("t/b")
    finally:
        stop.set()
        t.join()


def test_renaming_an_input_moves_its_measurements_with_their_values():
    store, tracker = Measurements(), object()
    store.offer("Tracker 1/x", "x", BIPOLAR, owner=tracker)
    store.offer("Tracker 10/x", "x", BIPOLAR)
    store.publish({"Tracker 1/x": 0.5, "Tracker 10/x": 0.25})
    store.rename("Tracker 1", "Dish")
    snap = store.take()
    assert snap.value("Dish/x") == 0.5 and "Tracker 1/x" not in snap
    assert snap.offers()[-1].group == "Dish" and snap.value("Tracker 10/x") == 0.25
    store.withdraw(tracker)                         # it still owns them under the new name
    assert "Dish/x" not in store.take()


def test_samples_are_kept_while_their_owner_offers_and_go_when_it_withdraws():
    store, audio = Measurements(), object()
    store.offer("audio/low", "Low", UNIPOLAR, owner=audio)
    store.publish_samples("audio/wave", [0.5, -0.5], owner=audio)
    assert list(store.take().samples("audio/wave")) == [0.5, -0.5]
    store.withdraw(audio)
    assert store.take().samples("audio/wave") is None
    store.publish_samples("audio/wave", [0.25], owner=audio)       # the analysis thread, a block late
    assert store.take().samples("audio/wave") is None
