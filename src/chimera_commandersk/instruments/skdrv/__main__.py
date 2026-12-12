# SPDX-FileCopyrightText: 2015-present Salvador Sergi Agati <salvadoragati@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later
"""Maintenance commands for a Commander SK drive, without chimera.

python -m chimera_commandersk.instruments.skdrv HOST check
"""

import argparse
import sys

from chimera_commandersk.instruments.skdrv.skdrv import (
    BASIC_PARAMETERS,
    INSTALLED_PARAMETERS,
    SKDrv,
)


def check(sk):
    for key, parm in BASIC_PARAMETERS.items():
        value = sk.read_parm(parm)
        mark = (
            ""
            if value == INSTALLED_PARAMETERS[key]
            else f"  (installed: {INSTALLED_PARAMETERS[key]})"
        )
        print(f"{parm} {key}: {value}{mark}")
    return True


COMMANDS = {
    "check": check,
    "rotation": lambda sk: print(f"{sk.check_rotation() / 10:.1f} Hz") or True,
    "forward": SKDrv.forward,
    "stop": SKDrv.stop,
    "reverse": SKDrv.reverse,
    "setup": SKDrv.setup,
    "ip": lambda sk: print(sk.get_ip()) or True,
    "model": lambda sk: print(sk.get_order_number()) or True,
    "save": SKDrv.save,
    "reset": SKDrv.reset,
}


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m chimera_commandersk.instruments.skdrv",
        description="Commander SK drive maintenance over Modbus/TCP.",
    )
    parser.add_argument("host", help="address of the drive's SM-Ethernet module")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--port", type=int, default=502)
    parser.add_argument("--unit-id", type=int, default=0)
    args = parser.parse_args(argv)

    sk = SKDrv(args.host, port=args.port, unit_id=args.unit_id)
    try:
        if not sk.connect():
            print(f"failed to connect to {args.host}:{args.port}", file=sys.stderr)
            return 1
        ok = COMMANDS[args.command](sk)
    finally:
        sk.close()
    if not ok:
        print(f"{args.command}: the drive did not read back", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
