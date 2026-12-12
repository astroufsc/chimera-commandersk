# SPDX-FileCopyrightText: 2015-present William Schoenell <wschoenell@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later
"""A fan driven by a Control Techniques Commander SK drive over Modbus/TCP."""

from chimera.core.exceptions import ChimeraException
from chimera.core.lock import lock
from chimera.instruments.fan import FanBase
from chimera.interfaces.fan import (
    FanControllableDirection,
    FanControllableSpeed,
    FanDirection,
)
from pymodbus.exceptions import ModbusException

from chimera_commandersk.instruments.skdrv.skdrv import (
    BASIC_PARAMETERS,
    INSTALLED_PARAMETERS,
    PRESET_1,
    SKDrv,
    SKDrvError,
)

# drive frequencies are integers in 0.1 Hz
HZ = 10.0


class CSKFan(FanBase, FanControllableSpeed, FanControllableDirection):
    __config__ = {
        "sk_host": None,  # address of the drive's SM-Ethernet module (or "device")
        "sk_port": 502,
        "unit_id": 0,  # Modbus unit id; pymodbus 1.x and 2.x sent 0
        "timeout": 3.0,  # seconds per Modbus request
        "preset_speed": 10,  # Pr 01.21 written at start, 0.1 Hz
        # drive parameters compared at start (Pr 00.01-00.42), as register values
        **INSTALLED_PARAMETERS,
    }

    def __init__(self):
        super().__init__()
        self.direction = FanDirection.FORWARD
        self.sk = None
        self._ready = False

    def __start__(self):
        host = self["device"] or self["sk_host"]
        if not host:
            raise ChimeraException(
                "sk_host is not set: give the address of the Commander SK drive"
            )
        self.sk = SKDrv(
            host,
            port=self["sk_port"],
            unit_id=self["unit_id"],
            timeout=self["timeout"],
        )
        try:
            self._prepare()
        except (ModbusException, SKDrvError) as e:
            # not fatal: the next command retries
            self.log.error(f"Commander SK at {host} not configured: {e}")
        return True

    def __stop__(self):
        if self.sk is not None:
            self.sk.close()

    def _prepare(self):
        """Check the basic parameters and put the drive under control word."""
        self.log.debug(f"Configuring Commander SK at {self.sk.host}...")
        expected = {key: self[key] for key in BASIC_PARAMETERS}
        changed = self.sk.check_basic(expected)
        if changed:
            self.log.warning(
                f"Commander SK at {self.sk.host}: parameters differ from the"
                f" config: {', '.join(changed)}"
            )
        if not self.sk.setup(self["preset_speed"]):
            raise SKDrvError(f"Commander SK at {self.sk.host}: setup did not read back")
        self._ready = True

    def _command(self, method):
        if not self._ready:
            self._prepare()
        return method()

    def get_rotation(self):
        """Output frequency in Hz; negative when running in reverse."""
        return self.sk.check_rotation() / HZ

    @lock
    def set_rotation(self, freq):
        """
        Set the rotation frequency (preset 1, Pr 01.21) in Hz.

        @param freq: Frequency in Hz
        @type  freq: float
        """
        min_speed, max_speed = self.get_range()
        if not min_speed <= freq <= max_speed:
            raise ValueError(
                f"Fan speed must be between {min_speed:.1f} and {max_speed:.1f} Hz."
                f" Got {freq:.1f}."
            )
        return self._command(lambda: self.sk.write_parm(PRESET_1, round(freq * HZ)))

    def get_range(self):
        return self["min_speed"] / HZ, self["max_speed"] / HZ

    def get_direction(self):
        return self.direction

    def set_direction(self, direction):
        if direction in FanDirection:
            self.direction = FanDirection(direction)
        else:
            self.log.warning(
                f"Value {direction} not a valid fan direction. Should be one of"
                f" {[str(d) for d in FanDirection]}. Leaving unchanged."
            )

    @lock
    def switch_on(self):
        if self.direction == FanDirection.FORWARD:
            ok = self._command(self.sk.forward)
        else:
            ok = self._command(self.sk.reverse)
        if ok:
            self.switched_on()
        return ok

    @lock
    def switch_off(self):
        ok = self._command(self.sk.stop)
        if ok:
            self.switched_off()
        return ok

    def is_switched_on(self):
        return self.sk.check_rotation() != 0
