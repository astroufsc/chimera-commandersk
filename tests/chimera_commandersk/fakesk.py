# SPDX-FileCopyrightText: 2015-present William Schoenell <wschoenell@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later
"""A Commander SK on localhost: a pymodbus server with the drive's registers."""

import asyncio
import socket
import threading

from pymodbus.client import ModbusTcpClient
from pymodbus.constants import ExcCodes
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from chimera_commandersk.instruments.skdrv.skdrv import (
    BASIC_PARAMETERS,
    INSTALLED_PARAMETERS,
    SKDrv,
)

REGISTERS = 1600  # menus 00 to 15
CONTROL_WORD = SKDrv.address("06.42")
PRESET_1 = SKDrv.address("01.21")
OUTPUT_FREQUENCY = SKDrv.address("05.01")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class FakeCommanderSK:
    """
    Holding registers 0-1599 on any unit id, menu 0 as installed. The control
    word (Pr 06.42) runs preset 1 forward (131), in reverse (137) or stops it
    (129). Records the unit ids and writes.
    """

    def __init__(self, parameters=None):
        self.port = free_port()
        self.unit_ids = []
        self.writes = []  # (register, value)
        self.disconnects = 0
        self.fail = set()  # function codes answered with an exception reply
        self.registers = None
        values = [0] * REGISTERS
        for key, parm in BASIC_PARAMETERS.items():
            values[SKDrv.address(parm)] = INSTALLED_PARAMETERS[key]
        for parm, value in (parameters or {}).items():
            values[SKDrv.address(parm)] = value
        device = SimDevice(
            id=0,  # 0 serves every unit id
            simdata=SimData(0, values=values, datatype=DataType.REGISTERS),
            action=self._action,
        )
        self._running = 0
        self._loop = asyncio.new_event_loop()
        started = threading.Event()

        async def serve():
            self._server = ModbusTcpServer(
                device,
                address=("127.0.0.1", self.port),
                trace_pdu=self._trace_pdu,
                trace_connect=self._trace_connect,
            )
            await self._server.serve_forever(background=True)
            started.set()

        def run():
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(serve())
            self._loop.run_forever()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        assert started.wait(5)

    async def _action(self, function_code, start, address, count, registers, values):
        self.registers = registers
        if function_code in self.fail:
            return ExcCodes.DEVICE_FAILURE
        if values is None:
            return None
        values = values if isinstance(values, list) else [values]
        for offset, value in enumerate(values):
            self.writes.append((address + offset, value))
            if address + offset == CONTROL_WORD:
                self._running = {131: 1, 137: -1}.get(value, 0)
            preset = value if address + offset == PRESET_1 else registers[PRESET_1]
            registers[OUTPUT_FREQUENCY] = (self._running * preset) & 0xFFFF
        return None

    def _trace_pdu(self, sending, pdu):
        if not sending:
            self.unit_ids.append(pdu.dev_id)
        return pdu

    def _trace_connect(self, connected):
        if not connected:
            self.disconnects += 1

    def read(self, parm):
        client = ModbusTcpClient("127.0.0.1", port=self.port)
        try:
            return client.read_holding_registers(SKDrv.address(parm)).registers[0]
        finally:
            client.close()

    def written(self, parm):
        register = SKDrv.address(parm)
        return [value for address, value in self.writes if address == register]

    def close(self):
        future = asyncio.run_coroutine_threadsafe(self._server.shutdown(), self._loop)
        future.result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
