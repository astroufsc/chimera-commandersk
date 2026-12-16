# SPDX-FileCopyrightText: 2015-present William Schoenell <wschoenell@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later
"""CSKFan on a real Manager, against a Commander SK simulated on localhost."""

import logging
import threading
import time

import pytest
from chimera.core.bus import Bus
from chimera.core.exceptions import ChimeraObjectException
from chimera.core.manager import Manager
from chimera.core.site import Site

from chimera_commandersk.instruments.cskfan import CSKFan
from chimera_commandersk.instruments.skdrv.__main__ import main as sk_main
from chimera_commandersk.instruments.skdrv.skdrv import SKDrv

from .fakesk import FakeCommanderSK, free_port

READ_HOLDING_REGISTERS = 3
WRITE_SINGLE_REGISTER = 6


@pytest.fixture
def manager():
    bus = Bus(f"tcp://127.0.0.1:{free_port()}")
    bus_thread = threading.Thread(target=bus.run_forever, daemon=True)
    bus_thread.start()
    assert bus._bus_started.wait(5)
    manager = Manager(bus, site=Site())
    yield manager
    manager.shutdown()
    bus.shutdown()
    bus_thread.join(timeout=10)


@pytest.fixture
def chimera_log(caplog):
    # chimera's logger does not propagate to the root logger caplog listens on
    logger = logging.getLogger("chimera")
    logger.addHandler(caplog.handler)
    yield caplog
    logger.removeHandler(caplog.handler)


@pytest.fixture
def drive():
    fake = FakeCommanderSK()
    yield fake
    fake.close()


def add_fan(manager, drive, name="DomeFanEast", **config):
    return manager.add_class(
        CSKFan, name, {"sk_host": "127.0.0.1", "sk_port": drive.port, **config}
    )


def wait_for(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not predicate():
        time.sleep(0.05)
    return predicate()


@pytest.mark.parametrize(
    "parm, register",
    [("00.01", 0), ("01.21", 120), ("05.01", 500), ("06.42", 641), ("15.10", 1509)],
)
def test_parameter_to_register(parm, register):
    assert SKDrv.address(parm) == register


def test_start_puts_the_drive_under_control_word(manager, drive, chimera_log):
    add_fan(manager, drive)
    assert drive.read("01.21") == 10  # preset 1, 1.0 Hz
    assert drive.read("01.15") == 1  # preset selector
    assert drive.read("01.14") == 3  # reference from presets
    assert drive.read("06.40") == 0  # sequence latching off
    assert drive.read("06.43") == 1  # control word enabled
    assert drive.written("06.42") == []  # nothing started
    assert "parameters differ" not in chimera_log.text


def test_changed_parameters_are_logged_not_written(manager, chimera_log):
    drive = FakeCommanderSK(parameters={"00.02": 500, "00.09": 85})
    try:
        add_fan(manager, drive)
        assert "00.02:max_speed, 00.09:motor_power_factor" in chimera_log.text
        assert drive.written("00.02") == drive.written("00.09") == []
    finally:
        drive.close()


def test_on_and_off(manager, drive):
    fan = add_fan(manager, drive)
    events = []
    fan.switched_on += lambda: events.append("on")
    fan.switched_off += lambda: events.append("off")

    assert fan.is_switched_on() is False
    assert fan.switch_on() is True
    assert drive.written("06.42") == [131]
    assert fan.get_rotation() == 1.0
    assert fan.is_switched_on() is True

    assert fan.switch_off() is True
    assert drive.written("06.42") == [131, 129]
    assert fan.get_rotation() == 0.0
    assert fan.is_switched_on() is False
    assert wait_for(lambda: events == ["on", "off"]), events


def test_reverse(manager, drive):
    fan = add_fan(manager, drive)
    fan.set_direction("REVERSE")
    assert fan.get_direction() == "REVERSE"
    assert fan.switch_on() is True
    assert drive.written("06.42") == [137]
    assert fan.get_rotation() == -1.0  # Pr 05.01 is signed
    assert fan.is_switched_on() is True


def test_invalid_direction_is_ignored(manager, drive):
    fan = add_fan(manager, drive)
    fan.set_direction("SIDEWAYS")
    assert fan.get_direction() == "FORWARD"


def test_speed_in_hertz_is_written_in_tenths(manager, drive):
    fan = add_fan(manager, drive)
    assert tuple(fan.get_range()) == (0.0, 60.0)
    assert fan.set_rotation(30) is True
    assert drive.read("01.21") == 300
    fan.switch_on()
    assert fan.get_rotation() == 30.0


def test_speed_out_of_range_is_refused(manager, drive):
    fan = add_fan(manager, drive)
    # the converted production checklists send 300 and 600, in drive units
    with pytest.raises(Exception, match="between 0.0 and 60.0 Hz. Got 300.0"):
        fan.set_rotation(300)
    assert drive.read("01.21") == 10


def test_sends_unit_id_0_by_default(manager, drive):
    add_fan(manager, drive)
    assert drive.unit_ids and set(drive.unit_ids) == {0}


def test_sends_the_configured_unit_id(manager, drive):
    add_fan(manager, drive, unit_id=255)
    assert drive.unit_ids and set(drive.unit_ids) == {255}


def test_error_reply_is_named(manager, drive):
    fan = add_fan(manager, drive)
    drive.fail.add(READ_HOLDING_REGISTERS)
    with pytest.raises(
        Exception,
        match=r"Commander SK at 127.0.0.1 \(unit 0\): reading parameter 05.01",
    ):
        fan.is_switched_on()


def test_setup_failing_at_start_is_retried_by_the_next_command(
    manager, drive, chimera_log
):
    drive.fail.add(WRITE_SINGLE_REGISTER)
    fan = add_fan(manager, drive)
    assert "not configured" in chimera_log.text

    drive.fail.clear()
    assert fan.switch_on() is True
    assert drive.read("06.43") == 1
    assert drive.written("06.42") == [131]


def test_drive_unreachable_at_start(manager, chimera_log):
    port = free_port()  # nothing listens here
    fan = manager.add_class(
        CSKFan, "fan", {"sk_host": "127.0.0.1", "sk_port": port, "timeout": 0.5}
    )
    assert "not configured" in chimera_log.text
    with pytest.raises(Exception, match="Connection"):
        fan.switch_on()


def test_missing_host_fails_at_start(manager, chimera_log):
    with pytest.raises(ChimeraObjectException):
        manager.add_class(CSKFan, "fan")
    assert "sk_host is not set" in chimera_log.text


def test_device_is_accepted_for_the_host(manager, drive):
    manager.add_class(CSKFan, "fan", {"device": "127.0.0.1", "sk_port": drive.port})
    assert drive.read("06.43") == 1


def test_resolves_by_name_and_as_the_default_fan(manager, drive):
    add_fan(manager, drive)
    for location in ("/CSKFan/DomeFanEast", "/Fan/0", "/FanControllableSpeed/0"):
        assert manager.get_proxy(location).ping(), location


def test_two_names_on_one_drive_drive_the_same_motor(manager, drive):
    # production declares DomeFanEast and DomeFanWest with the same sk_host
    east = add_fan(manager, drive, name="DomeFanEast")
    west = add_fan(manager, drive, name="DomeFanWest")
    assert west.switch_on() is True
    assert east.is_switched_on() is True
    assert east.switch_off() is True
    assert west.is_switched_on() is False


def test_stop_closes_the_connection(manager, drive):
    fan = add_fan(manager, drive)
    fan.is_switched_on()
    manager.stop("/CSKFan/DomeFanEast")
    assert wait_for(lambda: drive.disconnects == 1)


def test_maintenance_cli(drive, capsys):
    assert sk_main(["127.0.0.1", "check", "--port", str(drive.port)]) == 0
    out = capsys.readouterr().out
    assert "00.02 max_speed: 600\n" in out
    assert "installed" not in out

    assert sk_main(["127.0.0.1", "forward", "--port", str(drive.port)]) == 0
    assert sk_main(["127.0.0.1", "rotation", "--port", str(drive.port)]) == 0
    assert capsys.readouterr().out == "0.0 Hz\n"  # preset 1 is still 0 here
    assert drive.written("06.42") == [131]


def test_maintenance_cli_without_a_drive(capsys):
    assert sk_main(["127.0.0.1", "stop", "--port", str(free_port())]) == 1
    assert "failed to connect" in capsys.readouterr().err
