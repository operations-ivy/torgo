import threading

from torgo import battery
from torgo.battery import Battery, Reading


def test_a_reading_from_pisugar_server():
    answers = {"get battery": "90.602394", "get battery_charging": "false"}
    assert battery.read(answers.__getitem__) == Reading(91, False)


def test_charging():
    answers = {"get battery": "40.1", "get battery_charging": "true"}
    assert battery.read(answers.__getitem__) == Reading(40, True)


def test_no_pisugar_is_no_reading():
    answers = {"get battery": "I2C not connected", "get battery_charging": "I2C not connected"}
    assert battery.read(answers.__getitem__) is None


def test_pisugar_server_down_is_no_reading():
    def refused(question):
        raise ConnectionRefusedError

    assert battery.read(refused) is None


def test_the_poller_keeps_the_last_reading():
    asked = threading.Event()

    def reader():
        asked.set()
        return Reading(77, False)

    poller = Battery(reader, every=60)
    poller.start()
    assert asked.wait(2)
    poller.stop()  # joins the thread, so the reading is in
    assert poller.reading == Reading(77, False)
