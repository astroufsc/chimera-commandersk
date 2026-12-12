# SPDX-FileCopyrightText: 2015-present Salvador Sergi Agati <salvadoragati@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later
"""Modbus/TCP client for the Control Techniques (Emerson) Commander SK drive.

Written for the SKBD200110 with an SM-Ethernet module (FAPESP grant
2015/06983-1). Parameter ``mm.pp`` is holding register ``mm * 100 + pp - 1``
(CTAN#293); values are 16-bit integers with implied decimals (600 is 60.0 Hz).
"""

import time

from pymodbus.client import ModbusTcpClient

# Drive parameters compared with the config at start: config key -> parameter
BASIC_PARAMETERS = {
    "min_speed": "00.01",  # 0.1 Hz
    "max_speed": "00.02",  # 0.1 Hz
    "acc_rate": "00.03",  # 0.1 s/100 Hz
    "dec_rate": "00.04",  # 0.1 s/100 Hz
    "motor_rated_speed": "00.07",  # rpm; CTSoft's original value is 1800
    "motor_rated_voltage": "00.08",  # V
    "motor_power_factor": "00.09",  # 0.01; between 0.50 and 0.97
    "ramp_mode": "00.30",  # 1: fast, no braking resistor
    "dynamicVtoF": "00.32",  # keep off when used as a soft start to full speed
    "voltage_mode_select": "00.41",  # 2: fixed boost
    "low_freq_voltage_boost": "00.42",
}

# the values the drives were installed with (CTAN#293), as register values
INSTALLED_PARAMETERS = {
    "min_speed": 0,
    "max_speed": 600,
    "acc_rate": 50,
    "dec_rate": 100,
    "motor_rated_speed": 1625,
    "motor_rated_voltage": 230,
    "motor_power_factor": 82,
    "ramp_mode": 1,
    "dynamicVtoF": 1,
    "voltage_mode_select": 2,
    "low_freq_voltage_boost": 10,
}

PRESET_1 = "01.21"  # preset reference 1, 0.1 Hz
OUTPUT_FREQUENCY = "05.01"  # signed, 0.1 Hz
CONTROL_WORD = "06.42"
CONTROL_WORD_ENABLE = "06.43"

# control word values (Pr 06.42)
CW_AUTO = 128
CW_STOP = 129
CW_FORWARD = 131
CW_REVERSE = 137


class SKDrvError(Exception):
    """The drive answered a request with a Modbus exception."""


class SKDrv:
    order_number = "SKBD200110"

    def __init__(self, host, port=502, unit_id=0, timeout=3.0):
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self.client = ModbusTcpClient(host, port=port, timeout=timeout)

    def connect(self):
        return self.client.connect()

    def close(self):
        self.client.close()

    def get_order_number(self):
        return self.order_number

    @staticmethod
    def address(parm):
        """Holding register of parameter ``"mm.pp"``."""
        menu, number = parm.split(".")
        return int(menu) * 100 + int(number) - 1

    def _checked(self, response, action, parm):
        if response.isError():
            raise SKDrvError(
                f"Commander SK at {self.host} (unit {self.unit_id}): {action}"
                f" parameter {parm} failed: {response}"
            )
        return response

    def read_parm(self, parm, signed=False):
        """Read parameter ``"mm.pp"`` as its raw register value."""
        response = self.client.read_holding_registers(
            self.address(parm), count=1, device_id=self.unit_id
        )
        value = self._checked(response, "reading", parm).registers[0]
        if signed and value >= 0x8000:
            value -= 0x10000
        return value

    def write_parm(self, parm, value):
        """Write parameter ``"mm.pp"``; True if it reads back the same."""
        value = int(value)
        response = self.client.write_register(
            self.address(parm), value & 0xFFFF, device_id=self.unit_id
        )
        self._checked(response, "writing", parm)
        return self.read_parm(parm, signed=value < 0) == value

    def get_ip(self):
        return ".".join(str(self.read_parm(f"15.{n}")) for n in (10, 11, 12, 13))

    def check_basic(self, expected):
        """
        Compare the basic parameters with ``expected`` (config key -> value).

        @return: "mm.pp:key" for every parameter that differs.
        """
        changed = []
        for key, parm in BASIC_PARAMETERS.items():
            if self.read_parm(parm) != expected[key]:
                changed.append(f"{parm}:{key}")
        return changed

    def setup(self, preset=10):
        """
        Run from preset 1 under control-word command: preset 1 (Pr 01.21),
        preset selector 1 (01.15), reference selector preset (01.14),
        sequence latching off (06.40), control word enabled (06.43).
        """
        return (
            self.write_parm(PRESET_1, preset)
            and self.write_parm("01.15", 1)
            and self.write_parm("01.14", 3)
            and self.write_parm("06.40", 0)
            and self.write_parm(CONTROL_WORD_ENABLE, 1)
        )

    def check_rotation(self):
        """Output frequency (Pr 05.01), signed, in 0.1 Hz."""
        return self.read_parm(OUTPUT_FREQUENCY, signed=True)

    def forward(self):
        return self.write_parm(CONTROL_WORD, CW_FORWARD)

    def stop(self):
        return self.write_parm(CONTROL_WORD, CW_STOP)

    def reverse(self):
        return self.write_parm(CONTROL_WORD, CW_REVERSE)

    def reset(self):
        """Drive reset (Pr 10.33): high for one second, then low."""
        if not self.write_parm("10.33", 1):
            return False
        time.sleep(1)
        return self.write_parm("10.33", 0)

    def enable_cw(self):
        """Enable the control word and leave it in auto."""
        return self.write_parm(CONTROL_WORD_ENABLE, 1) and self.write_parm(
            CONTROL_WORD, CW_AUTO
        )

    def disable_cw(self):
        """Stop the fan, then disable the control word."""
        return (
            self.write_parm(CONTROL_WORD, CW_STOP)
            and self.write_parm(CONTROL_WORD, CW_AUTO)
            and self.write_parm(CONTROL_WORD_ENABLE, 0)
        )

    def save(self):
        """Save the parameters (1000 to Pr 11.00), then reset the drive."""
        return self.write_parm("11.00", 1000) and self.reset()
